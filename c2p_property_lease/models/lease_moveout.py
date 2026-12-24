"""BR-108, BR-096, BR-107: moving a tenant out, from the request to the refund.

Before this, move-out was three disconnected acts: Give Notice, a Terminate
wizard that wrote a deposit sum into the chatter, and the nightly expiry. None
of them asked whether the unit had been inspected, the keys returned, the DEWA
account cleared or the deposit settled, and the unit could be made re-lettable
while any of those was still open.

The sequence is the one proposed in the to-be workflows paper (section 3),
which reconciles Sinclair's two documents: the onboarding swimlane has Leasing
approve the inspection, the accounts workflow has Management approve the
calculation. Both approvals are kept, one at each money decision:

    Requested -> Dues Calculated -> Inspection Approved -> Inspected
              -> Settlement Proposed -> Settlement Approved -> Done

Who approves is OD-06's to answer. Meanwhile `group_property_manager` holds
both gates, as it does for cheque exceptions, and the self-approval refusal -
which does not depend on OD-06 - is enforced on its own.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

MOVEOUT_STATES = [
    ("requested", "Requested"),
    ("dues_calculated", "Dues Calculated"),
    ("inspection_approved", "Inspection Approved"),
    ("inspected", "Inspected"),
    ("settlement_proposed", "Settlement Proposed"),
    ("settlement_approved", "Settlement Approved"),
    ("done", "Done"),
    ("cancelled", "Cancelled"),
]
CLOSED_MOVEOUT_STATES = ("done", "cancelled")
# The two decisions. Reaching either is the privileged act, so write() checks
# the approver whatever context the caller passes.
APPROVAL_STATES = ("inspection_approved", "settlement_approved")

REQUEST_CHANNELS = [
    ("form", "Move-Out Request Form"),
    ("email", "Email"),
    ("whatsapp", "WhatsApp"),
    ("call", "Phone Call"),
    ("other", "Other"),
]

# The settlement's inputs. Once Management has approved a settlement, the
# figures it approved cannot change underneath it: a refund approved at one
# amount and paid at another is the exact failure BRD §8.4 is about.
MONEY_FIELDS = (
    "outstanding_rent",
    "penalty_amount",
    "maintenance_charges",
    "deposit_held",
    "settlement_amount",
)

# What has to be true before the case can close (BR-108). Each is a
# (field, label) pair so the refusal names every gap at once. Returned or
# cancelled cheques are not here: they are read from the cheque register in
# `_unresolved_cheques`, because a tick would be a claim and the register is
# the evidence.
COMPLETION_CHECKS = (
    ("keys_returned", "keys and access cards returned"),
    ("dewa_clearance", "DEWA clearance certificate received"),
    ("accounting_posted", "credit notes and maintenance charges posted"),
    ("refund_settled", "refund paid, or the balance collected"),
    ("tenant_acknowledged", "tenant acknowledgement received"),
)

STATE_MOVE_CONTEXT_KEY = "c2p_moveout_state_recorded"


class C2pLeaseMoveout(models.Model):
    _name = "c2p.lease.moveout"
    _description = "Tenant Move-Out"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "move_out_date desc, id desc"
    _check_company_auto = True

    lease_id = fields.Many2one(
        "c2p.lease",
        required=True,
        ondelete="restrict",
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(related="lease_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    unit_id = fields.Many2one(related="lease_id.unit_id", store=True)
    building_id = fields.Many2one(related="lease_id.building_id", store=True)
    tenant_id = fields.Many2one(related="lease_id.tenant_id", store=True)

    state = fields.Selection(MOVEOUT_STATES, default="requested", required=True, tracking=True)

    # --- 1. the request (Admin)
    request_date = fields.Date(required=True, default=fields.Date.context_today)
    request_channel = fields.Selection(REQUEST_CHANNELS, required=True, default="form")
    move_out_date = fields.Date(required=True, tracking=True)
    inspection_date = fields.Date(tracking=True)

    # --- 2. dues (Accounts). BR-107: from posted records, as of a stated date.
    outstanding_rent = fields.Monetary(
        readonly=True,
        help="Unpaid tenant invoices dated on or before the move-out date, as posted when the dues were calculated.",
    )
    penalty_amount = fields.Monetary(
        help="Early-exit or short-notice penalty under the tenancy contract. The rule itself is open decision OD-03."
    )
    penalty_reason = fields.Char()
    dues_by_id = fields.Many2one("res.users", string="Dues Calculated By", readonly=True, copy=False)

    # --- 3. inspection approval (Leasing Manager)
    inspection_approved_by_id = fields.Many2one(
        "res.users", string="Inspection Approved By", readonly=True, copy=False, tracking=True
    )
    inspection_approved_on = fields.Datetime(readonly=True, copy=False)

    # --- 4. inspection (Maintenance Supervisor)
    inspected_by_id = fields.Many2one("res.users", string="Inspected By", readonly=True, copy=False)
    inspection_notes = fields.Text(help="Condition found, and what each maintenance charge is for.")
    maintenance_charges = fields.Monetary(help="Damage and repair charges from the inspection (BR-096).")

    # --- 5. settlement (Accounts)
    deposit_held = fields.Monetary(
        readonly=True, help="The security deposit, as held when the settlement was proposed."
    )
    settlement_amount = fields.Monetary(
        readonly=True,
        help="Deposit less outstanding rent, penalty and maintenance charges. "
        "Positive: refund due to the tenant. Negative: balance due from the tenant.",
    )
    settlement_by_id = fields.Many2one("res.users", string="Settlement Prepared By", readonly=True, copy=False)

    # --- 6. settlement approval (Management)
    settlement_approved_by_id = fields.Many2one(
        "res.users", string="Settlement Approved By", readonly=True, copy=False, tracking=True
    )
    settlement_approved_on = fields.Datetime(readonly=True, copy=False)

    # --- 7. closing checks (Admin and Accounts)
    keys_returned = fields.Boolean(tracking=True)
    dewa_clearance = fields.Boolean(string="DEWA Clearance Received", tracking=True)
    accounting_posted = fields.Boolean(string="Credit Notes And Charges Posted", tracking=True)
    refund_settled = fields.Boolean(string="Refund Paid Or Balance Collected", tracking=True)
    tenant_acknowledged = fields.Boolean(string="Tenant Acknowledgement Received", tracking=True)
    # compute_sudo, and sudo in _unresolved_cheques: the same list has to come
    # back whoever opens the case. See the note there.
    completion_blockers = fields.Char(compute="_compute_completion_blockers", compute_sudo=True, string="Still Open")
    completed_by_id = fields.Many2one("res.users", string="Closed By", readonly=True, copy=False)
    completed_on = fields.Datetime(readonly=True, copy=False)

    @api.depends("lease_id.name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._("Move-out – %(lease)s", lease=rec.lease_id.name or "")

    @api.depends(
        *(f for f, _ in COMPLETION_CHECKS),
        "lease_id.payment_ids.pdc_state",
        "lease_id.document_check_ids.level",
        "lease_id.company_id.c2p_documents_hold_steps",
        "lease_id.payment_ids.maturity_date",
        "move_out_date",
    )
    def _compute_completion_blockers(self):
        for rec in self:
            missing = [label for field, label in COMPLETION_CHECKS if not rec[field]]
            # The move-out papers hold the close only while the company holds
            # steps for their documents (NS-021). Where it does not, they are
            # not a blocker, and `action_complete` records them instead.
            if rec.lease_id.company_id.c2p_documents_hold_steps:
                missing += rec._move_out_documents_short().mapped("requirement_id.name")
            cheques = rec._unresolved_cheques()
            if cheques:
                missing.append(
                    self.env._("%(count)s cheque(s) after the move-out date still to return", count=len(cheques))
                )
            rec.completion_blockers = ", ".join(missing)

    def _move_out_documents_short(self):
        """The move-out papers still outstanding. One reading, used by the
        blockers above and by the note `action_complete` leaves when the
        company is not holding steps for them."""
        self.ensure_one()
        # sudo: whether the papers are in, not whether this user may open them.
        return self.lease_id.sudo()._tenant_documents_short_of("tenant_move_out")

    def _unresolved_cheques(self):
        """Cheques for rent after the tenant has gone, still in our hands or
        still expected. They must be returned (Cancelled) before the case
        closes, or the register goes on counting cover for a tenancy that has
        ended - and a cheque deposited later would be taking money not owed."""
        self.ensure_one()

        def due(p):
            return p.maturity_date or p.date

        # sudo: from Odoo 20 a user with no permission on account.payment
        # reads this relation as empty. The agent who closes the case is such
        # a user, so the check passed with a cheque still in the drawer -
        # test_a_cheque_for_after_the_move_out_blocks_closing went green on 19
        # and red on 20 on this line alone.
        return self.sudo().lease_id.payment_ids.filtered(
            lambda p: p.pdc_state in ("expected", "held") and due(p) and due(p) > self.move_out_date
        )

    # ------------------------------------------------------------- constraints
    @api.constrains("state", "lease_id")
    def _check_one_open_moveout(self):
        for rec in self.filtered(lambda r: r.state not in CLOSED_MOVEOUT_STATES):
            clash = self.search_count(
                [
                    ("lease_id", "=", rec.lease_id.id),
                    ("state", "not in", CLOSED_MOVEOUT_STATES),
                    ("id", "!=", rec.id),
                ]
            )
            if clash:
                raise ValidationError(self.env._("%s already has a move-out in progress.", rec.lease_id.display_name))

    @api.constrains("penalty_amount", "penalty_reason", "maintenance_charges", "inspection_notes")
    def _check_amounts_are_explained(self):
        for rec in self:
            if rec.penalty_amount < 0 or rec.maintenance_charges < 0:
                raise ValidationError(self.env._("Penalties and maintenance charges cannot be negative."))
            if rec.penalty_amount and not rec.penalty_reason:
                raise ValidationError(self.env._("A penalty needs its reason."))
            if rec.maintenance_charges and not rec.inspection_notes:
                raise ValidationError(self.env._("Maintenance charges need the inspection notes that justify them."))

    # -------------------------------------------------------------- lifecycle
    @api.model_create_multi
    def create(self, vals_list):
        """A move-out starts as a request, against a running tenancy, and puts
        it under notice - the unit is still occupied, but leaving."""
        for vals in vals_list:
            if vals.get("state", "requested") != "requested":
                raise UserError(self.env._("A move-out is created as a request and moves on through its steps."))
            for field in ("outstanding_rent", "deposit_held", "settlement_amount"):
                vals.pop(field, None)
        records = super().create(vals_list)
        for rec in records:
            lease = rec.lease_id
            if lease.state not in ("active", "notice"):
                raise UserError(
                    self.env._(
                        "%(lease)s is not running, so there is no one to move out.",
                        lease=lease.display_name,
                    )
                )
            if lease.state == "active":
                lease.action_give_notice()
            lease.message_post(
                body=self.env._(
                    "Move-out requested by %(channel)s for %(date)s.",
                    channel=dict(REQUEST_CHANNELS)[rec.request_channel],
                    date=rec.move_out_date,
                )
            )
        return records

    def write(self, vals):
        """The rules on the transition, not the button (CLAUDE.md).

        `state` is writable and the form shows a status bar, so a guard that
        lived only in the action methods would guard nothing. A move into an
        approval state checks the approver whatever context is passed; any
        other move needs the transition methods. Approved money is frozen.
        """
        money = [f for f in MONEY_FIELDS if f in vals]
        if money:
            for rec in self:
                if rec.state in ("settlement_approved", "done") and any(rec[f] != vals[f] for f in money):
                    raise UserError(
                        self.env._(
                            "The settlement for %(lease)s has been approved, so its figures cannot change.",
                            lease=rec.lease_id.display_name,
                        )
                    )
        target = vals.get("state")
        if target:
            for rec in self:
                if rec.state == target:
                    continue
                if target in APPROVAL_STATES:
                    rec._check_approver(target)
                elif not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
                    raise UserError(
                        self.env._(
                            "The status of a move-out cannot be set directly. Use the buttons, which check each step."
                        )
                    )
        return super().write(vals)

    def _set_state(self, target, **extra):
        self.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write({"state": target, **extra})

    def _require(self, *allowed_from):
        labels = dict(MOVEOUT_STATES)
        for rec in self:
            if rec.state not in allowed_from:
                raise UserError(
                    self.env._(
                        "This move-out is %(state)s, so that step is not available.",
                        state=labels[rec.state],
                    )
                )

    def _check_approver(self, target):
        """OD-06 has not said who approves, so the Leasing Manager group holds
        both gates, as for cheque exceptions; the person is recorded, so
        re-pointing the gate later loses no history.

        Self-approval is refused independently of OD-06: BRD §8.4 forbids it
        for refunds outright, and a wrong group mapping would not weaken it.
        """
        if not self.env.user.has_group("c2p_property_lease.group_property_manager"):
            raise UserError(self.env._("Only a Leasing Manager may approve a move-out step."))
        for rec in self:
            if target == "inspection_approved":
                rec._require("dues_calculated")
                preparer = rec.dues_by_id
            else:
                rec._require("settlement_proposed")
                preparer = rec.settlement_by_id
            if preparer == self.env.user:
                raise UserError(
                    self.env._(
                        "You prepared these figures, so you cannot approve them. BRD §8.4 forbids "
                        "self-approval of refunds."
                    )
                )

    # ------------------------------------------------------------------ steps
    def action_calculate_dues(self):
        """Step 2. Outstanding rent is read from posted invoices, never typed."""
        self._require("requested", "dues_calculated")
        for rec in self:
            rec._set_state(
                "dues_calculated",
                outstanding_rent=rec.lease_id._posted_outstanding(rec.move_out_date),
                dues_by_id=self.env.uid,
            )

    def action_approve_inspection(self):
        """Step 3, Leasing Manager."""
        for rec in self:
            rec.write(
                {
                    "state": "inspection_approved",
                    "inspection_approved_by_id": self.env.uid,
                    "inspection_approved_on": fields.Datetime.now(),
                }
            )

    def action_record_inspection(self):
        """Step 4, Maintenance Supervisor. Charges and notes are entered on the
        form first; this records who inspected and moves the case on."""
        self._require("inspection_approved")
        self._set_state("inspected", inspected_by_id=self.env.uid)

    def action_propose_settlement(self):
        """Step 5, Accounts. The deposit is what was received, read from the
        ledger at this moment, and not what the contract asked for."""
        self._require("inspected", "settlement_proposed")
        for rec in self:
            deposit = rec.lease_id.deposit_received
            rec._set_state(
                "settlement_proposed",
                deposit_held=deposit,
                settlement_amount=deposit - rec.outstanding_rent - rec.penalty_amount - rec.maintenance_charges,
                settlement_by_id=self.env.uid,
            )
            # A deposit taken and never recorded would be settled as if it had
            # not been taken, and the tenant refunded too little.
            agreed = rec.lease_id.security_deposit
            if rec.currency_id.compare_amounts(agreed, deposit):
                rec.message_post(
                    body=self.env._(
                        "The contract asks for a deposit of %(agreed)s and the accounts show "
                        "%(held)s held. Resolve the difference before approving this settlement.",
                        agreed=f"{agreed:,.2f}",
                        held=f"{deposit:,.2f}",
                    )
                )

    def action_approve_settlement(self):
        """Step 6, Management."""
        for rec in self:
            rec.write(
                {
                    "state": "settlement_approved",
                    "settlement_approved_by_id": self.env.uid,
                    "settlement_approved_on": fields.Datetime.now(),
                }
            )
            rec.lease_id._release_deposit()
            if rec.penalty_amount or rec.maintenance_charges:
                rec.message_post(
                    body=self.env._(
                        "The penalty and maintenance charges still need an invoice. None is raised here "
                        "because their VAT treatment has not been confirmed."
                    )
                )

    def action_view_documents(self):
        self.ensure_one()
        self.lease_id.action_build_tenant_file()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Move-Out Documents"),
            "res_model": "c2p.document.check",
            "view_mode": "list,form",
            "domain": [("lease_id", "=", self.lease_id.id), ("stage", "=", "tenant_move_out")],
        }

    def action_complete(self):
        """Step 7. Closes the case, the tenancy and the unit's occupation.

        The tenancy closes as Terminated when the tenant left before its end
        date and Expired otherwise. The nightly expiry may already have closed
        it; that is left alone. The unit goes to Vacant, and the turnaround
        back to Available is refused while any case on it is open.
        """
        self._require("settlement_approved")
        for rec in self:
            # A tenancy older than the move-out list has no lines to be short
            # of until they are built.
            rec.lease_id.action_build_tenant_file()
            rec.invalidate_recordset(["completion_blockers"])
            if rec.completion_blockers:
                raise UserError(
                    self.env._(
                        "The move-out for %(lease)s cannot close yet. Still open: %(missing)s.",
                        lease=rec.lease_id.display_name,
                        missing=rec.completion_blockers,
                    )
                )
            # Only reachable with the document hold switched off: with it on,
            # these are among the blockers refused just above.
            short = rec._move_out_documents_short()
            if short:
                rec.message_post(
                    body=self.env._(
                        "Closed with documents outstanding: %(missing)s. Holding a step for "
                        "its documents is switched off in Settings.",
                        missing=", ".join(short.mapped("requirement_id.name")),
                    )
                )
            rec._set_state("done", completed_by_id=self.env.uid, completed_on=fields.Datetime.now())
            lease = rec.lease_id
            if lease.state in ("active", "notice"):
                if rec.move_out_date < lease.date_end:
                    lease._set_state("terminated", date_end=rec.move_out_date)
                else:
                    lease._set_state("expired")
                if lease.subscription_id and "subscription_state" in lease.subscription_id._fields:
                    lease.subscription_id.write({"subscription_state": "6_churn"})
            if lease.unit_id.current_lease_id == lease:
                lease.unit_id._set_state("vacant", current_lease_id=False)
            lease.message_post(
                body=self.env._(
                    "Move-out closed. Settlement %(amount)s, approved by %(approver)s.",
                    amount=f"{rec.settlement_amount:,.2f}",
                    approver=rec.settlement_approved_by_id.name,
                )
            )

    def action_cancel(self):
        """The tenant withdraws before the settlement is approved. The notice
        given at the request is withdrawn with it (status_matrix §1: Under
        Notice -> Occupied, notice withdrawn)."""
        self._require("requested", "dues_calculated", "inspection_approved", "inspected", "settlement_proposed")
        for rec in self:
            rec._set_state("cancelled")
            lease = rec.lease_id
            if lease.state == "notice":
                lease._set_state("active")
                if lease.unit_id.current_lease_id == lease and lease.unit_id.state == "notice":
                    lease.unit_id._set_state("occupied")
