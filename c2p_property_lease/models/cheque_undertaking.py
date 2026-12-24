"""BR-045, BR-046: a third party paying the tenant's rent, and what that costs.

BR-047 already records *that* a cheque was signed by somebody other than the
tenant - `account.payment.is_third_party`. It records nothing about whether we
were entitled to accept it. These two requirements supply the entitlement:
§4.2.3 wants a signed undertaking and management approval **before the cheque
is accepted**, with the payer's relationship, identity, bank and acceptance of
responsibility recorded, and activation blocked where either is missing.

The undertaking is held per tenancy and drawer, not per cheque. A tenant's
employer handing over four cheques for one tenancy signs one undertaking, and
modelling it per cheque would ask for the same signature four times and leave
four records to keep in step - the duplication this codebase keeps paying for.
`_check_cheque_matches_undertaking` is what connects the two: a cheque is
covered when an approved undertaking on its tenancy names its drawer.

BR-046 says "block activation", and activation is a transition, so the refusal
sits in `c2p.lease.write` beside BR-075's rather than only in the button. A
status-bar widget writes `state` directly; a guard that only sits in the action
guards nothing, which this repository has already learned twice.

Who may approve is OD-11's question, unanswered, so `group_property_manager`
holds the gate meanwhile exactly as it does for cheque exceptions and holds.
The refusal to approve one's own undertaking does not wait on that: §8.4 states
it as a principle, and it is the half of the control a wrong role mapping would
not weaken.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

UNDERTAKING_STATES = [
    ("draft", "Draft"),
    ("submitted", "Submitted"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("withdrawn", "Withdrawn"),
]

# Only a submitted undertaking can be decided. Kept narrow deliberately: the
# cheque-hold model shipped with "approved" in its open set, copied from the
# exception model where that is correct, and a cheque could be held exactly
# once as a result.
PENDING_STATES = ("submitted",)

# Reaching either is the privileged act - accepting, or refusing, somebody
# else's cheque - so both are guarded on the write and not only in the action.
DECISION_STATES = ("approved", "rejected")

# The state a cheque is covered by. Anything else is not entitlement.
COVERING_STATES = ("approved",)

# Set by the data-load path. A convention for the audit trail, never a
# boundary: `_check_approver` ignores it, because a privileged act whose
# bypass is a context key is not guarded at all.
STATE_MOVE_CONTEXT_KEY = "c2p_undertaking_state_recorded"

# Evidence. Once approved these are what the approval was given against, so
# they stop being editable - the fault found in the exception model, where an
# approved record could be re-pointed at a different payer afterwards.
PAYER_ID_FIELDS = ("payer_passport", "payer_visa", "payer_emirates_id")

FROZEN_FIELDS = ("lease_id", "drawer_partner_id", "submitted_by_id", *PAYER_ID_FIELDS)

DECISION_FIELDS = ("approved_by_id", "decision_date")

RELATIONSHIPS = [
    ("employer", "Employer"),
    ("family", "Family member"),
    ("company", "Related company"),
    ("guarantor", "Guarantor"),
    ("other", "Other"),
]


class C2pChequeUndertaking(models.Model):
    _name = "c2p.cheque.undertaking"
    _description = "Third-Party Cheque Undertaking"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "submit_date desc, id desc"

    lease_id = fields.Many2one(
        "c2p.lease",
        string="Tenancy",
        required=True,
        ondelete="cascade",
        index=True,
        tracking=True,
    )
    drawer_partner_id = fields.Many2one(
        "res.partner",
        string="Payer",
        required=True,
        index=True,
        tracking=True,
        help="The third party who will sign the cheques. Must match the drawer on the instrument itself (BR-046).",
    )
    tenant_id = fields.Many2one(related="lease_id.tenant_id", store=True, string="Tenant")
    company_id = fields.Many2one(related="lease_id.company_id", store=True, index=True, readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)

    relationship = fields.Selection(
        RELATIONSHIPS,
        required=True,
        tracking=True,
        help="How the payer stands to the tenant. §4.2.3 wants this recorded, "
        "because it is what makes a third-party payment explicable.",
    )
    relationship_note = fields.Char(help="Required where the relationship is Other.")

    # BR-039 and BR-177 restrict identity and bank data to authorised roles.
    # A `groups=` attribute on the field is the standard mechanism and strips
    # the value from the arch the reader is sent, rather than hiding it in the
    # browser. Masking, retention and export control are BR-039's own scope and
    # are not attempted here.
    identity_reference = fields.Char(
        string="Identity Document Reference",
        groups="c2p_property_lease.group_property_manager",
        help="Reference to the identity document held on file. Not the number itself.",
    )
    drawer_bank = fields.Char(string="Payer's Bank", tracking=True)
    drawer_account_reference = fields.Char(
        string="Account Reference",
        groups="c2p_property_lease.group_property_manager",
    )

    # The swimlane's four for somebody else's cheque: these three and the
    # signed undertaking.
    payer_passport = fields.Binary(string="Payer's Passport", attachment=True, copy=False)
    payer_visa = fields.Binary(string="Payer's UAE Visa", attachment=True, copy=False)
    payer_emirates_id = fields.Binary(string="Payer's Emirates ID", attachment=True, copy=False)
    responsibility_accepted = fields.Boolean(
        string="Responsibility Accepted",
        help="The payer has accepted responsibility for the instruments they sign. "
        "An undertaking cannot be approved without it (§4.2.3).",
    )
    responsibility_note = fields.Text(help="What the payer undertook, as written.")

    undertaking_signed = fields.Boolean(
        string="Signed Undertaking Held",
        tracking=True,
        help="The signed undertaking is on file. §4.2.3 requires it before the cheque is accepted, not afterwards.",
    )
    signed_date = fields.Date()

    state = fields.Selection(UNDERTAKING_STATES, default="draft", required=True, tracking=True)
    submit_date = fields.Date(default=fields.Date.context_today, required=True)
    submitted_by_id = fields.Many2one("res.users", string="Submitted By", readonly=True)
    approved_by_id = fields.Many2one("res.users", string="Decided By", readonly=True, tracking=True)
    decision_date = fields.Datetime(readonly=True)
    decision_note = fields.Text(help="The approver's note, and the reason when one is rejected.")

    # Many2many rather than a computed One2many: a computed one2many with no
    # inverse field is the kind of thing that works until it does not, and
    # there is no Odoo here to find out before CI does.
    cheque_ids = fields.Many2many(
        "account.payment",
        compute="_compute_cheque_ids",
        compute_sudo=True,
        string="Cheques Covered",
    )
    # compute_sudo: the agent who records an undertaking has no accounting
    # group, and in Odoo 20 would be told it covers no cheques.
    cheque_count = fields.Integer(compute="_compute_cheque_ids", compute_sudo=True)

    def _compute_cheque_ids(self):
        """The instruments this undertaking entitles us to hold."""
        for rec in self:
            # Bound as a default argument rather than closed over: a lambda
            # that captures the loop variable reads the last record for every
            # iteration once it is evaluated lazily, which is the class of
            # fault ruff's B023 exists to catch.
            payer = rec.drawer_partner_id
            cheques = rec.lease_id.payment_ids.filtered(lambda p, payer=payer: p.drawer_partner_id == payer)
            rec.cheque_ids = cheques
            rec.cheque_count = len(cheques)

    def _compute_display_name(self):
        for rec in self:
            payer = rec.drawer_partner_id.name or ""
            rec.display_name = f"Undertaking · {payer}" if payer else "Undertaking"

    # ------------------------------------------------------------- integrity
    @api.constrains("relationship", "relationship_note")
    def _check_relationship_is_explained(self):
        for rec in self:
            if rec.relationship == "other" and not (rec.relationship_note or "").strip():
                raise ValidationError(
                    self.env._("Say how the payer stands to the tenant where the relationship is Other.")
                )

    @api.constrains("drawer_partner_id", "lease_id")
    def _check_the_payer_is_not_the_tenant(self):
        """An undertaking from the tenant for their own cheque is not a
        third-party arrangement, and recording one would make the activation
        gate pass on an instrument it was never meant to cover."""
        for rec in self:
            if rec.drawer_partner_id and rec.drawer_partner_id == rec.lease_id.tenant_id:
                raise ValidationError(
                    self.env._(
                        "%(payer)s is the tenant on this tenancy. An undertaking records a "
                        "third party paying on the tenant's behalf (§4.2.3).",
                        payer=rec.drawer_partner_id.name,
                    )
                )

    @api.constrains("lease_id", "drawer_partner_id", "state")
    def _check_one_live_undertaking_per_payer(self):
        for rec in self:
            if rec.state not in PENDING_STATES + COVERING_STATES:
                continue
            clash = self.sudo().search(
                [
                    ("id", "!=", rec.id),
                    ("lease_id", "=", rec.lease_id.id),
                    ("drawer_partner_id", "=", rec.drawer_partner_id.id),
                    ("state", "in", list(PENDING_STATES + COVERING_STATES)),
                ],
                limit=1,
            )
            if clash:
                raise ValidationError(
                    self.env._(
                        "%(payer)s already has a live undertaking on this tenancy. Withdraw it before raising another.",
                        payer=rec.drawer_partner_id.name,
                    )
                )

    # ------------------------------------------------------- create and write
    @api.model_create_multi
    def create(self, vals_list):
        """An undertaking starts in Draft and records who raised it.

        Both are forced rather than defaulted. The cheque-exception model
        allowed `create` to set an approved state directly, which walked round
        the decision that `write` guarded; the same fault was found again in
        the hold-request model before it shipped.
        """
        for vals in vals_list:
            vals["state"] = "draft"
            vals["submitted_by_id"] = self.env.uid
            vals.pop("approved_by_id", None)
            vals.pop("decision_date", None)
        return super().create(vals_list)

    def write(self, vals):
        """Who may decide is checked on the write, whatever the context says.

        Until NS-025 `_check_approver` ran only in Approve and Reject, so the
        context key those actions set was the whole of the control: a user
        with write access who set it could approve an undertaking they had
        raised themselves by writing `state`. The same fault was in the hold
        request and is closed the same way there.
        """
        target = vals.get("state")
        deciding = self.filtered(lambda rec: rec.state != target) if target in DECISION_STATES else self.browse()
        if deciding:
            deciding._check_approver()
            if any(rec.state not in PENDING_STATES for rec in deciding):
                raise UserError(self.env._("Only a submitted undertaking can be decided."))
        self._check_write_is_allowed(vals)
        if not deciding:
            return super().write(vals)
        # Whoever passed the check above is who decided, whatever the caller
        # wrote, and only on the undertakings being decided now.
        decided = {**vals, "approved_by_id": self.env.uid, "decision_date": fields.Datetime.now()}
        super(C2pChequeUndertaking, deciding).write(decided)
        settled = self - deciding
        return super(C2pChequeUndertaking, settled).write(vals) if settled else True

    def _check_write_is_allowed(self, vals):
        if "state" in vals and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            raise UserError(
                self.env._(
                    "An undertaking's status follows its buttons - Submit, Approve, "
                    "Reject or Withdraw. Each one checks the move is allowed and records "
                    "who made it."
                )
            )
        frozen = [f for f in FROZEN_FIELDS if f in vals]
        if frozen and any(rec.state in COVERING_STATES for rec in self):
            raise UserError(
                self.env._(
                    "%(fields)s cannot change on an approved undertaking: it is what the "
                    "approval was given against. Withdraw it and raise another.",
                    fields=", ".join(frozen),
                )
            )
        if any(f in vals for f in DECISION_FIELDS) and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            raise UserError(self.env._("The decision fields are written by the decision, not by hand."))

    def _set_state(self, target, **extra):
        self.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write({"state": target, **extra})

    # ------------------------------------------------------------ the decision
    def _check_approver(self):
        """Deliberately ignores STATE_MOVE_CONTEXT_KEY.

        Approving an undertaking is a privileged act. If the context key
        excused it, the bypass would simply move one layer down - the mistake
        the cheque-exception approver check was written to avoid.

        `has_group` is a real membership check even for the superuser, so
        neither OdooBot nor admin passes here. Fixtures have to grant the group
        rather than assume root.
        """
        if not self.env.user.has_group("c2p_property_lease.group_property_manager"):
            raise UserError(
                self.env._(
                    "Only a property manager may decide a third-party undertaking. "
                    "§4.2.3 reserves accepting somebody else's cheque to management."
                )
            )
        for rec in self:
            if rec.submitted_by_id == self.env.user:
                raise UserError(
                    self.env._(
                        "%(user)s raised this undertaking and cannot approve it. "
                        "Accepting a third party's cheque is a credit decision (§8.4).",
                        user=self.env.user.display_name,
                    )
                )

    def action_submit(self):
        for rec in self:
            if rec.state != "draft":
                raise UserError(self.env._("Only a draft undertaking can be submitted."))
        self._set_state("submitted")

    def action_approve(self):
        """§4.2.3: the signature and the approval, both, before acceptance."""
        self._check_approver()
        for rec in self:
            if rec.state not in PENDING_STATES:
                raise UserError(self.env._("Only a submitted undertaking can be approved."))
            missing = []
            if not rec.undertaking_signed:
                missing.append(self.env._("the signed undertaking"))
            if not rec.responsibility_accepted:
                missing.append(self.env._("the payer's acceptance of responsibility"))
            # A company has no passport; its papers are not listed by the client.
            # Odoo 20 counts a contact as a company when it carries a TRN.
            identity = []
            if not rec.drawer_partner_id.is_company:
                identity = [
                    rec._fields[name]._description_string(self.env)
                    for name in PAYER_ID_FIELDS
                    if not rec.sudo().with_context(bin_size=True)[name]
                ]
                missing += identity
            if missing:
                message = self.env._(
                    "%(payer)s's undertaking is missing %(missing)s. §4.2.3 wants them "
                    "before the cheque is accepted, not afterwards.",
                    payer=rec.drawer_partner_id.name,
                    missing=self.env._(" and ").join(missing),
                )
                if identity:
                    message += " " + self.env._("If the payer is a company, record its TRN on the contact.")
                raise UserError(message)
        self._set_state("approved", approved_by_id=self.env.uid, decision_date=fields.Datetime.now())
        for rec in self:
            rec.lease_id.message_post(
                body=self.env._(
                    "Third-party undertaking approved by %(user)s: %(payer)s (%(rel)s) may "
                    "sign cheques for this tenancy.",
                    user=self.env.user.display_name,
                    payer=rec.drawer_partner_id.name,
                    rel=dict(RELATIONSHIPS)[rec.relationship],
                )
            )

    def action_reject(self):
        self._check_approver()
        for rec in self:
            if rec.state not in PENDING_STATES:
                raise UserError(self.env._("Only a submitted undertaking can be rejected."))
        self._set_state("rejected", approved_by_id=self.env.uid, decision_date=fields.Datetime.now())

    def action_withdraw(self):
        for rec in self:
            if rec.state in ("rejected", "withdrawn"):
                raise UserError(self.env._("This undertaking is already closed."))
        self._set_state("withdrawn")
