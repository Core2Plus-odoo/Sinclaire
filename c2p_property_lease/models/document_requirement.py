"""BR-038: the owner's document checklist, and the three gates it feeds.

The client sent the list on 15 December 2026: *Document Checklist From Owner
After The Finalization Of The Building*, seventeen numbered items. Until then
it was OD-13 and the only record of the owner's pack was a boolean somebody
ticked. The seventeen are seeded in `data/document_requirement_data.xml` in
the client's order and wording; they are data the client maintains, not code.

**Two lanes, two meanings of "done".** The client's flow chart has Business
Development *collect* the documents and Admin / Property Management *verify*
them, as a second check by the department that will own the building. So a
document has three levels rather than two - missing, collected, satisfied -
and each hand-off asks for the level its lane provides:

    Send to Finance       sourcing documents collected     (BD's lane)
    Hand to Admin         every mandatory document collected
    Verify & Create       every mandatory document verified (Admin's lane)

A single "complete" flag would either make Business Development verify its
own collection, which removes the second pair of eyes the chart is drawn
around, or let a building convert on paper nobody checked.

**The rule is on the transition.** `c2p.document.check.write` enforces who may
move a document to which state and stamps who did it, so the status bar, an
import and an RPC call all meet the same check. A button that guards is a
button somebody can walk round (CLAUDE.md).
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

MODULE = "c2p_property_lease"

# How far a document has got. The gates compare against these, never against
# a hand-written list of state keys.
MISSING = 0
COLLECTED = 1
SATISFIED = 2

# BR-038 / BRD §4.2.1, the seven states verbatim, each with its level. ONE
# table: the selection and every subset below are derived from it, because a
# satisfied-states tuple typed separately from the selection is the shape
# behind ten defects in this repository. A state added here cannot avoid
# being classified.
#
# Received is COLLECTED, not SATISFIED. A copy in the drawer that nobody has
# checked is the difference between collecting paper and verifying ownership.
DOCUMENT_STATE_TABLE = [
    ("required", "Required", MISSING),
    ("received", "Received", COLLECTED),
    ("verified", "Verified", SATISFIED),
    ("expired", "Expired", MISSING),
    ("rejected", "Rejected", MISSING),
    ("waived", "Waived with Approval", SATISFIED),
    ("not_applicable", "Not Applicable", SATISFIED),
]
DOCUMENT_STATES = [(key, label) for key, label, _level in DOCUMENT_STATE_TABLE]
STATE_LEVEL = {key: level for key, _label, level in DOCUMENT_STATE_TABLE}


def states_at_least(level):
    """The states that have reached `level`, in table order."""
    return tuple(key for key, _label, lvl in DOCUMENT_STATE_TABLE if lvl >= level)


# Moves that are a judgement about the document rather than a record of
# having it. Admin's lane, checked against the group whatever the context.
ADMIN_STATES = ("verified", "rejected", "expired", "not_applicable")

# Clearing a mandatory owner's document without the document. Senior
# Management, the lane that approves acquisition terms. Who may approve *how
# much* is OD-06's approval matrix and is not decided here.
WAIVER_STATES = ("waived",)

# Who receives the copy, who judges it. The stamps are written by `write`
# and by nothing else.
STAMP_FIELDS = ("received_by_id", "received_on", "verified_by_id", "verified_on", "waiver_approved_by_id")

# When a document is due, which is the step it holds up. The label is what the
# checklist shows under "Needed By", so it names that step.
#
# Owner documents (OD-22): three are needed before the BDM workflow's Building
# Calculation; the rest are collected and verified during Documentation, the
# stage the client's workflow puts them in, and hold up the Handover.
#
# BR-077 adds the tenant's file, in the swimlane's stages, on the same
# checklist: the seven states, the copy-before-receipt rule and the
# collector-is-not-verifier rule are the same controls whoever the document is
# from. Whose document it is follows from the stage, so it is one column of
# this table and not a second field that could disagree with the first.
OWNER = "owner"
TENANT = "tenant"
SUBJECTS = [(OWNER, "Building owner"), (TENANT, "Tenant")]
STAGE_TABLE = [
    ("sourcing", "Before Building Calculation", OWNER),
    ("takeover", "Documentation: verified before Handover", OWNER),
    ("tenant_application", "Application: before signing", TENANT),
    ("tenant_accounts", "Accounts and payments (not enforced)", TENANT),
    ("tenant_contract", "Contract: before activation", TENANT),
    ("tenant_move_in", "Move-in: before keys", TENANT),
    ("tenant_review", "Review and approval (not enforced)", TENANT),
    ("tenant_move_out", "Move-out: before closing", TENANT),
]
STAGES = [(key, label) for key, label, _subject in STAGE_TABLE]
STAGE_SUBJECT = {key: subject for key, _label, subject in STAGE_TABLE}

# BR-077: "applicability by tenant type". The swimlane gives an individual
# passport, visa and Emirates ID, and a company its trade licence and its
# owner's documents; both give the financials, the form and the quotation.
# Use, building, furnishing, payment method and third-party payer are the
# BRD's other axes and are not modelled yet.
APPLIES_TO = [
    ("all", "Every tenant"),
    ("individual", "Individual tenants"),
    ("company", "Company tenants"),
]


class DocumentRequirement(models.Model):
    """One document the client requires from a building's owner."""

    _name = "c2p.document.requirement"
    _description = "Required Owner Document"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(
        required=True,
        help="Stable handle. Survives the name being reworded, so imports and reports keep working.",
    )
    sequence = fields.Integer(default=10, help="The client's numbering on the owner's checklist.")
    active = fields.Boolean(default=True)
    stage = fields.Selection(STAGES, string="Needed By", required=True, default="takeover")
    subject = fields.Selection(
        SUBJECTS,
        compute="_compute_subject",
        store=True,
        help="Whose document this is. Follows from the stage.",
    )
    applies_to = fields.Selection(
        APPLIES_TO,
        required=True,
        default="all",
        help="For a tenant's document: which tenants are asked for it. Ignored for an owner's document.",
    )
    category = fields.Char(help="Ownership, identification, approvals, drawings, agreement, payment, NOC.")
    mandatory = fields.Boolean(
        default=True,
        help="A mandatory document holds up its hand-off. The client marks some "
        "items '(if any)'; those are optional and never block.",
    )
    note = fields.Text(string="What Is Needed")
    company_id = fields.Many2one("res.company", help="Leave empty for a requirement every company shares.")

    @api.depends("stage")
    def _compute_subject(self):
        for rec in self:
            rec.subject = STAGE_SUBJECT.get(rec.stage)

    @api.constrains("code", "company_id")
    def _check_code_unique(self):
        """A Python check, not `UNIQUE (code, company_id)`: the shared seed has
        no company, Postgres treats NULLs as distinct, and that index would
        accept a second shared LOI and stop nothing - the defect 19.0.1.30.0's
        operating-cost constraints were rewritten to fix."""
        for rec in self:
            clash = self.with_context(active_test=False).search_count(
                [("id", "!=", rec.id), ("code", "=", rec.code), ("company_id", "=", rec.company_id.id)]
            )
            if clash:
                raise ValidationError(self.env._("Another requirement already uses the code %s.", rec.code))


class DocumentCheck(models.Model):
    """One required document, against one property under consideration or one
    tenancy. Exactly one of the two."""

    _name = "c2p.document.check"
    _description = "Document Checklist Line"
    _inherit = ["mail.thread"]
    _order = "sequence, id"
    _rec_name = "requirement_id"

    requirement_id = fields.Many2one("c2p.document.requirement", required=True, ondelete="restrict")
    opportunity_id = fields.Many2one("c2p.property.opportunity", ondelete="cascade", index=True)
    lease_id = fields.Many2one("c2p.lease", ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", compute="_compute_company_id", store=True)
    subject = fields.Selection(related="requirement_id.subject", store=True)
    sequence = fields.Integer(related="requirement_id.sequence", store=True)
    stage = fields.Selection(related="requirement_id.stage", store=True)
    category = fields.Char(related="requirement_id.category")
    mandatory = fields.Boolean(related="requirement_id.mandatory", store=True)

    state = fields.Selection(DOCUMENT_STATES, default="required", required=True, tracking=True)
    level = fields.Integer(
        compute="_compute_level",
        store=True,
        help="0 missing, 1 collected, 2 satisfied. Derived from the state; nothing writes it.",
    )

    attachment_ids = fields.Many2many("ir.attachment", string="Copies")
    expires_on = fields.Date(help="Where the document carries its own expiry — an ID, a certificate, a policy.")
    note = fields.Text()

    received_by_id = fields.Many2one("res.users", string="Received By", readonly=True, copy=False)
    received_on = fields.Datetime(readonly=True, copy=False)
    verified_by_id = fields.Many2one("res.users", string="Verified By", readonly=True, copy=False)
    verified_on = fields.Datetime(readonly=True, copy=False)
    waiver_reason = fields.Text()
    waiver_approved_by_id = fields.Many2one("res.users", string="Waiver Approved By", readonly=True, copy=False)

    _one_line_per_requirement = models.Constraint(
        "UNIQUE (requirement_id, opportunity_id)",
        "A document appears once on a property's checklist.",
    )
    _one_line_per_tenancy_requirement = models.Constraint(
        "UNIQUE (requirement_id, lease_id)",
        "A document appears once on a tenant's file.",
    )

    @api.depends("opportunity_id.company_id", "lease_id.company_id")
    def _compute_company_id(self):
        for rec in self:
            rec.company_id = rec.opportunity_id.company_id or rec.lease_id.company_id

    @api.constrains("opportunity_id", "lease_id", "requirement_id")
    def _check_one_parent_of_the_right_kind(self):
        """An owner's document on a property, a tenant's on a tenancy, and a
        line on exactly one of them. Without this the opportunity's gates and
        the lease's would each count the other's documents."""
        for rec in self:
            if bool(rec.opportunity_id) == bool(rec.lease_id):
                raise ValidationError(self.env._("A checklist line belongs to one property or one tenancy."))
            wanted = OWNER if rec.opportunity_id else TENANT
            if rec.requirement_id.subject != wanted:
                raise ValidationError(
                    self.env._(
                        "%s is not that kind of document for this record.",
                        rec.requirement_id.display_name,
                    )
                )

    def _parent(self):
        self.ensure_one()
        return self.opportunity_id or self.lease_id

    @api.depends("state")
    def _compute_level(self):
        for rec in self:
            rec.level = STATE_LEVEL.get(rec.state, MISSING)

    # ------------------------------------------------------- the transition
    @api.model_create_multi
    def create(self, vals_list):
        """A line is born Required. Anything else would be a verification
        nobody performed, entered through the back door of create."""
        if not self.env.su:
            for vals in vals_list:
                vals["state"] = "required"
                for stamp in STAMP_FIELDS:
                    vals.pop(stamp, None)
        return super().create(vals_list)

    def write(self, vals):
        """Every state move passes through here, so here is where it is judged.

        The stamps are taken out of whatever the caller sent and written from
        the act itself: a "verified by" a user can type is a signature anyone
        can forge.
        """
        if self.env.su:
            return super().write(vals)
        if "attachment_ids" in vals and "state" not in vals:
            # Uploading the copy is receiving it: one step, not two. The move
            # below is judged and stamped exactly as the button's is.
            before = {rec.id: rec.sudo().attachment_ids.ids for rec in self}
            result = super().write(vals)
            # Only a copy that was added: removing one must not receive anything.
            self.filtered(
                lambda c: (
                    c.state in ("required", "rejected", "expired")
                    and set(c.sudo().attachment_ids.ids) - set(before[c.id])
                )
            ).write({"state": "received"})
            return result
        vals = dict(vals)
        for stamp in STAMP_FIELDS:
            vals.pop(stamp, None)
        target = vals.get("state")
        if target:
            self._check_who_may_move_to(target)
            now = fields.Datetime.now()
            if target == "received":
                vals.update(received_by_id=self.env.uid, received_on=now)
            elif target in ADMIN_STATES:
                vals.update(verified_by_id=self.env.uid, verified_on=now)
            elif target in WAIVER_STATES:
                vals["waiver_approved_by_id"] = self.env.uid
        result = super().write(vals)
        if target:
            self._check_the_move_is_evidenced(target)
        return result

    def _check_who_may_move_to(self, target):
        user = self.env.user
        if target in ADMIN_STATES and not user.has_group(f"{MODULE}.group_property_administrator"):
            raise UserError(
                self.env._(
                    "Verifying, rejecting or setting aside a document is Admin / Property "
                    "Management's check. Record it as Received and Admin will verify it."
                )
            )
        if target in WAIVER_STATES and not user.has_group(f"{MODULE}.group_ceo"):
            raise UserError(self.env._("Waiving a required document is a Senior Management decision."))
        if target == "verified":
            for rec in self:
                if rec.state != "received":
                    raise UserError(
                        self.env._(
                            "%s is not on file yet. It is received, with its copy, before it is verified.",
                            rec.requirement_id.display_name,
                        )
                    )
        if target in ADMIN_STATES + WAIVER_STATES:
            # The second pair of eyes. The flow chart puts collection and
            # verification in different departments; one person doing both is
            # the check the chart exists to make, not made.
            #
            # A company can switch this off (NS-021): before the client's own
            # people are in the system there is one login, and it cannot judge
            # what it received. The group checks above are not switched with
            # it, and the stamps still say who did each half - so a document
            # one person received and verified reads as exactly that.
            for rec in self:
                if not rec.company_id.c2p_documents_second_person:
                    continue
                if rec.received_by_id == user:
                    raise UserError(
                        self.env._(
                            "You received %(doc)s for %(opp)s, so someone else must judge it.",
                            doc=rec.requirement_id.display_name,
                            opp=rec._parent().display_name,
                        )
                    )

    def _check_the_move_is_evidenced(self, target):
        for rec in self:
            # sudo: whether a copy exists, not whether this user may open it.
            if target in ("received", "verified") and not rec.sudo().attachment_ids:
                # A company can switch the copy off (NS-027), for a review of
                # the process before the paper is to hand. The move then goes
                # through and the document's own history says it has no copy:
                # Received with nothing attached must not read the same as
                # Received. A line with no company keeps the rule.
                if rec.company_id.c2p_documents_need_copy or not rec.company_id:
                    raise UserError(
                        self.env._(
                            "Attach the copy of %s first. The checklist is where the document is "
                            "kept, not only where it is ticked.",
                            rec.requirement_id.display_name,
                        )
                    )
                rec.message_post(
                    body=self.env._(
                        "Marked %(state)s with no copy attached. Asking for the copy is switched off in Settings.",
                        state=dict(rec._fields["state"]._description_selection(self.env))[target],
                    )
                )
            if target in WAIVER_STATES and not (rec.waiver_reason or "").strip():
                raise UserError(
                    self.env._(
                        "Record why %s is being waived. The reason is what an auditor reads instead of the document.",
                        rec.requirement_id.display_name,
                    )
                )

    # ---------------------------------------------------------- the buttons
    def action_receive(self):
        self.write({"state": "received"})

    def action_verify(self):
        self.write({"state": "verified"})

    def action_reject(self):
        self.write({"state": "rejected"})

    def action_expire(self):
        self.write({"state": "expired"})

    def action_not_applicable(self):
        self.write({"state": "not_applicable"})

    def action_waive(self):
        self.write({"state": "waived"})

    def action_reset(self):
        """Back to Required - a replacement copy is coming."""
        self.write({"state": "required"})


def _assert_the_table_is_coherent():
    """Import-time, so a malformed table fails the module load, not a gate."""
    keys = [key for key, _label, _level in DOCUMENT_STATE_TABLE]
    if len(keys) != len(set(keys)):
        raise ValidationError("DOCUMENT_STATE_TABLE repeats a state.")
    unknown = set(ADMIN_STATES + WAIVER_STATES + ("received", "required")) - set(keys)
    if unknown:
        raise ValidationError(f"Document states used but not declared: {sorted(unknown)}")


_assert_the_table_is_coherent()
