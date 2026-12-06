"""BR-115: who had the cheque, from when, and who acknowledged the handover.

`pdc_state` already says whether an instrument is in our custody — that is
what `CUSTODY_STATES` means. What it has never said is *who took it*, *when*,
and *who acknowledged* the handover either way. §6.2 asks for all three, and
without them the register can tell an auditor that a cheque was in hand on a
date and cannot tell them whose hands.

The trail is a log rather than fields on the payment, because custody changes
more than once: a cheque comes in, is recalled from deposit, goes back, is
handed back on an early termination. Flat fields record only the last of those
and quietly lose the rest, and the register's own comments already call this a
custody trail — `cancelled` exists precisely so cheques are not deleted and
the trail destroyed.

Events are written by `_pdc_move`, the single door every transition goes
through, so a custody change cannot happen without one. They are derived from
`CUSTODY_STATES` rather than from a second hand-written list of the states
that count as custody: that tuple is already guarded by a test walking every
member of `PDC_STATES`, and a second copy here would be the defect CLAUDE.md
names.

Nothing edits an event afterwards. It is evidence about a physical fact at a
moment, and a record that can be rewritten is not evidence — the same reason
the move-in inspection baseline is immutable (BR-095).
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

CUSTODY_EVENTS = [
    ("received", "Taken into custody"),
    ("released", "Released from custody"),
]

# Written once, by the transition. Everything here is a statement about what
# physically happened, so none of it is editable afterwards.
RECORDED_FIELDS = (
    "payment_id",
    "event",
    "occurred_on",
    "user_id",
    "from_state",
    "to_state",
)


class C2pChequeCustodyEvent(models.Model):
    _name = "c2p.cheque.custody.event"
    _description = "Cheque Custody Event"
    _order = "occurred_on desc, id desc"

    payment_id = fields.Many2one(
        "account.payment",
        string="Cheque",
        required=True,
        ondelete="cascade",
        index=True,
    )
    event = fields.Selection(CUSTODY_EVENTS, required=True)
    occurred_on = fields.Datetime(required=True, default=fields.Datetime.now)
    user_id = fields.Many2one(
        "res.users",
        string="Recorded By",
        required=True,
        default=lambda self: self.env.user,
        help="The member of staff who moved the instrument. Not the counterparty.",
    )
    from_state = fields.Char(required=True)
    to_state = fields.Char(required=True)

    counterparty_id = fields.Many2one(
        "res.partner",
        string="Counterparty",
        help="Who handed the instrument over, or who it was handed back to.",
    )
    acknowledged = fields.Boolean(
        help="The counterparty acknowledged the handover. §6.2 asks for it; it is "
        "recorded rather than required, because a refusal to sign is itself a "
        "fact worth keeping and blocking the move would lose it."
    )
    acknowledgement_note = fields.Text()

    lease_id = fields.Many2one(related="payment_id.lease_id", store=True, string="Tenancy")
    company_id = fields.Many2one(related="payment_id.company_id", store=True, index=True, readonly=True)

    def _compute_display_name(self):
        labels = dict(CUSTODY_EVENTS)
        for rec in self:
            cheque = rec.payment_id.cheque_no or rec.payment_id.display_name or ""
            rec.display_name = f"{labels.get(rec.event, rec.event)} · {cheque}"

    def write(self, vals):
        """Only the acknowledgement may be added afterwards.

        A counterparty often signs later than the handover, so that one has to
        stay open. The facts of the move do not: an editable custody record
        proves nothing about who held the instrument.
        """
        recorded = [f for f in RECORDED_FIELDS if f in vals]
        if recorded:
            raise UserError(
                self.env._(
                    "%(fields)s cannot change on a custody event. It records what "
                    "physically happened at a moment; correct it by recording the "
                    "move that actually took place.",
                    fields=", ".join(recorded),
                )
            )
        return super().write(vals)

    def unlink(self):
        raise UserError(
            self.env._(
                "Custody events are not deleted. A cheque withdrawn before banking is "
                "Cancelled, which keeps the trail; deleting it destroys the only record "
                "of who held the instrument."
            )
        )


class AccountPaymentCustody(models.Model):
    _inherit = "account.payment"

    custody_event_ids = fields.One2many(
        "c2p.cheque.custody.event",
        "payment_id",
        string="Custody Trail",
        readonly=True,
    )
    custody_user_id = fields.Many2one(
        "res.users",
        string="Held By",
        compute="_compute_custody",
        store=True,
        help="Who took this instrument into custody, from the custody trail.",
    )
    custody_since = fields.Datetime(compute="_compute_custody", store=True)

    @api.depends("custody_event_ids.event", "custody_event_ids.occurred_on")
    def _compute_custody(self):
        """The most recent receipt, and nothing if it has since been released.

        Stored, because "which cheques is this person holding" is a question
        the register has to be able to filter on, and a non-stored compute
        cannot appear in a search domain at all.
        """
        for rec in self:
            # _order is already most-recent-first, but sorting here rather
            # than relying on it keeps the compute honest if the order ever
            # changes for display reasons.
            events = rec.custody_event_ids.sorted(lambda e: (e.occurred_on, e.id), reverse=True)
            latest = events[:1]
            if latest and latest.event == "received":
                rec.custody_user_id = latest.user_id
                rec.custody_since = latest.occurred_on
            else:
                rec.custody_user_id = False
                rec.custody_since = False
