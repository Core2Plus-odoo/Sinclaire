"""The tenancy's money: its invoices, its deposit and what the tenant owes.

The tenancy holds the contract; Odoo holds the balances. Everything here either
raises a standard Odoo invoice from the agreed terms or reads the ledger back.
Nothing here keeps a second balance of its own.
"""

from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

from . import cheque_schedule
from .account_move import LIVE_INVOICE_STATES
from .lease import CHEQUE_PLAN

# A cheque in one of these no longer stands against an instalment.
WITHDRAWN_CHEQUE_STATES = ("cancelled", "replaced")

# BRD §6.1. A deposit is owed back, so the only accounts it may sit in.
DEPOSIT_ACCOUNT_TYPES = ("liability_current", "liability_non_current")


class LeaseBilling(models.Model):
    _inherit = "c2p.lease"

    invoice_ids = fields.One2many("account.move", "c2p_lease_id", string="Invoices", copy=False)
    invoice_count = fields.Integer(compute="_compute_billing", compute_sudo=True)
    deposit_received = fields.Monetary(
        compute="_compute_billing",
        compute_sudo=True,
        string="Deposit Held",
        help="Security deposit actually received and not yet given back, read from the "
        "ledger. The agreed amount is on the tenancy; this is the money.",
    )

    def _tenancy_chain(self):
        """This tenancy and those it renews. A renewal is the same tenant in
        the same unit, so the deposit and any arrears come with them."""
        self.ensure_one()
        chain = self
        while (previous := chain[-1].renewed_from_id) and previous not in chain:
            chain += previous
        return chain

    @api.depends(
        "renewed_from_id",
        "invoice_ids.state",
        "invoice_ids.move_type",
        "invoice_ids.c2p_is_deposit",
        "invoice_ids.amount_residual",
        "invoice_ids.line_ids.balance",
    )
    def _compute_billing(self):
        """The deposit is what the ledger owes the tenant, less any part of the
        deposit invoice they have not paid yet.

        Read off the liability and not off the invoices' totals, so that an
        invoice cancelled by a credit note holds nothing, and a deposit taken
        before this system existed counts once its opening entry is stamped
        with the tenancy.
        """
        for rec in self:
            rec.invoice_count = len(rec.invoice_ids)
            invoiced = rec._posted_deposit_moves().filtered(lambda m: m.move_type == "out_invoice")
            owed_back = sum(rec._deposit_held_by_account().values())
            rec.deposit_received = owed_back - sum(invoiced.mapped("amount_residual"))

    def _posted_deposit_moves(self):
        """Every posted document of this tenancy's deposit, and of the
        tenancies it renews."""
        self.ensure_one()
        return self._tenancy_chain().invoice_ids.filtered(lambda m: m.c2p_is_deposit and m.state == "posted")

    def _deposit_held_by_account(self):
        """{account: what the ledger owes the tenant in it}.

        The one reading of where a deposit sits: the figure on the tenancy and
        the credit note that releases it are both drawn from this, so they
        cannot disagree about which lines are the deposit.
        """
        held = {}
        for line in self._posted_deposit_moves().line_ids:
            if line.account_id.internal_group == "liability":
                held[line.account_id] = held.get(line.account_id, 0.0) - line.balance
        return held

    # --------------------------------------------------------------- schedule
    def _standing_cheques(self):
        """The cheques that each stand against an instalment.

        A cancelled cheque stands for nothing, and one that bounced and was
        made good is stood in for by its replacement.
        """
        self.ensure_one()
        return self.sudo().payment_ids.filtered(lambda p: p.pdc_state not in WITHDRAWN_CHEQUE_STATES)

    def _cheques_still_to_write(self, schedule):
        """The lines of a proposed schedule this tenancy has no cheque for yet."""
        self.ensure_one()
        return cheque_schedule.still_to_write(self, self._standing_cheques(), CHEQUE_PLAN, schedule)

    def _refuse_second_schedule(self, days):
        """BR-113. Register PDCs writes the agreed schedule, and writes it once."""
        self.ensure_one()
        cheque_schedule.refuse_second_schedule(self, self._standing_cheques(), CHEQUE_PLAN, days)

    def _cheques_by_instalment(self, periods):
        """The cheque standing against each instalment, or none.

        With the full set in the register they pair off in date order, which
        survives a cheque dated late or postponed. Short of the full set
        (BR-075 allows that under an exception) order proves nothing, so a
        cheque is matched only if it is the one falling in that period.
        """
        self.ensure_one()

        def due(cheque):
            return cheque.maturity_date or cheque.date

        cheques = self._standing_cheques().sorted(lambda p: (due(p), p.id))
        if len(cheques) == len(periods):
            return list(cheques)
        matched = []
        for start, end in periods:
            inside = cheques.filtered(lambda p, s=start, e=end: s <= due(p) <= e)
            matched.append(inside if len(inside) == 1 else cheques.browse())
        return matched

    def _schedule_ends_on(self):
        """The last day the agreed schedule pays for. It is an annual one."""
        self.ensure_one()
        months = CHEQUE_PLAN[int(self.cheque_count)] * int(self.cheque_count)
        return self.date_start + relativedelta(months=months) - relativedelta(days=1)

    def _billing_schedule(self):
        """[(date, last day covered, amount, cheque)], one per agreed instalment.

        The dates are the agreed schedule's, not the cheques'. A cheque can be
        dated a few days off its instalment or postponed under BR-187, and
        neither moves the rent it pays for.

        The amounts are the cheques' own when the full set is in the register
        and adds up to the annual rent, which is how unequal instalments are
        agreed. Otherwise they are the agreed schedule's, which also adds up.

        An instalment starting after the tenancy ends is left out: nobody owes
        rent for a unit they have already left.
        """
        self.ensure_one()
        slots = self._cheque_schedule()
        next_starts = [start for start, _amount in slots[1:]] + [self._schedule_ends_on() + relativedelta(days=1)]
        periods = [
            (start, following - relativedelta(days=1))
            for (start, _amount), following in zip(slots, next_starts, strict=True)
        ]
        cheques = self._cheques_by_instalment(periods)
        agreed = all(cheques) and self.currency_id.is_zero(sum(c.amount for c in cheques) - self.annual_rent)
        return [
            (start, min(end, self.date_end), cheque.amount if agreed else amount, cheque)
            for (start, end), (_start, amount), cheque in zip(periods, slots, cheques, strict=True)
            if start <= self.date_end
        ]

    # --------------------------------------------------------------- invoices
    def _rent_invoice_vals(self, start, end, amount, cheque):
        self.ensure_one()
        product = self._rent_product()
        analytic = self.building_id.analytic_account_id
        line = {
            "product_id": product.id,
            "name": self.env._(
                "%(product)s – Unit %(unit)s, %(building)s, %(start)s to %(end)s",
                product=product.name,
                unit=self.unit_id.name,
                building=self.building_id.name,
                start=start,
                end=end,
            ),
            "quantity": 1,
            "price_unit": amount,
            "analytic_distribution": {str(analytic.id): 100.0} if analytic else False,
        }
        # Odoo's own deferred revenue releases the income month by month. The
        # two fields are part of the Accounting app (Enterprise), a soft
        # dependency like Subscriptions, so they are filled in only where they
        # exist; the period is in the description either way.
        if "deferred_start_date" in self.env["account.move.line"]._fields:
            line.update(deferred_start_date=start, deferred_end_date=end)
        return {
            "move_type": "out_invoice",
            "partner_id": self.tenant_id.id,
            "company_id": self.company_id.id,
            "invoice_date": start,
            # Due when the contract says, whatever terms the tenant's contact
            # happens to carry.
            "invoice_payment_term_id": False,
            "invoice_date_due": start,
            "c2p_lease_id": self.id,
            "c2p_building_id": self.building_id.id,
            "invoice_origin": self.name,
            "c2p_instalment_date": start,
            "c2p_instrument_id": cheque.id,
            "invoice_line_ids": [(0, 0, line)],
        }

    def _live_instalment_invoice(self, instalment_date):
        self.ensure_one()
        return self.env["account.move"].search(
            [
                ("c2p_lease_id", "=", self.id),
                ("c2p_instalment_date", "=", instalment_date),
                ("move_type", "=", "out_invoice"),
                ("state", "in", LIVE_INVOICE_STATES),
            ],
            limit=1,
        )

    def _instalment_invoice(self, instrument):
        """BR-112: the invoice for one instalment, created at most once.

        Idempotent by lookup, not by a flag: a flag would be a second place the
        answer is written, and the first time the two disagreed the tenant
        would be billed twice. The link is asked before the date, because a
        hold (BR-187) moves the cheque's date and not the instalment's.

        The `account.move` constraint is still the control. This is the
        convenience that makes calling twice harmless.
        """
        self.ensure_one()
        if instrument.lease_id and instrument.lease_id != self:
            raise UserError(self.env._("That instrument belongs to another tenancy."))
        linked = instrument.instalment_invoice_ids.filtered(lambda m: m.state in LIVE_INVOICE_STATES)
        if linked:
            return linked[0]
        # `maturity_date` is nullable; `account.payment.date` is NOT NULL.
        due = instrument.maturity_date or instrument.date
        schedule = self._billing_schedule()
        slot = next((s for s in schedule if s[3] == instrument), None) or next(
            (s for s in schedule if s[0] == due), None
        )
        start, end = (slot[0], slot[1]) if slot else (due, due)
        existing = self._live_instalment_invoice(start)
        if existing:
            if not existing.c2p_instrument_id:
                existing.c2p_instrument_id = instrument.id
            return existing
        return self.env["account.move"].create(
            self._rent_invoice_vals(start, end, instrument.amount or self.instalment_amount, instrument)
        )

    def _raise_invoices(self):
        """BR-076: one draft rent invoice per agreed instalment, and one for the
        deposit. Drafts, because finance checks and posts them.

        Safe to run again: an instalment that already has a live invoice is
        left alone. Returns the invoices created.
        """
        created = self.env["account.move"]
        # sudo: the leasing user who activates a tenancy has no accounting
        # rights, by design. What is created is a draft; posting it is not
        # something this grants.
        for rec in self.sudo():
            rec = rec.with_company(rec.company_id)
            if rec.building_id._rent_is_collected_for_owner():
                rec.message_post(
                    body=self.env._(
                        "Nothing invoiced: rent on %(building)s belongs to the landlord "
                        "and is not this company's income.",
                        building=rec.building_id.display_name,
                    )
                )
                continue
            made = rec._raise_rent_invoices() | rec._raise_deposit_invoice()
            if made:
                rec.message_post(
                    body=self.env._("%(count)s draft invoice(s) raised for finance to post.", count=len(made))
                )
            created |= made
        return created

    def _raise_rent_invoices(self):
        self.ensure_one()
        made = self.env["account.move"].sudo()
        if self.subscription_id:
            self.message_post(body=self.env._("No rent invoices raised: a rent subscription already bills this."))
            return made
        for start, end, amount, cheque in self._billing_schedule():
            if amount and not self._live_instalment_invoice(start):
                made |= made.create(self._rent_invoice_vals(start, end, amount, cheque))
        if made and self.date_end != self._schedule_ends_on():
            self.message_post(
                body=self.env._(
                    "The agreed schedule pays for %(start)s to %(covered)s and the tenancy ends on "
                    "%(end)s. Check the invoices against the contract before posting them.",
                    start=self.date_start,
                    covered=self._schedule_ends_on(),
                    end=self.date_end,
                )
            )
        return made

    def _link_instalment_cheques(self):
        """Match cheques to invoices raised before they arrived.

        A tenancy can start short of cheques under an approved exception, so
        the cheque that pays an instalment may be registered long after its
        invoice. Existing links are left alone.
        """
        for rec in self.sudo():
            for start, _end, _amount, cheque in rec._billing_schedule():
                invoice = rec._live_instalment_invoice(start)
                if not (invoice and cheque) or invoice.c2p_instrument_id:
                    continue
                if not cheque.instalment_invoice_ids.filtered(lambda m: m.state in LIVE_INVOICE_STATES):
                    invoice.c2p_instrument_id = cheque

    def action_raise_invoices(self):
        """For a running tenancy that has none, such as one loaded before this
        existed. Finance only: on a loaded tenancy it bills the past too."""
        if not self.env.user.has_group("account.group_account_invoice"):
            raise UserError(self.env._("Raising a tenancy's invoices is a finance action."))
        if self.filtered(lambda r: r.state not in ("active", "notice")):
            raise UserError(self.env._("Only a running tenancy can be invoiced."))
        self._raise_invoices()
        return self.action_view_invoices()

    def action_view_invoices(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Invoices"),
            "res_model": "account.move",
            "views": [(self.env.ref("account.view_out_invoice_tree").id, "list"), (False, "form")],
            "domain": [("c2p_lease_id", "in", self.ids)],
            "context": {"create": False, "default_move_type": "out_invoice"},
        }

    def action_create_subscription(self):
        if self.sudo().invoice_ids.filtered(lambda m: m.c2p_instalment_date and m.state in LIVE_INVOICE_STATES):
            raise UserError(
                self.env._("This tenancy already has instalment invoices. A subscription would bill the rent twice.")
            )
        return super().action_create_subscription()

    def _withdraw_unposted_invoices(self):
        """The tenancy has ended: drafts for rent after it are not owed.

        Posted ones are left, since undoing those is a credit note and
        finance's decision, but they are named so nobody has to find them.
        """
        for rec in self.sudo():
            after = rec.invoice_ids.filtered(
                lambda m, end=rec.date_end: (
                    m.move_type == "out_invoice" and m.c2p_instalment_date and m.c2p_instalment_date > end
                )
            )
            drafts = after.filtered(lambda m: m.state == "draft")
            if drafts:
                drafts.button_cancel()
                rec.message_post(body=self.env._("%s draft invoice(s) after the end date cancelled.", len(drafts)))
            posted = after.filtered(lambda m: m.state == "posted")
            if posted:
                rec.message_post(
                    body=self.env._(
                        "Posted invoices for rent after the end date need a credit note: %s.",
                        ", ".join(posted.mapped("name")),
                    )
                )

    # ---------------------------------------------------------------- deposit
    def _deposit_product(self):
        """The product a deposit line carries, resolved by XML ID."""
        template = self.env.ref("c2p_property_lease.product_security_deposit", raise_if_not_found=False)
        product = template.product_variant_id if template else False
        if not product:
            raise UserError(
                self.env._(
                    "The Security Deposit product is missing. Repair the module data before invoicing a deposit."
                )
            )
        return product

    def _deposit_account(self):
        """Where a deposit is posted: the Security Deposit product's income
        account for this company, and only when that is a liability.

        BRD §6.1: a deposit is owed back to the tenant and is never income.
        The account is finance's to set on the product, where Odoo keeps it for
        every other charge (BR-110). Left unset, Odoo would fall back to the
        product category's income account and report the deposit as revenue,
        so an account of any other kind counts as none.
        """
        self.ensure_one()
        account = self._deposit_product().with_company(self.company_id).property_account_income_id
        return account if account.account_type in DEPOSIT_ACCOUNT_TYPES else account.browse()

    def _deposit_line_vals(self, amount, account):
        product = self._deposit_product()
        return {
            "product_id": product.id,
            "name": self.env._(
                "Security deposit – Unit %(unit)s, %(building)s",
                unit=self.unit_id.name,
                building=self.building_id.name,
            ),
            "quantity": 1,
            "price_unit": amount,
            # Stated, and not left for Odoo to work out from the product, so
            # that a fiscal position or a later change to the product cannot
            # move a deposit out of the liability it was checked against.
            "account_id": account.id,
            # A deposit is not a supply, so it never carries VAT. Stated, and
            # not read from the product: Odoo gives a product the company's
            # default sales tax when it creates it, and every other company's
            # as well, so a tax can be on the product that nobody chose.
            "tax_ids": [(5, 0, 0)],
        }

    def _deposit_move_vals(self, move_type, lines):
        return {
            "move_type": move_type,
            "partner_id": self.tenant_id.id,
            "company_id": self.company_id.id,
            "c2p_lease_id": self.id,
            "c2p_building_id": self.building_id.id,
            "invoice_origin": self.name,
            "c2p_is_deposit": True,
            "invoice_line_ids": [(0, 0, line) for line in lines],
        }

    def _raise_deposit_invoice(self):
        """BRD §6.1: a deposit is owed back to the tenant, so it is a liability
        and never income. Without the account it cannot be recorded correctly,
        and posting it anywhere else would be worse than not posting it."""
        self.ensure_one()
        Move = self.env["account.move"].sudo()
        if not self.security_deposit:
            return Move
        account = self._deposit_account()
        if not account:
            self.message_post(
                body=self.env._(
                    "The security deposit was not invoiced: the Security Deposit product has no "
                    "liability account as its income account for %s.",
                    self.company_id.name,
                )
            )
            return Move
        # What the tenancy, or the one it renews, has already been asked for. A
        # renewal is billed only the increase, not a second deposit.
        asked = (
            self.sudo()
            ._tenancy_chain()
            .invoice_ids.filtered(lambda m: m.c2p_is_deposit and m.state in LIVE_INVOICE_STATES)
        )
        due = self.security_deposit - sum(m.amount_total * (-1 if m.move_type == "out_refund" else 1) for m in asked)
        if self.currency_id.compare_amounts(due, 0.0) <= 0:
            return Move
        vals = self._deposit_move_vals("out_invoice", [self._deposit_line_vals(due, account)])
        return Move.create(
            {
                **vals,
                "invoice_date": self.date_start,
                "invoice_payment_term_id": False,
                "invoice_date_due": self.date_start,
            }
        )

    def _release_deposit(self):
        """A draft credit note moving the held deposit back to the tenant's
        account, where it settles what they owe and leaves the refund due."""
        self.ensure_one()
        Move = self.env["account.move"].sudo()
        if self.currency_id.compare_amounts(self.deposit_received, 0.0) <= 0:
            return Move
        if self.sudo().invoice_ids.filtered(
            lambda m: m.c2p_is_deposit and m.move_type == "out_refund" and m.state == "draft"
        ):
            return Move
        lease = self.sudo().with_company(self.company_id)
        # Out of the account each part of the deposit sits in, which is not
        # necessarily the one the product names today: finance can point the
        # product elsewhere after a deposit was taken, and the increase a
        # renewal asks for then sits in a second account. Released from the
        # product's account, the first would hold the tenant's money for ever.
        remaining, lines = self.deposit_received, []
        for account, held in lease._deposit_held_by_account().items():
            part = min(held, remaining)
            if self.currency_id.compare_amounts(part, 0.0) > 0:
                lines.append(lease._deposit_line_vals(part, account))
                remaining -= part
        release = Move.create(lease._deposit_move_vals("out_refund", lines))
        self.message_post(body=self.env._("Draft credit note raised to release the deposit, for finance to post."))
        return release

    # ---------------------------------------------------------------- balance
    def _posted_outstanding(self, as_of):
        """BR-107: what the tenant owes, from the ledger, as of a date.

        The tenant's open receivable lines, whichever route raised them. It
        used to read only invoices reached through a sales order, so an unpaid
        invoice raised any other way made a tenant in arrears read as owing
        nothing.

        Left out: anything stamped to another of the tenant's tenancies, an
        invoice dated after they leave, and the deposit, which the settlement
        counts separately. Receipts not yet matched to an invoice are credits
        and do count, and so does an item naming no tenancy at all: better on
        the settlement for somebody to question than missing from it. The
        residual is today's.
        """
        self.ensure_one()
        lines = (
            self.env["account.move.line"]
            .sudo()
            .search(
                [
                    ("company_id", "=", self.company_id.id),
                    ("partner_id", "child_of", self.tenant_id.commercial_partner_id.id),
                    ("parent_state", "=", "posted"),
                    ("account_id.account_type", "=", "asset_receivable"),
                    ("amount_residual", "!=", 0.0),
                ]
            )
        )
        owed, chain = 0.0, self._tenancy_chain()
        for line in lines:
            move = line.move_id
            tenancy = (
                move.c2p_lease_id
                or move.origin_payment_id.lease_id
                or move.invoice_line_ids.sale_line_ids.order_id.c2p_lease_id
            )
            if (tenancy and not tenancy & chain) or move.c2p_is_deposit:
                continue
            if move.move_type == "out_invoice" and as_of and move.invoice_date and move.invoice_date > as_of:
                continue
            owed += line.amount_residual
        return owed
