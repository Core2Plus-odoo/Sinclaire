from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

# BR-112 / BRD §6.1. An invoice that bills a rent instalment is identified by
# the lease and the instalment it bills, and nothing else: not by its number,
# which is assigned late, and not by its amount, which a credit note or a
# pro-rata period changes.
#
# A cancelled invoice is deliberately outside the rule. Cancelling and
# re-issuing is the correct way to fix a wrong instalment invoice, and a
# uniqueness rule that counted cancelled ones would make that the one thing
# the system refuses. So the key holds over the invoices that still stand -
# which is why this is a Python constraint rather than the SQL UNIQUE used
# elsewhere in this module: the rule is conditional on state, and a SQL unique
# index over (lease, date) would refuse the re-issue.
LIVE_INVOICE_STATES = ("draft", "posted")


class AccountMove(models.Model):
    _inherit = "account.move"

    c2p_building_id = fields.Many2one(
        "c2p.building",
        string="Building",
        copy=False,
        index="btree_not_null",
        help="Set on invoices and bills belonging to a building, so income and "
        "cost can be traced to the deal without relying on analytic tags alone.",
    )

    # BR-112. The two halves of the requirement: the stamp that makes a second
    # invoice for the same instalment detectable, and the link back to the
    # schedule line it bills.
    c2p_lease_id = fields.Many2one(
        "c2p.lease",
        string="Tenancy",
        copy=False,
        index="btree_not_null",
        help="Set on an invoice raised against a tenancy's agreed schedule.",
    )
    c2p_instalment_date = fields.Date(
        string="Instalment",
        copy=False,
        help="The instalment slot in the agreed schedule that this invoice "
        "bills. With the tenancy it forms the key BR-112 prevents duplicates "
        "on, so an invoice without it is not an instalment invoice and is not "
        "subject to that rule.",
    )
    # BR-015. A landlord's bill and its credit note belong to one head lease.
    # The entries that spread the rent are Odoo's own, hanging off the bill
    # (its Deferred Entries), so they need no stamp of ours.
    c2p_head_lease_id = fields.Many2one(
        "c2p.head.lease",
        string="Head Lease",
        copy=False,
        index="btree_not_null",
        help="Set on a landlord's bill or credit note.",
    )
    c2p_is_deposit = fields.Boolean(
        string="Security Deposit",
        copy=False,
        help="A tenant's deposit taken or given back. A liability, so no income figure may count it.",
    )
    c2p_instrument_id = fields.Many2one(
        "account.payment",
        string="Schedule Line",
        copy=False,
        index="btree_not_null",
        help="The cheque or instrument standing against this instalment. "
        "BR-112 asks for the schedule line, its invoice and its payment to be "
        "linked; this is that link, read from the invoice.",
    )

    @api.constrains("c2p_lease_id", "c2p_head_lease_id", "c2p_instalment_date", "state", "move_type")
    def _check_one_invoice_per_instalment(self):
        """BR-112: the same instalment cannot be billed twice.

        On the write rather than on the generation action, because the
        subscription path, a manual entry and the data loader all create
        invoices and only one of them goes through an action of ours. The
        lesson this module keeps relearning is that a guard which only sits in
        a button guards nothing (CLAUDE.md).

        The same rule in both directions: a tenant's instalment invoiced once,
        and a landlord's instalment billed once. One check and not two, so the
        second cannot drift from the first.
        """
        for move in self:
            if not move.c2p_instalment_date or move.state not in LIVE_INVOICE_STATES:
                continue
            if move.move_type == "out_invoice" and move.c2p_lease_id:
                field, holder = "c2p_lease_id", move.c2p_lease_id
            elif move.move_type == "in_invoice" and move.c2p_head_lease_id:
                field, holder = "c2p_head_lease_id", move.c2p_head_lease_id
            else:
                continue
            clash = self.search(
                [
                    ("id", "!=", move.id),
                    (field, "=", holder.id),
                    ("c2p_instalment_date", "=", move.c2p_instalment_date),
                    ("move_type", "=", move.move_type),
                    ("state", "in", LIVE_INVOICE_STATES),
                ],
                limit=1,
            )
            if clash:
                raise ValidationError(
                    self.env._(
                        "The %(instalment)s instalment of %(lease)s is already billed on "
                        "%(existing)s. Cancel that one before raising another, or credit "
                        "it — two live documents for one instalment would charge it twice.",
                        instalment=move.c2p_instalment_date,
                        lease=holder.display_name,
                        existing=clash.display_name,
                    )
                )

    @api.constrains("c2p_instrument_id", "c2p_lease_id", "c2p_head_lease_id")
    def _check_the_instrument_matches_the_stamp(self):
        """The cheque and the invoice must be the same tenancy's, or the same
        head lease's.

        This also used to refuse a cheque dated differently from the
        instalment. They are two facts and not one: the instalment is when the
        rent is due, the cheque is when it is banked, and a hold (BR-187) moves
        the second without the first.
        """
        for move in self:
            instrument = move.c2p_instrument_id
            if not instrument:
                continue
            if instrument.lease_id and instrument.lease_id != move.c2p_lease_id:
                raise ValidationError(
                    self.env._(
                        "%(instrument)s belongs to a different tenancy than this invoice.",
                        instrument=instrument.display_name,
                    )
                )
            if instrument.head_lease_id and instrument.head_lease_id != move.c2p_head_lease_id:
                raise ValidationError(
                    self.env._(
                        "%(instrument)s belongs to a different head lease than this bill.",
                        instrument=instrument.display_name,
                    )
                )

    def _post(self, soft=True):
        """A cheque banked before finance posted the invoice settles it now."""
        posted = super()._post(soft=soft)
        rent = posted.filtered(lambda m: m.move_type == "out_invoice" and m.c2p_lease_id and m.c2p_instalment_date)
        rent.c2p_lease_id._link_instalment_cheques()
        for cheque in rent.c2p_instrument_id:
            cheque._latest_replacement()._settle_instalment()
        # A landlord cheque presented before finance posted its bill.
        posted.filtered(lambda m: m.move_type == "in_invoice").c2p_head_lease_id._settle_presented_cheques()
        return posted

    def _reverse_moves(self, default_values_list=None, cancel=False):
        """A credit note belongs to the tenancy, or the head lease, of what it
        credits.

        Unstamped, the credit counted for no tenancy, and a deposit invoice
        cancelled by one went on reading as a deposit received. On a landlord's
        bill it would be missing from the head lease it reduces.
        """
        values_list = default_values_list or [{} for _move in self]
        # Not strict: Odoo's own pairing of these two lists is not, and a
        # stricter override would refuse a call the standard code accepts.
        for move, values in zip(self, values_list, strict=False):
            if move.c2p_lease_id:
                values.setdefault("c2p_lease_id", move.c2p_lease_id.id)
                values.setdefault("c2p_building_id", move.c2p_building_id.id)
                values.setdefault("c2p_is_deposit", move.c2p_is_deposit)
            if move.c2p_head_lease_id:
                values.setdefault("c2p_head_lease_id", move.c2p_head_lease_id.id)
                values.setdefault("c2p_building_id", move.c2p_building_id.id)
        return super()._reverse_moves(values_list, cancel=cancel)

    def _refuse_if_cheque_entry(self):
        """The entry behind a banked cheque follows the register. Undone here,
        the rent would be owed again on a cheque still showing as deposited."""
        if self.env.context.get(self.env["account.payment"].LEDGER_CONTEXT_KEY):
            return
        for move in self:
            cheque = move.origin_payment_id
            if cheque and cheque.move_id == move and cheque._is_register_cheque():
                raise UserError(
                    self.env._(
                        "This entry belongs to cheque %s. If it was returned, mark it Bounced on the register.",
                        cheque.cheque_no or cheque.display_name,
                    )
                )

    def button_draft(self):
        self._refuse_if_cheque_entry()
        return super().button_draft()

    def button_cancel(self):
        self._refuse_if_cheque_entry()
        return super().button_cancel()
