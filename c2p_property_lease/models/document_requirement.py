"""BR-038: the configurable document checklist, and the gate it feeds.

BRD §4.2.1 names seven states and says contracting is blocked where mandatory
items are incomplete. Two consequences shape this file.

**The list is data, not code.** Which documents a landlord or a tenant must
produce is the client's policy and it changes — a new free zone, a new insurer,
a municipality that starts asking for something. So `c2p.document.requirement`
is a record the client maintains, and the module ships only the *categories*
BR-027 names. The itemised list is OD-13 and is deliberately not guessed here.

**The gate is on the transition, not the button.** `documents_complete` on the
opportunity was a boolean somebody ticked. It is now derived from the checklist
and cannot be ticked at all, because a gate whose input is a free boolean is a
gate with a bypass written next to it. CLAUDE.md has the longer version of this
lesson and the merge that proved it.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

# BR-038 / BRD §4.2.1, verbatim. The order is the order a document travels in,
# so a status bar reads left to right.
DOCUMENT_STATES = [
    ("required", "Required"),
    ("received", "Received"),
    ("verified", "Verified"),
    ("expired", "Expired"),
    ("rejected", "Rejected"),
    ("waived", "Waived with Approval"),
    ("not_applicable", "Not Applicable"),
]

# The states in which a requirement no longer holds anything up. A judgement
# about each state rather than something derivable from the list, so it is a
# subset written by hand - the shape that has caused ten defects in this
# repository. `tests/test_document_checklist.py` walks every member of
# DOCUMENT_STATES and fails on any state this tuple has not classified, so
# adding a state forces a decision about it instead of silently letting those
# documents through the gate or silently blocking them forever.
#
# Received is deliberately NOT here. A document in the drawer that nobody has
# checked is the difference between collecting paper and verifying ownership,
# and BR-038 asks for a verifier and a date precisely because the client has
# been burnt by the first standing in for the second.
SATISFIED_STATES = ("verified", "waived", "not_applicable")

# States a verifier's name and date belong to.
VERIFIED_STATES = ("verified", "rejected", "expired")

# What the checklist can hang off. One selection rather than a model/res_id
# pair, because every consumer here is one of ours and a generic reference
# would lose the foreign keys that make the gate a single query.
APPLIES_TO = [
    ("opportunity", "Property Acquisition"),
    ("lease", "Tenancy"),
]

# When a document is due, and therefore which hand-off it holds up.
#
# The client's building finalization flow chart puts collection and
# verification in *different lanes*: Business Development collects the
# ownership pack at sourcing, and Admin / Property Management verifies it
# again after Senior Management has approved the offer. A checklist with one
# stage and one verifier would have collapsed those into each other and lost
# the second pair of eyes, which is the point of the second lane.
STAGES = [
    # Building acquisition - BUILDING FINALIZATION FLOW CHART, lanes 1 and 5
    ("sourcing", "Sourcing — collected by Business Development"),
    ("takeover", "Takeover — verified by Admin / Property Management"),
    # Tenancy - BR-077's five stages, BRD §5.1.1
    ("application", "Sales and Application"),
    ("accounts", "Accounts and Payments"),
    ("contract", "Contract and Registration"),
    ("movein", "Move-In"),
    ("review", "Review and Approval"),
]

# Which stages belong to which kind of record. Derived from here by both the
# constraint and the gate, so a stage added to one and not the other is not
# possible - the shape behind ten defects in this repository.
STAGES_FOR = {
    "opportunity": ("sourcing", "takeover"),
    "lease": ("application", "accounts", "contract", "movein", "review"),
}


class DocumentRequirement(models.Model):
    """One document the client requires, and when."""

    _name = "c2p.document.requirement"
    _description = "Required Document"
    _order = "applies_to, sequence, name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(
        required=True,
        help="Stable handle for this requirement. Referred to by imports and "
        "reports, so it survives the name being reworded.",
    )
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    applies_to = fields.Selection(APPLIES_TO, required=True, default="opportunity")
    stage = fields.Selection(
        STAGES,
        required=True,
        default="sourcing",
        help="The hand-off this document holds up when it is mandatory and not satisfied.",
    )
    category = fields.Char(
        help="BR-027's grouping — ownership, authority, insurance, readiness, meter, certification, signed contract.",
    )
    mandatory = fields.Boolean(
        default=True,
        help="A mandatory requirement blocks the hand-off until it is verified, "
        "waived with approval, or marked not applicable.",
    )
    note = fields.Text(string="What Is Needed")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)

    _code_uniq = models.Constraint(
        "UNIQUE (code, company_id)",
        "Two requirements cannot share a code within one company.",
    )

    @api.constrains("applies_to", "stage")
    def _check_the_stage_belongs_to_the_record_type(self):
        """A tenancy stage on an acquisition requirement would never be
        reached, so the document would sit Required for ever and the gate it
        was meant to guard would never fire."""
        for rec in self:
            allowed = STAGES_FOR.get(rec.applies_to, ())
            if rec.stage not in allowed:
                labels = dict(STAGES)
                raise ValidationError(
                    self.env._(
                        "%(stage)s is not a stage of %(kind)s. Choose one of: %(allowed)s.",
                        stage=labels.get(rec.stage, rec.stage),
                        kind=dict(APPLIES_TO).get(rec.applies_to, rec.applies_to),
                        allowed=", ".join(labels[s] for s in allowed),
                    )
                )


class DocumentCheck(models.Model):
    """One requirement, against one record."""

    _name = "c2p.document.check"
    _description = "Document Checklist Line"
    _order = "sequence, id"
    _rec_name = "requirement_id"

    requirement_id = fields.Many2one("c2p.document.requirement", required=True, ondelete="restrict")
    sequence = fields.Integer(related="requirement_id.sequence", store=True)
    category = fields.Char(related="requirement_id.category", store=True)
    mandatory = fields.Boolean(related="requirement_id.mandatory", store=True)

    opportunity_id = fields.Many2one("c2p.property.opportunity", ondelete="cascade", index="btree_not_null")
    lease_id = fields.Many2one("c2p.lease", ondelete="cascade", index="btree_not_null")

    state = fields.Selection(DOCUMENT_STATES, default="required", required=True, tracking=True)
    is_satisfied = fields.Boolean(
        compute="_compute_is_satisfied",
        store=True,
        help="Derived from the state. Nothing writes this.",
    )

    verified_by_id = fields.Many2one("res.users", string="Verified By", readonly=True, copy=False)
    verified_on = fields.Datetime(readonly=True, copy=False)
    expires_on = fields.Date(help="Where the document itself carries an expiry.")

    waiver_reason = fields.Text()
    waiver_approved_by_id = fields.Many2one("res.users", string="Waiver Approved By", readonly=True, copy=False)

    attachment_ids = fields.Many2many("ir.attachment", string="Copies")
    note = fields.Text()

    _one_line_per_requirement = models.Constraint(
        "UNIQUE (requirement_id, opportunity_id, lease_id)",
        "A requirement appears once on a record's checklist.",
    )

    @api.depends("state")
    def _compute_is_satisfied(self):
        for rec in self:
            rec.is_satisfied = rec.state in SATISFIED_STATES

    @api.constrains("opportunity_id", "lease_id")
    def _check_it_hangs_off_exactly_one_record(self):
        for rec in self:
            if bool(rec.opportunity_id) == bool(rec.lease_id):
                raise ValidationError(
                    self.env._("A checklist line belongs to one acquisition or one tenancy, not both and not neither.")
                )

    @api.constrains("state", "waiver_reason")
    def _check_a_waiver_is_reasoned(self):
        """BR-038 says *Waived with Approval*, and the approval is the point.

        Without this a waiver is a dropdown anyone can pick to clear the gate,
        which is the same hole the lease activation gate had before BR-027.
        """
        for rec in self:
            if rec.state == "waived" and not (rec.waiver_reason or "").strip():
                raise ValidationError(self.env._("A waived document needs the reason it was waived."))

    # ------------------------------------------------------------- the buttons
    def action_receive(self):
        self._advance("received")

    def action_reject(self):
        self._advance("rejected")

    def action_expire(self):
        self._advance("expired")

    def action_not_applicable(self):
        self._advance("not_applicable")

    def action_verify(self):
        """Verification is an act, so it records who performed it.

        `has_group()` is a real membership check even for the superuser
        (CLAUDE.md), so `env.su` is excepted explicitly for the loader and
        migrations rather than being assumed to pass.
        """
        self._require_verifier()
        self._advance("verified")

    def action_waive(self):
        """A waiver clears a mandatory requirement, so it is a privileged act.

        Deliberately checked against the group and not against a context key:
        a context key is a convention, not a boundary, and for a privileged
        act the bypass would just move one layer down.
        """
        self._require_verifier()
        for rec in self:
            if not (rec.waiver_reason or "").strip():
                raise UserError(
                    self.env._(
                        "Record why %s is being waived before approving it — the waiver is "
                        "what an auditor reads instead of the document.",
                        rec.requirement_id.display_name,
                    )
                )
        self._advance("waived")
        for rec in self:
            rec.waiver_approved_by_id = self.env.user

    def _require_verifier(self):
        if self.env.su:
            return
        if not self.env.user.has_group("c2p_property_lease.group_property_manager"):
            raise UserError(
                self.env._(
                    "Verifying or waiving a required document is a manager's act. "
                    "Record the document as Received and ask a manager to verify it."
                )
            )

    def _advance(self, target):
        self.write({"state": target})
        stamped = self.filtered(lambda c: target in VERIFIED_STATES)
        if stamped:
            stamped.write({"verified_by_id": self.env.user.id, "verified_on": fields.Datetime.now()})


class DocumentChecklistMixin(models.AbstractModel):
    """Shared by anything BR-038's checklist hangs off.

    An abstract model rather than the same six fields pasted onto the
    opportunity and the lease: two copies of a completeness rule is the
    recurring defect, and the gate is the one thing here that must not drift.
    """

    _name = "c2p.document.checklist.mixin"
    _description = "Document Checklist"

    # Set by each concrete model: which requirements apply to it.
    CHECKLIST_APPLIES_TO = None

    document_check_ids = fields.One2many(
        "c2p.document.check",
        compute="_compute_document_check_ids",
        inverse="_inverse_document_check_ids",
        string="Documents",
    )
    documents_complete = fields.Boolean(
        compute="_compute_documents_complete",
        store=True,
        string="Documents Complete",
        help="Every mandatory requirement is verified, waived with approval, or "
        "not applicable. Derived from the checklist — nothing writes it.",
    )
    documents_outstanding = fields.Char(
        compute="_compute_documents_complete",
        store=True,
        help="What is still missing, so the refusal can name it.",
    )

    def _checklist_field(self):
        """The column on c2p.document.check that points back at this model."""
        return "opportunity_id" if self.CHECKLIST_APPLIES_TO == "opportunity" else "lease_id"

    def _compute_document_check_ids(self):
        Check = self.env["c2p.document.check"]
        field = self._checklist_field()
        for rec in self:
            rec.document_check_ids = Check.search([(field, "=", rec.id)]) if rec.id else Check

    def _inverse_document_check_ids(self):
        field = self._checklist_field()
        for rec in self:
            rec.document_check_ids.write({field: rec.id})

    @api.depends("document_check_ids.is_satisfied", "document_check_ids.mandatory")
    def _compute_documents_complete(self):
        """Complete means every mandatory line, at every stage.

        The per-stage question is `_outstanding_at`, which is what the gates
        use. This field is the whole-record view for a list column, and it is
        deliberately the stricter of the two.
        """
        for rec in self:
            outstanding = rec.document_check_ids.filtered(lambda c: c.mandatory and not c.is_satisfied)
            rec.documents_complete = bool(rec.document_check_ids) and not outstanding
            rec.documents_outstanding = ", ".join(outstanding.mapped("requirement_id.name"))

    def _outstanding_at(self, stage):
        """Mandatory lines for one stage that nobody has satisfied."""
        self.ensure_one()
        return self.document_check_ids.filtered(
            lambda c: c.mandatory and not c.is_satisfied and c.requirement_id.stage == stage
        )

    def action_build_checklist(self):
        """Create the lines the active requirements imply, adding only what is
        missing so an existing checklist keeps its verifications."""
        Requirement = self.env["c2p.document.requirement"]
        Check = self.env["c2p.document.check"]
        field = self._checklist_field()
        for rec in self:
            wanted = Requirement.search(
                [("applies_to", "=", rec.CHECKLIST_APPLIES_TO), ("company_id", "in", [False, rec.company_id.id])]
            )
            have = rec.document_check_ids.mapped("requirement_id")
            for requirement in wanted - have:
                Check.create({"requirement_id": requirement.id, field: rec.id})
        return True

    def _refuse_if_documents_incomplete(self, stage, what):
        """The gate. Called from the transition, never from a button alone.

        Per stage, because the flow chart gates twice on different documents:
        Business Development cannot send a building to Finance without the
        ownership pack, and Admin cannot complete takeover without the
        verification set. One all-or-nothing gate would have blocked the first
        hand-off on documents that only exist after the last one.
        """
        for rec in self:
            if not rec.document_check_ids:
                raise UserError(
                    self.env._(
                        "%(name)s has no document checklist yet. Build it before %(what)s.",
                        name=rec.display_name,
                        what=what,
                    )
                )
            outstanding = rec._outstanding_at(stage)
            if outstanding:
                raise UserError(
                    self.env._(
                        "%(name)s cannot go forward for %(what)s: %(missing)s still "
                        "outstanding. Verify each one, or have a manager waive it with a reason.",
                        name=rec.display_name,
                        what=what,
                        missing=", ".join(outstanding.mapped("requirement_id.name")),
                    )
                )
