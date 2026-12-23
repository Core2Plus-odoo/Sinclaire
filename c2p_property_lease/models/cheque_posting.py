"""When a tenant's cheque reaches the ledger.

Until it is deposited a cheque is a promise, and the register is the only
record of it. Depositing posts the standard Odoo payment; the bank statement
clears it; a return reverses it and the rent is owed again.

Two kinds of cheque never pass through here. One payable to a landlord is not
this company's money (BR-116), and one this company issues to a landlord
belongs with landlord rent, which is not billed yet.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

BANKED_STATES = ("deposited", "cleared")


class ChequePosting(models.Model):
    _inherit = "account.payment"

    # Like PDC_MOVE_CONTEXT_KEY, a convention and not a boundary: whoever holds
    # it already has write access to payments.
    LEDGER_CONTEXT_KEY = "c2p_cheque_ledger_move"

    deposited_on = fields.Date(copy=False, readonly=True, help="When the cheque was presented to the bank.")

    def _is_tenant_cheque(self):
        self.ensure_one()
        return bool(self.is_pdc and self.lease_id and not self.head_lease_id)

    def _posts_to_our_ledger(self):
        self.ensure_one()
        return self._is_tenant_cheque() and not self.is_owner_funds

    # ----------------------------------------------------------------- deposit
    def _post_deposit(self):
        """Dr outstanding receipts, Cr the tenant. The rent is settled; the
        bank is not touched until its statement says so."""
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec._posts_to_our_ledger() or rec.move_id:
                continue
            rec = rec.with_context(**{self.LEDGER_CONTEXT_KEY: True})
            vals = {
                # `date` is the entry's date, and until now it stood in for a
                # missing maturity date. Keep that before overwriting it.
                "maturity_date": rec.maturity_date or rec.date,
                "date": today,
                "deposited_on": today,
                "memo": rec.memo or self.env._("Cheque %s", rec.cheque_no or ""),
            }
            # With the Accounting app installed Odoo gives a payment no
            # outstanding account, and then posts it with no entry at all. So
            # one is always set.
            if not rec.outstanding_account_id:
                vals["outstanding_account_id"] = rec._get_outstanding_account(rec.payment_type).id
            rec.write(vals)
            rec.action_post()
            rec.lease_id._link_instalment_cheques()
            rec._settle_instalment()

    def _latest_replacement(self):
        """The cheque now standing where this one did (BR-117)."""
        self.ensure_one()
        cheque = seen = self
        while (following := cheque.replacement_payment_id) and following not in seen:
            cheque = following
            seen |= following
        return cheque

    def _paid_instalments(self):
        """The invoices this cheque pays: its own, and those of any cheque it
        was given to replace (BR-117)."""
        self.ensure_one()
        chain, frontier = self, self
        while frontier:
            frontier = self.search([("replacement_payment_id", "in", frontier.ids)]) - chain
            chain |= frontier
        return chain.instalment_invoice_ids.filtered(lambda m: m.state == "posted")

    def _settle_instalment(self):
        for rec in self:
            if not (rec._posts_to_our_ledger() and rec.pdc_state in BANKED_STATES and rec.move_id.state == "posted"):
                continue
            _liquidity, counterpart, _writeoff = rec._seek_for_lines()
            for account in counterpart.account_id:
                lines = counterpart.filtered(lambda ln, a=account: ln.account_id == a and not ln.reconciled)
                owed = rec._paid_instalments().line_ids.filtered(
                    lambda ln, a=account: ln.account_id == a and not ln.reconciled
                )
                if lines and owed:
                    (lines | owed).reconcile()

    # ------------------------------------------------------------------- clear
    def _is_on_bank_statement(self):
        """The bank has confirmed it: the outstanding amount is fully matched
        by a bank statement line. Odoo's own "reconciled" status is not
        evidence of that, since it is also set once the invoice is paid."""
        self.ensure_one()
        if not self.move_id:
            return False
        liquidity, _counterpart, _writeoff = self._seek_for_lines()
        matched = liquidity.matched_debit_ids.debit_move_id | liquidity.matched_credit_ids.credit_move_id
        return bool(matched.move_id.statement_line_id) and self.company_id.currency_id.is_zero(
            sum(liquidity.mapped("amount_residual"))
        )

    def _check_bank_confirmation(self):
        """BR-118: no cheque is cleared before the bank confirms it.

        A cheque with no entry was loaded already deposited, from another
        system. Its receipt is in the opening balances, so there is nothing
        here for a statement line to match and somebody has to confirm it.
        """
        for rec in self.filtered("move_id"):
            if rec._posts_to_our_ledger() and rec.pdc_state == "deposited" and not rec._is_on_bank_statement():
                raise UserError(
                    self.env._(
                        "Cheque %(cheque)s has not been matched to a bank statement yet. "
                        "Reconcile the statement and it clears by itself.",
                        cheque=rec.cheque_no or rec.display_name,
                    )
                )

    def _clear_from_bank_statement(self):
        for rec in self:
            if rec.pdc_state == "deposited" and rec._posts_to_our_ledger() and rec._is_on_bank_statement():
                rec._pdc_move("cleared", note=self.env._("Cleared: matched to the bank statement."))

    # ------------------------------------------------------------------ bounce
    def _reverse_deposit(self):
        """BR-117: reopen the receivable.

        A reversal dated the day of the return, not a deletion: the deposit did
        happen, and a period already reported must not change.
        """
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec._posts_to_our_ledger() or rec.move_id.state != "posted":
                continue
            rec.move_id._reverse_moves(
                [{"date": today, "ref": self.env._("Returned unpaid: cheque %s", rec.cheque_no or "")}],
                cancel=True,
            )
            rec.with_context(**{self.LEDGER_CONTEXT_KEY: True}).state = "rejected"

    # ------------------------------------------------------------------- guard
    def write(self, vals):
        """A tenant's cheque is posted, cancelled or reset by the register only.

        Odoo's own Confirm, Cancel and Reset to Draft are on the same form and
        would move the ledger while the register still said In Hand.
        """
        target = vals.get("state")
        if target and not self.env.context.get(self.LEDGER_CONTEXT_KEY):
            for rec in self:
                settling = rec.move_id and {rec.state, target} <= {"paid", "reconciled"}
                if rec.state != target and not settling and rec._is_tenant_cheque():
                    raise UserError(
                        self.env._(
                            "Cheque %(cheque)s is posted from the cheque register. Use Deposit, "
                            "Bounced or Cancel there, so the register and the accounts agree.",
                            cheque=rec.cheque_no or rec.display_name,
                        )
                    )
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_handed_over(self):
        """BR-115: a cheque somebody handed us stays on the record. A slot
        that was only ever expected can go."""
        for rec in self:
            if rec._is_tenant_cheque() and rec.pdc_state != "expected":
                raise UserError(
                    self.env._(
                        "Cheque %s cannot be deleted. Cancel it on the register instead.",
                        rec.cheque_no or rec.display_name,
                    )
                )


class PartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    @api.model_create_multi
    def create(self, vals_list):
        """Matching a statement line is the bank's confirmation, whichever
        screen it was done from, so the cheque clears here."""
        partials = super().create(vals_list)
        payments = (partials.debit_move_id | partials.credit_move_id).move_id.origin_payment_id
        payments.sudo()._clear_from_bank_statement()
        return partials
