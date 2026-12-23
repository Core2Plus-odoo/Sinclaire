"""What the company owes its landlords, and when that rent is a cost.

The agreement answers those as two separate questions, so they are kept apart
here (BR-028). What is *owed* follows the cheques: one bill for each date in
the signed payment schedule. What is a *cost* follows the calendar: the same
money spread evenly by day over the term, whatever the cheque dates were.

The client's accounts workflow describes a different shape - the whole contract
booked as advance rent on the first day. Which of the two it is to be is OD-35;
this is the BRD's, chosen by C2P on 24 December 2026.

The paid-ahead account sits between the two. Its balance is the rent billed
ahead of the days it pays for, or, when it is negative, the days already used
and not yet billed. Nothing here keeps that figure: it is read from the ledger.
"""

from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .account_move import LIVE_INVOICE_STATES

# The states a cheque reaches by being presented. One of these with no ledger
# entry behind it was presented before this system kept the accounts.
PRESENTED_STATES = ("deposited", "cleared", "bounced", "replaced")


class HeadLeaseBilling(models.Model):
    _inherit = "c2p.head.lease"

    move_ids = fields.One2many("account.move", "c2p_head_lease_id", string="Bills and Rent Entries", copy=False)
    bill_count = fields.Integer(compute="_compute_landlord_ledger", compute_sudo=True)
    rent_entry_count = fields.Integer(compute="_compute_landlord_ledger", compute_sudo=True)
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
        "for instance once a rent-free period has ended.",
    )
    prepaid_rent = fields.Monetary(
        compute="_compute_landlord_ledger",
        compute_sudo=True,
        string="Rent Paid Ahead",
        help="Billed by the landlord and not yet charged as a cost, read from the ledger. "
        "Negative when days have been used that are not yet billed.",
    )
    rent_recognised = fields.Monetary(
        compute="_compute_landlord_ledger",
        compute_sudo=True,
        string="Rent Charged to Date",
        help="Landlord rent posted as a cost of this building so far, read from the ledger.",
    )

    @api.depends(
        "move_ids.state",
        "move_ids.move_type",
        "move_ids.line_ids.balance",
        "move_ids.line_ids.account_id",
        "company_id.c2p_landlord_prepaid_account_id",
        "company_id.c2p_landlord_rent_expense_account_id",
    )
    def _compute_landlord_ledger(self):
        for rec in self:
            live = rec.move_ids.filtered(lambda m: m.state != "cancel")
            rec.bill_count = len(live.filtered(lambda m: m.move_type in ("in_invoice", "in_refund")))
            rec.rent_entry_count = len(live.filtered("c2p_rent_period_end"))
            posted = rec.move_ids.filtered(lambda m: m.state == "posted").line_ids
            company = rec.company_id
            rec.prepaid_rent = sum(
                posted.filtered(lambda ln, a=company.c2p_landlord_prepaid_account_id: ln.account_id == a).mapped(
                    "balance"
                )
            )
            rec.rent_recognised = sum(
                posted.filtered(lambda ln, a=company.c2p_landlord_rent_expense_account_id: ln.account_id == a).mapped(
                    "balance"
                )
            )

    @api.constrains("recognition_start", "date_start", "date_end")
    def _check_recognition_start(self):
        """Outside the term there are no days to spread the rent over, and the
        whole contract would land on one date."""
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
        cheques = self.sudo().payment_ids.filtered(lambda p: p.pdc_state != "cancelled")
        cheques -= cheques.replacement_payment_id
        return cheques.filtered(lambda p: p.move_id or p.pdc_state not in PRESENTED_STATES)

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
            "invoice_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": self.env._(
                            "Head lease rent – %(building)s, instalment due %(due)s",
                            building=self.building_id.name,
                            due=due,
                        ),
                        "quantity": 1,
                        "price_unit": amount,
                        # Paid ahead, not a cost: the cost is charged by day
                        # (BR-028). So no analytic account here either, or the
                        # building would be charged once now and again later.
                        "account_id": self.company_id.c2p_landlord_prepaid_account_id.id,
                        # No VAT is guessed. Whether a head lease carries any,
                        # on what share of a mixed building, and whether it is
                        # inside the cheque, is OD-37. Finance adds it on the
                        # draft where the landlord charges it.
                        "tax_ids": [(5, 0, 0)],
                    },
                )
            ],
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
            if not rec.company_id.c2p_landlord_prepaid_account_id:
                rec.message_post(
                    body=self.env._(
                        "No landlord bills raised: no Landlord Rent Paid Ahead account is set for %s.",
                        rec.company_id.name,
                    )
                )
                continue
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

    def action_view_rent_entries(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Landlord Rent Entries"),
            "res_model": "account.move",
            "views": [(self.env.ref("account.view_move_tree").id, "list"), (False, "form")],
            "domain": [("c2p_head_lease_id", "in", self.ids), ("c2p_rent_period_end", "!=", False)],
            "context": {"create": False},
        }

    def action_view_cheques(self):
        action = super().action_view_cheques()
        # The register's list, which carries Deposit, Cleared and Bounced.
        # Odoo's own payment list has none of them, and offers a Confirm that
        # is refused on a cheque the register owns.
        action["views"] = [(self.env.ref("c2p_property_lease.view_pdc_list").id, "list"), (False, "form")]
        return action

    def _settle_presented_cheques(self):
        """A cheque presented before finance posted its bill settles it now."""
        for cheque in self.sudo().payment_ids.sorted(lambda p: (p.maturity_date or p.date, p.id)):
            cheque._settle_instalment()

    # ------------------------------------------------- the cost, by day (BR-028)
    def _rent_accounts(self):
        """(paid-ahead account, rent cost account, journal), or nothing until
        finance has chosen all three. None of them is guessed."""
        self.ensure_one()
        company = self.company_id
        chosen = (
            company.c2p_landlord_prepaid_account_id,
            company.c2p_landlord_rent_expense_account_id,
            company.c2p_landlord_rent_journal_id,
        )
        return chosen if all(chosen) else None

    def _rent_entries(self):
        return (
            self.env["account.move"]
            .sudo()
            .search(
                [
                    ("c2p_head_lease_id", "in", self.ids),
                    ("c2p_rent_period_end", "!=", False),
                    ("state", "!=", "cancel"),
                ]
            )
        )

    def _paid_ahead_lines(self, states):
        self.ensure_one()
        return (
            self.env["account.move.line"]
            .sudo()
            .search(
                [
                    ("move_id.c2p_head_lease_id", "=", self.id),
                    ("account_id", "=", self.company_id.c2p_landlord_prepaid_account_id.id),
                    ("parent_state", "in", states),
                ]
            )
        )

    def _rent_still_to_charge(self):
        """Everything that is not yet a cost.

        What the ledger holds as paid ahead, plus the bills finance has not
        posted yet. Read this way round, and not as "contract less charged",
        so that one figure answers for a credit note, an opening balance
        brought from another system and an entry somebody reversed: each of
        them moves the paid-ahead account, and nothing else needs telling.
        """
        self.ensure_one()
        posted = self._paid_ahead_lines(("posted",))
        unposted_bills = self._paid_ahead_lines(("draft",)).filtered(lambda ln: ln.move_id.move_type == "in_invoice")
        return self.currency_id.round(sum((posted | unposted_bills).mapped("balance")))

    @staticmethod
    def _month_slices(start, end):
        """[(first day, last day)] for each calendar month, or part of one,
        from `start` to `end` inclusive."""
        slices, cursor = [], start
        while cursor <= end:
            month_end = cursor + relativedelta(day=31)
            slices.append((cursor, min(month_end, end)))
            cursor = month_end + relativedelta(days=1)
        return slices

    def _rent_entry_vals(self, accounts, first, last, amount, today):
        self.ensure_one()
        prepaid, expense, journal = accounts
        analytic = self.building_id.analytic_account_id
        label = self.env._(
            "Landlord rent – %(building)s, %(first)s to %(last)s",
            building=self.building_id.name,
            first=first,
            last=last,
        )
        debit, credit = (amount, 0.0) if amount > 0 else (0.0, -amount)
        partner = self.landlord_id.id
        return {
            "move_type": "entry",
            "journal_id": journal.id,
            "company_id": self.company_id.id,
            "date": last,
            "ref": label,
            "c2p_head_lease_id": self.id,
            "c2p_building_id": self.building_id.id,
            "c2p_rent_period_end": last,
            # Odoo posts these on their own date, as it does its own deferrals.
            # One dated before today would rewrite a month already reported,
            # so it is left as a plain draft for finance to post knowingly.
            "auto_post": "at_date" if last >= today else "no",
            "line_ids": [
                (
                    0,
                    0,
                    {
                        "name": label,
                        "account_id": expense.id,
                        "partner_id": partner,
                        "debit": debit,
                        "credit": credit,
                        "analytic_distribution": {str(analytic.id): 100.0} if analytic else False,
                    },
                ),
                (
                    0,
                    0,
                    {"name": label, "account_id": prepaid.id, "partner_id": partner, "debit": credit, "credit": debit},
                ),
            ],
        }

    def _refresh_rent_entries(self):
        """BR-028: rebuild the rent entries that have not been posted.

        "Spread over the service period regardless of payment dates, free
        periods, deposits or PDCs", so the rate is the money still to charge
        divided by the days still to run, and a month costs its days at that
        rate. The last entry takes whatever rounding is left, so the entries
        always add up to the bills.

        "Amendments create reversal/delta, never overwrite posted periods":
        only drafts are rebuilt. A cheque replaced at a lower figure, a credit
        note or a new end date changes the months ahead and leaves the months
        behind as they were reported.

        Nothing is built until finance has posted something for this head
        lease. Until then nobody in finance has agreed to the figures, and
        these entries post themselves.
        """
        Move = self.env["account.move"].sudo()
        today = fields.Date.context_today(self)
        for rec in self.sudo():
            accounts = rec._rent_accounts()
            if not accounts or rec.state != "active":
                continue
            entries = rec._rent_entries()
            posted = entries.filtered(lambda m: m.state == "posted")
            (entries - posted).unlink()
            if not rec._paid_ahead_lines(("posted",)):
                continue
            first = rec.recognition_start or rec.date_start
            if posted:
                first = max(first, max(posted.mapped("c2p_rent_period_end")) + relativedelta(days=1))
            still = rec._rent_still_to_charge()
            if rec.currency_id.is_zero(still):
                continue
            slices = rec._month_slices(first, rec.date_end)
            # After the last day there is nothing left to spread over. What
            # remains is one entry, and it waits for finance like any other
            # that does not belong to a month still ahead.
            late = not slices
            if late:
                slices = [(max(first, today), max(first, today))]
            days = sum((last - start).days + 1 for start, last in slices)
            vals_list, done_days, done_amount = [], 0, 0.0
            for start, last in slices:
                done_days += (last - start).days + 1
                upto = rec.currency_id.round(still * done_days / days)
                if not rec.currency_id.is_zero(upto - done_amount):
                    vals = rec._rent_entry_vals(accounts, start, last, upto - done_amount, today)
                    vals_list.append({**vals, "auto_post": "no"} if late else vals)
                done_amount = upto
            made = Move.create(vals_list)
            waiting = made.filtered(lambda m: m.auto_post == "no")
            if waiting:
                rec.message_post(
                    body=self.env._(
                        "Landlord rent entries dated before today, waiting for finance to post: %(count)s.",
                        count=len(waiting),
                    )
                )

    def action_refresh_rent_entries(self):
        if not self.env.user.has_group("account.group_account_invoice"):
            raise UserError(self.env._("Rebuilding the landlord rent entries is a finance action."))
        for rec in self:
            if not rec._rent_accounts():
                raise UserError(
                    self.env._(
                        "Choose the landlord rent accounts and journal in Settings before any rent can be charged."
                    )
                )
        self._refresh_rent_entries()
        return self.action_view_rent_entries()

    def _stop_rent_entries(self):
        """The head lease has ended early: nothing more is charged.

        The entries still to come are removed. Bills and whatever sits paid
        ahead are left exactly as they are, because what the landlord gives
        back, and when, is a settlement and not a calculation.
        """
        today = fields.Date.context_today(self)
        for rec in self.sudo():
            ahead = rec._rent_entries().filtered(lambda m, t=today: m.state == "draft" and m.date > t)
            if ahead:
                ahead.unlink()
                rec.message_post(
                    body=self.env._(
                        "Landlord rent entries still to come, removed: %(count)s. Draft bills and any "
                        "rent paid ahead are left for finance to settle with the landlord.",
                        count=len(ahead),
                    )
                )

    # ------------------------------------------------------------- transitions
    def write(self, vals):
        """BR-015 and BR-028 hang on the transition, not the button.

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
        ending._stop_rent_entries()
        if {"recognition_start", "date_end"} & set(vals):
            self._refresh_rent_entries()
        return result
