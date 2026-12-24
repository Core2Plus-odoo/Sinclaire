"""BR-187: a tenant's request to postpone presentation of a cheque.

The client's accounts workflow (§7.7) asks to "record cheque-hold requests from
tenants, including applicable penalties, where approved".

Deliberately **not** a new `pdc_state`. A held cheque stays in the register and
its original due date has to remain visible, which a status move would lose: the
register would show the new date as though it had always been the due date, and
the fact that the tenant asked for time would survive only in the chatter. So a
hold is a dated record against the instrument, the way an exception is a record
against a lease — and `PDC_TRANSITIONS` is untouched, which is why the register's
buttons and the §3 table still agree.

Note the near-collision in the vocabulary. `pdc_state == "held"` means **In
Hand** — the cheque is physically in the drawer. A *hold request* is a tenant
asking for a later presentation date. They are unrelated, and this model is
named `...hold.request` so that no screen or domain confuses the two.

Who may approve, and what penalty applies, are **not** decided here. The BRD is
silent on both, so OD-11 and OD-12 carry them; this builds the mechanism without
inventing the values, as CLAUDE.md requires.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .account_payment import HOLDABLE_STATES
from .account_payment import PDC_STATES

HOLD_STATES = [
    ("requested", "Requested"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("withdrawn", "Withdrawn"),
]

# Only a request still awaiting a decision blocks another being raised. An
# APPROVED hold is finished: the cheque has already moved, and a tenant who
# needs more time again is making a new request, not amending a settled one.
# Including "approved" here meant a cheque could be postponed exactly once in
# its life, which no one asked for and the second-hold test caught.
#
# Whether there is a LIMIT on repeated holds is a policy question, not an
# engineering one, and is logged with OD-12 rather than invented here.
PENDING_STATES = ("requested",)

# Reaching either is the privileged act: it moves money's timing. Guarded on
# write, not only in the action.
DECISION_STATES = ("approved", "rejected")

# Set by `_set_state`, so the actions can record a decision while a hand-written
# state change still cannot. A convention, not a boundary (CLAUDE.md) — which is
# why `_check_approver` below ignores it.
STATE_MOVE_CONTEXT_KEY = "c2p_hold_state_recorded"

# The evidence, fixed when the request is made. Without a refusal in write() an
# approved request could be re-pointed at a different cheque, or the requester
# swapped so a manager could approve their own.
FROZEN_FIELDS = ("payment_id", "requested_by_id", "original_date")

# Written by the decision and by nothing else.
DECISION_FIELDS = ("decided_by_id", "decision_date")


class C2pChequeHoldRequest(models.Model):
    _name = "c2p.cheque.hold.request"
    _description = "Cheque Hold Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "request_date desc, id desc"

    payment_id = fields.Many2one(
        "account.payment",
        string="Cheque",
        required=True,
        ondelete="cascade",
        index=True,
        tracking=True,
    )
    lease_id = fields.Many2one(related="payment_id.lease_id", store=True, string="Tenancy")
    request_date = fields.Date(default=fields.Date.context_today, required=True, tracking=True)

    # Captured at creation, never recomputed. This is the whole point of the
    # model: whatever the presentation date becomes, the date the cheque was
    # originally due stays on the record.
    original_date = fields.Date(
        string="Original Due Date",
        required=True,
        help="The presentation date the cheque carried when the hold was requested.",
    )
    new_date = fields.Date(
        string="Requested New Date",
        required=True,
        tracking=True,
        help="The date the tenant is asking the cheque be presented on instead.",
    )
    reason = fields.Text(required=True, help="Why the tenant is asking for time. Recorded as given.")

    state = fields.Selection(HOLD_STATES, default="requested", required=True, tracking=True)
    requested_by_id = fields.Many2one("res.users", string="Requested By", readonly=True)
    decided_by_id = fields.Many2one("res.users", string="Decided By", readonly=True, tracking=True)
    decision_date = fields.Datetime(readonly=True)
    decision_note = fields.Text(help="The approver's note, and the reason when a request is rejected.")

    # BR-187 says "any penalty charged". The amount is recorded here; raising it
    # as a receivable is a charge under BR-110 and is not invented in this
    # model — OD-12 owes the policy that decides whether one applies at all.
    penalty_amount = fields.Monetary(
        default=0.0,
        currency_field="currency_id",
        help="Penalty agreed for the postponement, if any. Zero where none was charged.",
    )
    currency_id = fields.Many2one(related="payment_id.currency_id", store=True, readonly=True)

    # BR-004 gives two legal entities, and this model shipped without the field
    # at all. The registry guard in `test_security` only checks that a model
    # *carrying* company_id has a rule scoping it, so a model with no field slid
    # past the other side of it - which is what happened here. Taken from the
    # payment rather than the lease, as the sibling models do, because
    # `payment_id` is required and `lease_id` may be empty on a cheque that is
    # not yet attached to a tenancy.
    company_id = fields.Many2one(related="payment_id.company_id", store=True, index=True, readonly=True)

    days_postponed = fields.Integer(compute="_compute_days_postponed", store=True)

    @api.depends("original_date", "new_date")
    def _compute_days_postponed(self):
        for rec in self:
            rec.days_postponed = (rec.new_date - rec.original_date).days if rec.original_date and rec.new_date else 0

    def _compute_display_name(self):
        for rec in self:
            cheque = rec.payment_id.cheque_no or rec.payment_id.display_name or ""
            rec.display_name = f"Hold · {cheque}" if cheque else "Hold"

    # ------------------------------------------------------------- integrity
    @api.constrains("new_date", "original_date")
    def _check_dates(self):
        for rec in self:
            if rec.new_date and rec.original_date and rec.new_date <= rec.original_date:
                raise ValidationError(
                    self.env._(
                        "A hold moves a cheque later. %(new)s is not after the original due date %(old)s.",
                        new=rec.new_date,
                        old=rec.original_date,
                    )
                )

    @api.constrains("state", "payment_id")
    def _check_one_open_request(self):
        for rec in self:
            if rec.state not in PENDING_STATES:
                continue
            clash = self.search_count(
                [("payment_id", "=", rec.payment_id.id), ("state", "in", PENDING_STATES), ("id", "!=", rec.id)]
            )
            if clash:
                raise ValidationError(
                    self.env._(
                        "That cheque already has an open hold request. Decide or withdraw it before raising another."
                    )
                )

    @api.constrains("payment_id")
    def _check_cheque_can_be_held(self):
        """Only an instrument that has not reached the bank can be postponed.

        A deposited cheque is with the bank and a cleared, bounced, replaced or
        cancelled one is finished; moving the presentation date on any of them
        would describe something that did not happen.
        """
        labels = dict(PDC_STATES)
        for rec in self:
            state = rec.payment_id.pdc_state
            if state not in HOLDABLE_STATES:
                raise ValidationError(
                    self.env._(
                        "Cheque %(cheque)s is %(state)s and cannot be put on hold.",
                        cheque=rec.payment_id.cheque_no or rec.payment_id.display_name,
                        state=labels.get(state, state),
                    )
                )

    # ----------------------------------------------------------------- create
    @api.model_create_multi
    def create(self, vals_list):
        """A new record is always a *request*, by whoever created it.

        Same fix as `c2p.lease.cheque.exception`: without this,
        `create({"state": "approved"})` produces an approved hold no manager has
        seen, and a manager can name a colleague as requester and then decide
        their own request. The original due date is taken from the cheque rather
        than from the form, because it is evidence.
        """
        for vals in vals_list:
            if vals.get("state", "requested") != "requested":
                raise UserError(
                    self.env._(
                        "A cheque hold is created as a request. It is approved or rejected "
                        "afterwards, by a manager who did not request it."
                    )
                )
            for field in DECISION_FIELDS:
                vals.pop(field, None)
            vals["requested_by_id"] = self.env.uid
            payment = self.env["account.payment"].browse(vals.get("payment_id"))
            if payment.exists():
                vals["original_date"] = payment.date
        records = super().create(vals_list)
        for rec in records:
            # sudo for the chatter note only. The property roles hold rights on
            # this model and on the lease, but not write on `account.payment`, and
            # `message_post` writes a mail.message against that record. The user has
            # already been allowed to raise the request; refusing them the audit
            # entry that records it would lose the trail, not add a control.
            rec.payment_id.sudo().message_post(
                body=self.env._(
                    "Hold requested by %(user)s: present on %(new)s instead of %(old)s.",
                    user=rec.requested_by_id.display_name,
                    new=rec.new_date,
                    old=rec.original_date,
                )
            )
        return records

    # ------------------------------------------------------------------ write
    def write(self, vals):
        """The decision is a transition, so it is guarded here and not only in the action.

        `state` is writable and a status-bar widget writes it directly, so a
        guard living only in `action_approve` would guard nothing.

        The approver check is here as well, and it ignores the context key.
        Until NS-025 it ran only in the two actions, which left the key as the
        whole of the control: anyone holding write access who set it could
        approve a hold - their own included - by writing `state`, and name
        whoever they liked as having decided it. `_check_approver` has always
        said the key is no boundary; this is where that becomes true.
        """
        target = vals.get("state")
        deciding = self.filtered(lambda rec: rec.state != target) if target in DECISION_STATES else self.browse()
        if deciding:
            deciding._check_approver()
            if any(rec.state not in PENDING_STATES for rec in deciding):
                raise UserError(self.env._("Only a requested hold can be decided."))
        self._check_write_is_allowed(vals)
        if not deciding:
            return super().write(vals)
        # Whoever passed the check above is who decided, whatever the caller
        # wrote. Stamped on the records being decided and on no others, so a
        # write across several holds cannot re-sign one settled earlier.
        decided = {**vals, "decided_by_id": self.env.uid, "decision_date": fields.Datetime.now()}
        super(C2pChequeHoldRequest, deciding).write(decided)
        settled = self - deciding
        return super(C2pChequeHoldRequest, settled).write(vals) if settled else True

    def _check_write_is_allowed(self, vals):
        if "state" in vals and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            for rec in self:
                if rec.state != vals["state"]:
                    raise UserError(
                        self.env._(
                            "Use the buttons on the hold request. Each decision is checked "
                            "and recorded against the cheque."
                        )
                    )
        frozen = [f for f in FROZEN_FIELDS if f in vals]
        if frozen:
            for rec in self:
                if any(vals[f] != (rec[f].id if isinstance(rec[f], models.Model) else rec[f]) for f in frozen):
                    raise UserError(
                        self.env._(
                            "The cheque, the requester and the original due date are the "
                            "evidence for this hold and cannot be changed after it is raised."
                        )
                    )
        if any(f in vals for f in DECISION_FIELDS) and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            raise UserError(self.env._("Who decided a hold, and when, is written by the decision itself."))

    # ----------------------------------------------------------- the decision
    def _check_approver(self):
        """Who may decide a hold is OD-11; this holds the gate meanwhile.

        `group_property_manager` is the closest role the module defines, and
        `decided_by_id` records the actual person, so re-pointing this at the
        real role later loses no history.

        The self-approval refusal does not wait on OD-11. A tenant's request for
        more time is a credit decision, and the person who raised it is not the
        person who should grant it — the same principle §8.4 states for cheque
        exceptions. This deliberately ignores STATE_MOVE_CONTEXT_KEY: a context
        key is a convention, and for a privileged act the bypass would just move
        one layer down.
        """
        if not self.env.user.has_group("c2p_property_lease.group_property_manager"):
            raise UserError(self.env._("Only a property manager may decide a cheque hold request."))
        for rec in self:
            if rec.requested_by_id and rec.requested_by_id.id == self.env.uid:
                raise UserError(self.env._("A cheque hold cannot be approved by the person who requested it."))

    def _set_state(self, target, note=None):
        self.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write(
            {
                "state": target,
                "decided_by_id": self.env.uid,
                "decision_date": fields.Datetime.now(),
                **({"decision_note": note} if note else {}),
            }
        )

    def action_approve(self):
        """Approve, and move the cheque's presentation date.

        The cheque keeps its `pdc_state`: it is still in hand, or still expected.
        Only the date it will be presented on changes, and `original_date` on
        this record keeps what it was.
        """
        self._check_approver()
        for rec in self:
            if rec.state != "requested":
                raise UserError(self.env._("Only a requested hold can be approved."))
        self._set_state("approved")
        for rec in self:
            # sudo is deliberate here, and narrow. Moving the presentation date is
            # the whole effect of an approved hold, and the control that guards it
            # has just run above: a manager, and not the person who asked. Property
            # managers are not granted write on `account.payment` - that belongs to
            # accounting - so without this the approval would be refused after the
            # decision had been recorded, leaving the hold approved and the cheque
            # unmoved.
            rec.payment_id.sudo().with_context(**{rec.payment_id.PDC_MOVE_CONTEXT_KEY: True}).write(
                {"date": rec.new_date}
            )
            rec.payment_id.sudo().message_post(
                body=self.env._(
                    "Hold approved by %(user)s: presentation moved from %(old)s to %(new)s (%(days)s days).%(penalty)s",
                    user=self.env.user.display_name,
                    old=rec.original_date,
                    new=rec.new_date,
                    days=rec.days_postponed,
                    penalty=(self.env._(" Penalty agreed: %s.", rec.penalty_amount) if rec.penalty_amount else ""),
                )
            )

    def action_reject(self):
        self._check_approver()
        for rec in self:
            if rec.state != "requested":
                raise UserError(self.env._("Only a requested hold can be rejected."))
        self._set_state("rejected")
        for rec in self:
            rec.payment_id.sudo().message_post(
                body=self.env._("Hold rejected by %s. The cheque keeps its original date.", self.env.user.display_name)
            )

    def action_withdraw(self):
        """The requester takes it back. Not a decision, so no approver check."""
        for rec in self:
            if rec.state != "requested":
                raise UserError(self.env._("Only a requested hold can be withdrawn."))
        self.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write({"state": "withdrawn"})
