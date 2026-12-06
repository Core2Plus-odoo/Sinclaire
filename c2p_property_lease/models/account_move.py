from odoo import api
from odoo import fields
from odoo import models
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
    c2p_instrument_id = fields.Many2one(
        "account.payment",
        string="Schedule Line",
        copy=False,
        index="btree_not_null",
        help="The cheque or instrument standing against this instalment. "
        "BR-112 asks for the schedule line, its invoice and its payment to be "
        "linked; this is that link, read from the invoice.",
    )

    @api.constrains("c2p_lease_id", "c2p_instalment_date", "state", "move_type")
    def _check_one_invoice_per_instalment(self):
        """BR-112: the same instalment cannot be billed twice.

        On the write rather than on the generation action, because the
        subscription path, a manual entry and the data loader all create
        invoices and only one of them goes through an action of ours. The
        lesson this module keeps relearning is that a guard which only sits in
        a button guards nothing (CLAUDE.md).
        """
        for move in self:
            if not (move.c2p_lease_id and move.c2p_instalment_date):
                continue
            if move.move_type != "out_invoice" or move.state not in LIVE_INVOICE_STATES:
                continue
            clash = self.search(
                [
                    ("id", "!=", move.id),
                    ("c2p_lease_id", "=", move.c2p_lease_id.id),
                    ("c2p_instalment_date", "=", move.c2p_instalment_date),
                    ("move_type", "=", "out_invoice"),
                    ("state", "in", LIVE_INVOICE_STATES),
                ],
                limit=1,
            )
            if clash:
                raise ValidationError(
                    self.env._(
                        "The %(instalment)s instalment of %(lease)s is already invoiced on "
                        "%(existing)s. Cancel that invoice before raising another, or credit "
                        "it — two live invoices for one instalment would bill the tenant twice.",
                        instalment=move.c2p_instalment_date,
                        lease=move.c2p_lease_id.display_name,
                        existing=clash.display_name,
                    )
                )

    @api.constrains("c2p_instrument_id", "c2p_lease_id", "c2p_instalment_date")
    def _check_the_instrument_matches_the_stamp(self):
        """The link and the key must describe the same instalment.

        Two fields that must agree about one fact is the recurring defect in
        this codebase, so rather than deriving one from the other and leaving
        the other writable, both are stated and this refuses the disagreement.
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
            if (
                move.c2p_instalment_date
                and instrument.maturity_date
                and instrument.maturity_date != move.c2p_instalment_date
            ):
                raise ValidationError(
                    self.env._(
                        "This invoice is stamped for the %(stamp)s instalment while "
                        "%(instrument)s matures on %(maturity)s.",
                        stamp=move.c2p_instalment_date,
                        instrument=instrument.display_name,
                        maturity=instrument.maturity_date,
                    )
                )
