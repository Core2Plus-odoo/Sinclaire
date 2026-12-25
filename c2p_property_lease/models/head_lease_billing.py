"""What the company owes its landlords, and when that rent is a cost.

The agreement answers those as two separate questions (BR-028), and standard
Odoo answers both. What is *owed* follows the cheques: one vendor bill for each
date in the signed payment schedule. What is a *cost* follows the calendar:
each bill line carries the period the rent is for, and Odoo's own deferred
expenses spread it over those days and report it.

The first build of this charged the rent with monthly entries of its own, kept
three settings to do it, and showed its own two balances. Odoo already does
that job, so all of it is gone and nothing here posts, spreads or reports a
cost. What is left is the part Odoo has no record for: reading the schedule off
the cheque register and raising the bills.

The client's accounts workflow describes a different shape - the whole contract
booked as advance rent on the first day. Which of the two it is to be is OD-35;
this is the BRD's, chosen by C2P on 24 December 2026.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from . import cheque_schedule
from .account_move import LIVE_INVOICE_STATES
from .head_lease import CHEQUE_PLAN

# The states a cheque reaches by being presented. One of these with no ledger
# entry behind it was presented before this system kept the accounts.
PRESENTED_STATES = ("deposited", "cleared", "bounced", "replaced")


class HeadLeaseBilling(models.Model):
    _inherit = "c2p.head.lease"

    move_ids = fields.One2many("account.move", "c2p_head_lease_id", string="Landlord Bills", copy=False)
    bill_count = fields.Integer(compute="_compute_bill_count", compute_sudo=True)
    # OD-36. BR-028 says the rent is spread "regardless of ... free periods";
    # the client's landlord rent workbook starts the charge once the free
    # period has ended. Not ours to settle, so the date is a fact finance can
    # state per head lease, and empty means the BRD's reading.
    recognition_start = fields.Date(
        string="Rent Charged From",
        copy=False,
        tracking=True,
        help="Leave empty to charge the rent as a cost from the first day of the lease. "
        "Set a later date only where finance has agreed that the cost starts later, "
        "for instance once a rent-free period has ended. Each landlord bill carries "
        "this period, and Odoo spreads the bill over it.",
    )

    @api.depends("move_ids.state", "move_ids.move_type")
    def _compute_bill_count(self):
        for rec in self:
            rec.bill_count = len(
                rec.move_ids.filtered(lambda m: m.state != "cancel" and m.move_type in ("in_invoice", "in_refund"))
            )

    @api.constrains("recognition_start", "date_start", "date_end")
    def _check_recognition_start(self):
        """Outside the term there are no days to spread the rent over."""
        for rec in self:
            start = rec.recognition_start
            if start and not (rec.date_start <= start <= rec.date_end):
                raise ValidationError(
                    self.env._(
                        "Rent on %(name)s can only be charged from a date inside its term.",
                        name=rec.display_name,
                    )
                )

    # ------------------------------------------------------------ the schedule
    def _standing_cheques(self):
        """The cheques that each stand against an instalment, billed here or not.

        A cancelled cheque stands for nothing. One given to make good a cheque
        that bounced pays the instalment of the cheque it replaces, so it is
        not a second instalment (BR-117).
        """
        self.ensure_one()
        cheques = self.sudo().payment_ids.filtered(lambda p: p.pdc_state != "cancelled")
        return cheques - cheques.replacement_payment_id

    def _cheques_still_to_write(self, schedule):
        """The lines of a proposed schedule this head lease has no cheque for yet."""
        self.ensure_one()
        return cheque_schedule.still_to_write(self, self._standing_cheques(), CHEQUE_PLAN, schedule)

    def _refuse_second_schedule(self, days):
        """BR-113. Issue Landlord Cheques writes the signed schedule, and writes it once."""
        self.ensure_one()
        cheque_schedule.refuse_second_schedule(self, self._standing_cheques(), CHEQUE_PLAN, days)

    def _rent_cheques(self):
        """The cheques that each stand for an instalment of the signed schedule.

        A cancelled cheque stands for nothing. One given to make good a cheque
        that bounced pays the instalment of the cheque it replaces, so it is
        not a second instalment (BR-117).

        And a cheque presented with no entry behind it was presented before
        this system kept the accounts, so its instalment was billed there as
        well. It arrives in the opening balances; billed again here, a loaded
        head lease would show its landlord as owed every instalment already
        paid.
        """
        self.ensure_one()
        return self._standing_cheques().filtered(lambda p: p.move_id or p.pdc_state not in PRESENTED_STATES)

    def _landlord_instalments(self):
        """[(date due, amount, cheques)], oldest first: the schedule as signed.

        Read from the cheques and not worked out from the annual amount. The
        real schedules are not regular: a rent-free period shows as a longer
        gap between two cheques, a later year carries an uplift, and the last
        cheque of a year takes the rounding. Two cheques written for one date
        are one instalment paid in two parts.
        """
        self.ensure_one()
        by_date = {}
        for cheque in self._rent_cheques():
            due = cheque.maturity_date or cheque.date
            by_date[due] = by_date.get(due, cheque.browse()) | cheque
        return [(due, sum(group.mapped("amount")), group) for due, group in sorted(by_date.items())]

    # ------------------------------------------------------------------- bills
    def _live_landlord_bill(self, due):
        self.ensure_one()
        return (
            self.env["account.move"]
            .sudo()
            .search(
                [
                    ("c2p_head_lease_id", "=", self.id),
                    ("c2p_instalment_date", "=", due),
                    ("move_type", "=", "in_invoice"),
                    ("state", "in", LIVE_INVOICE_STATES),
                ],
                limit=1,
            )
        )

    def _rent_product(self):
        """The product a landlord bill line carries, resolved by XML ID.

        Its expense account is finance's to set on the product, where Odoo
        keeps it for every other purchase, and not a setting of this module.
        """
        template = self.env.ref("c2p_property_lease.product_head_lease_rent", raise_if_not_found=False)
        product = template.product_variant_id if template else False
        if not product:
            raise UserError(
                self.env._(
                    "The Head Lease Rent product is missing. Repair the module data before raising a landlord bill."
                )
            )
        return product

    def _rent_period(self):
        """(first day, last day) the rent is a cost for."""
        self.ensure_one()
        return self.recognition_start or self.date_start, self.date_end

    def _landlord_bill_line_vals(self, due, amount):
        self.ensure_one()
        product = self._rent_product()
        analytic = self.building_id.analytic_account_id
        line = {
            "product_id": product.id,
            "name": self.env._(
                "Head lease rent – %(building)s, instalment due %(due)s",
                building=self.building_id.name,
                due=due,
            ),
            "quantity": 1,
            "price_unit": amount,
            # The building is charged through the bill, as any purchase is.
            # Odoo's deferral carries the same analytic account onto each
            # month it charges.
            "analytic_distribution": {str(analytic.id): 100.0} if analytic else False,
            # No VAT is guessed. Whether a head lease carries any, on what
            # share of a mixed building, and whether it is inside the cheque,
            # is OD-37. Left to Odoo the line takes the product's vendor
            # taxes, or failing those the account's, and Odoo gives a product
            # the company's default purchase tax when it creates it, which
            # nobody chose. Finance adds the VAT on the draft where the
            # landlord charges it.
            "tax_ids": [(5, 0, 0)],
        }
        # BR-028. The period the rent is for, on Odoo's own fields: its
        # deferred expenses then spread the line over those days, whenever the
        # cheque falls. The two fields belong to the Accounting app
        # (Enterprise), a soft dependency like Subscriptions, so they are
        # filled in only where they exist; the bill is an ordinary one without.
        if "deferred_start_date" in self.env["account.move.line"]._fields:
            start, end = self._rent_period()
            line.update(deferred_start_date=start, deferred_end_date=end)
        return line

    def _landlord_bill_vals(self, due, amount, cheques):
        self.ensure_one()
        return {
            "move_type": "in_invoice",
            "partner_id": self.landlord_id.id,
            "company_id": self.company_id.id,
            "invoice_date": due,
            # Due on the date the agreement gives, whatever terms the
            # landlord's contact happens to carry.
            "invoice_payment_term_id": False,
            "invoice_date_due": due,
            "invoice_origin": self.name,
            "c2p_head_lease_id": self.id,
            "c2p_building_id": self.building_id.id,
            "c2p_instalment_date": due,
            "c2p_instrument_id": cheques[:1].id,
            "invoice_line_ids": [(0, 0, self._landlord_bill_line_vals(due, amount))],
        }

    def _raise_landlord_bills(self):
        """One draft bill for each date in the payment schedule (BR-015).

        Drafts, because finance checks and posts them. Safe to run again: an
        instalment that already has a live bill is left alone, and where that
        bill no longer agrees with its cheques the difference is reported and
        not corrected, since the bill may be right and the cheque due for
        replacement. Returns the bills created.
        """
        created = self.env["account.move"].sudo()
        # sudo: whoever activates a head lease is not in finance, by design.
        # What is created is a draft; posting it is not something this grants.
        for rec in self.sudo():
            rec = rec.with_company(rec.company_id)
            schedule = rec._landlord_instalments()
            if not schedule:
                rec.message_post(
                    body=self.env._("No landlord bills raised: no cheques on this head lease are waiting to be billed.")
                )
                continue
            made, differing = created.browse(), []
            for due, amount, cheques in schedule:
                bill = rec._live_landlord_bill(due)
                if not bill:
                    made |= made.create(rec._landlord_bill_vals(due, amount, cheques))
                elif rec.currency_id.compare_amounts(bill.amount_total, amount):
                    differing.append(f"{due}: {bill.amount_total:,.2f} / {amount:,.2f}")
            if made:
                rec.message_post(
                    body=self.env._("%(count)s draft landlord bill(s) raised for finance to post.", count=len(made))
                )
            if differing:
                rec.message_post(
                    body=self.env._(
                        "These bills no longer agree with their cheques (bill / cheques): %s.",
                        "; ".join(differing),
                    )
                )
            created |= made
        return created

    def action_raise_landlord_bills(self):
        """For a head lease already running, or cheques issued after it was
        activated. Finance only."""
        if not self.env.user.has_group("account.group_account_invoice"):
            raise UserError(self.env._("Raising a landlord's bills is a finance action."))
        if self.filtered(lambda r: r.state != "active"):
            raise UserError(self.env._("Only an active head lease can be billed."))
        self._raise_landlord_bills()
        return self.action_view_bills()

    def action_view_bills(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Landlord Bills"),
            "res_model": "account.move",
            "views": [(self.env.ref("account.view_in_invoice_bill_tree").id, "list"), (False, "form")],
            "domain": [("c2p_head_lease_id", "in", self.ids), ("move_type", "in", ("in_invoice", "in_refund"))],
            "context": {"create": False, "default_move_type": "in_invoice"},
        }

    def action_view_cheques(self):
        action = super().action_view_cheques()
        # The register's list, which carries Deposit, Cleared and Bounced.
        # Odoo's own payment list has none of them, and offers a Confirm that
        # is refused on a cheque the register owns. The landlord's reading of
        # it: the tenant register heads the party "Tenant", and here the
        # party is the landlord.
        action["views"] = [
            (self.env.ref("c2p_property_lease.view_landlord_cheque_list").id, "list"),
            (False, "form"),
        ]
        action["search_view_id"] = [self.env.ref("c2p_property_lease.view_landlord_cheque_search").id, "search"]
        return action

    def _settle_presented_cheques(self):
        """A cheque presented before finance posted its bill settles it now."""
        for cheque in self.sudo().payment_ids.sorted(lambda p: (p.maturity_date or p.date, p.id)):
            cheque._settle_instalment()

    # --------------------------------------------- the period, when it changes
    def _sync_rent_period(self):
        """A draft bill follows the head lease; a posted one is finance's.

        Odoo has already spread a posted bill over the period it carried.
        Changing that means resetting the bill, which removes and rebuilds
        Odoo's entries, so it is pointed out and left for finance to do
        knowingly.
        """
        if "deferred_start_date" not in self.env["account.move.line"]._fields:
            return
        for rec in self.sudo():
            period = rec._rent_period()
            bills = rec.move_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state in LIVE_INVOICE_STATES)
            lines = bills.invoice_line_ids.filtered("deferred_start_date")
            lines.filtered(lambda ln: ln.parent_state == "draft").write(
                {"deferred_start_date": period[0], "deferred_end_date": period[1]}
            )
            stale = lines.filtered(
                lambda ln, p=period: ln.parent_state == "posted" and (ln.deferred_start_date, ln.deferred_end_date) != p
            ).move_id
            if stale:
                rec.message_post(
                    body=self.env._(
                        "The rent period changed. These posted bills are still spread over the earlier "
                        "one, for finance to reset and post again: %s.",
                        ", ".join(stale.mapped("name")),
                    )
                )

    def _report_bills_left_standing(self):
        """The head lease has ended early. What the landlord gives back, and
        when, is a settlement and not a calculation, so no bill is touched:
        finance is told what is still standing, and Odoo goes on spreading a
        posted bill until they credit or reset it."""
        for rec in self.sudo():
            bills = rec.move_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state in LIVE_INVOICE_STATES)
            if bills:
                rec.message_post(
                    body=self.env._(
                        "Landlord bills left as they are, for finance to settle with the landlord: "
                        "%(draft)s draft, %(posted)s posted.",
                        draft=len(bills.filtered(lambda m: m.state == "draft")),
                        posted=len(bills.filtered(lambda m: m.state == "posted")),
                    )
                )

    # ------------------------------------------------------------- transitions
    def write(self, vals):
        """BR-015 hangs on the transition, not the button.

        `state` is an ordinary field here and the status bar writes it, so a
        hook on Activate alone would be walked round. A head lease created
        already active is the loading door, as it is for a tenancy: it was
        billed in the system it came from.
        """
        target = vals.get("state")
        starting = self.filtered(lambda r: r.state == "draft") if target == "active" else self.browse()
        ending = self.filtered(lambda r: r.state == "active") if target == "terminated" else self.browse()
        result = super().write(vals)
        starting._raise_landlord_bills()
        ending._report_bills_left_standing()
        if {"recognition_start", "date_start", "date_end"} & set(vals):
            self._sync_rent_period()
        return result
