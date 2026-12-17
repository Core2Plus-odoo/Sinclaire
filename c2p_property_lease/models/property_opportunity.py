"""Workstream 02: a building being considered, before it is a building we hold.

Until now the system began at the head lease — the point where the deal is
already agreed. There was no record for a property under consideration, so
there was nothing for Business Development to route to Finance, nothing for
Finance to cost, and nothing for management to approve. The whole front half
of the client's own Building Finalization flow lived in email.

This is that record. It follows the lanes the client's flow chart draws:

    Business Development  sources it, collects the owner's documents
            ↓ send to Finance
    Finance               costs it unit by unit and returns a recommendation
            ↓ send to Management
    Senior Management     approves the commercial terms, or sends it back
            ↓ approved
    Business Development  puts the offer to the owner and records the answer
            ↓ accepted
    → converts into the `c2p.building` and draft `c2p.head.lease`
      that the rest of the module already understands

Two things it deliberately does not do. It does not decide the commercial
terms — Finance enters what it costs, management approves a figure, and
neither number is invented here. And it does not create anything on
conversion that the existing models would not accept: the head lease it
produces is a **draft**, so BR-027's nine activation requirements still have
to be satisfied before the company is committed to anything.

The handoffs are real. Each transition schedules an Odoo activity for the
named person in the receiving role, so work arrives in somebody's list rather
than in a conversation they have to remember to have.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .document_requirement import COLLECTED
from .document_requirement import SATISFIED
from .operating_cost import breakeven_occupancy
from .operating_cost import suggested_annual_rent

OPPORTUNITY_STATES = [
    ("sourced", "Sourced"),
    ("with_finance", "With Finance"),
    ("costed", "Costed"),
    ("with_management", "With Management"),
    ("approved", "Approved"),
    ("offered", "Offer With Owner"),
    # The flow chart's "Owner accepts offer? -> No -> Negotiate revised terms
    # and resubmit", which loops back into the offer rather than ending. A
    # refused offer was terminal here, which made every owner who wanted a
    # better number look like a lost building.
    ("negotiating", "Negotiating Revised Terms"),
    ("accepted", "Accepted"),
    # Admin / Property Management, the fifth lane. The approved offer and the
    # documentation arrive here and are verified a second time - by a
    # different department from the one that collected them - before any
    # record is created. Converting straight from Accepted skipped that.
    ("with_admin", "With Admin — Verification"),
    ("converted", "Converted"),
    ("declined", "Declined"),
    ("withdrawn", "Withdrawn"),
]

# Nothing moves on from here; the opportunity is finished either way.
CLOSED_STATES = ("converted", "declined", "withdrawn")

# Set by the transition methods. A convention for the audit trail and not a
# boundary: every role check below ignores it, because a privileged act whose
# bypass is a context key is not guarded (CLAUDE.md).
STATE_MOVE_CONTEXT_KEY = "c2p_opportunity_state_recorded"

MODULE = "c2p_property_lease"


class C2pPropertyOpportunity(models.Model):
    _name = "c2p.property.opportunity"
    _description = "Property Acquisition Opportunity"
    _inherit = ["mail.thread", "mail.activity.mixin", "c2p.operating.cost.mixin"]

    # BR-122. Which column on c2p.operating.cost.line points back here.
    COST_LINE_FIELD = "opportunity_id"

    operating_cost_ids = fields.One2many("c2p.operating.cost.line", "opportunity_id", string="Operating Costs")
    _order = "create_date desc, id desc"

    name = fields.Char(required=True, tracking=True, help="How the building is referred to while under offer.")
    state = fields.Selection(OPPORTUNITY_STATES, default="sourced", required=True, tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)

    # ------------------------------------------------- Business Development
    sourced_by_id = fields.Many2one("res.users", string="Sourced By", readonly=True)
    landlord_id = fields.Many2one("res.partner", string="Owner", tracking=True)
    location = fields.Char(help="Area or community, as the owner describes it.")
    plot_no = fields.Char(string="Plot No.")
    building_configuration = fields.Char(help="e.g. G+4, as the title deed states it.")
    apartment_count = fields.Integer(string="Apartments")
    shop_count = fields.Integer(string="Shops")
    indicative_annual_rent = fields.Monetary(
        string="Indicative Annual Rent",
        help="What the units are expected to let for in a year, before Finance costs it. "
        "The offer letter calls this indicative and so does this field.",
    )
    # BR-038. Was a boolean somebody ticked, with a help text saying the
    # itemised checklist "is not modelled here". It is now, and the client's
    # own list of seventeen is seeded. The flag is derived from that list and
    # the gates read the list itself, so writing the flag opens nothing.
    document_check_ids = fields.One2many("c2p.document.check", "opportunity_id", string="Owner's Documents")
    documents_complete = fields.Boolean(
        compute="_compute_documents_progress",
        store=True,
        string="Owner's Documents Verified",
        help="Every mandatory document is verified, waived with approval, or not applicable.",
    )
    documents_outstanding = fields.Char(
        compute="_compute_documents_progress",
        store=True,
        help="Mandatory documents not yet verified, by name.",
    )
    documents_progress = fields.Char(
        compute="_compute_documents_progress",
        store=True,
        string="Documents",
        help="Mandatory documents collected and verified, out of how many.",
    )
    source_note = fields.Text(string="How It Came To Us")

    # -------------------------------------------------------------- Finance
    finance_user_id = fields.Many2one(
        "res.users",
        string="Finance Reviewer",
        tracking=True,
        help="Who is costing it. The activity goes to this person.",
    )
    proposed_annual_cost = fields.Monetary(
        string="Proposed Annual Cost",
        help="What Finance recommends we commit to pay the owner each year.",
    )
    costed_by_id = fields.Many2one("res.users", string="Costed By", readonly=True)
    costed_on = fields.Datetime(readonly=True)
    cost_note = fields.Text(string="Finance's Recommendation")

    # The underwriting question, answered before the money is committed rather
    # than after. Same arithmetic the head lease uses, so a deal that looks
    # thin here looks thin there too.
    annual_total_cost = fields.Monetary(
        compute="_compute_breakeven",
        store=True,
        string="Total Annual Cost",
        help="The landlord's rent plus the cost of running the building. "
        "This, not the landlord's rent alone, is what the rent has to cover.",
    )
    breakeven_occupancy = fields.Float(
        compute="_compute_breakeven",
        store=True,
        string="Break-Even Occupancy %",
        help="Share of the indicative rent that must be let before the building covers its total cost.",
    )
    indicative_margin = fields.Monetary(compute="_compute_breakeven", store=True)
    suggested_annual_rent = fields.Monetary(
        compute="_compute_breakeven",
        store=True,
        help="Total cost plus the target margin — the rent the costing workbook "
        "would ask for. A starting point for Senior Management's quotation, not the quotation.",
    )

    @api.depends(
        "indicative_annual_rent",
        "proposed_annual_cost",
        "annual_operating_cost",
        "target_margin_pct",
    )
    def _compute_breakeven(self):
        """BR-122, corrected.

        This read `landlord cost / indicative rent`, which omitted every cost
        of running the building and so reported a lower break-even than the
        truth — on the screen Business Development uses to decide whether to
        take a building. The client's costing workbook has never worked that
        way, and BR-122 named operating costs explicitly.
        """
        for rec in self:
            rent = rec.indicative_annual_rent or 0.0
            total = (rec.proposed_annual_cost or 0.0) + (rec.annual_operating_cost or 0.0)
            rec.annual_total_cost = total
            rec.breakeven_occupancy = breakeven_occupancy(total, rent)
            rec.indicative_margin = rent - total
            rec.suggested_annual_rent = suggested_annual_rent(total, rec.target_margin_pct)

    # ---------------------------------------------------------- Management
    approver_user_id = fields.Many2one("res.users", string="Approver", tracking=True)
    approved_by_id = fields.Many2one("res.users", string="Approved By", readonly=True)
    approved_on = fields.Datetime(readonly=True)
    decision_note = fields.Text(help="The approver's note, and the reason when it is sent back or declined.")

    # ---------------------------------------------- Admin / Property Management
    # The fifth lane of the flow chart. Named here so the hand-off has a
    # person, the same as Finance and Senior Management: work that arrives in
    # a department rather than in somebody's list is the failure the chart is
    # drawn to prevent.
    admin_user_id = fields.Many2one(
        "res.users",
        string="Admin Owner",
        tracking=True,
        help="Who in Admin / Property Management verifies the documents and creates the records.",
    )
    verified_by_id = fields.Many2one("res.users", string="Documents Verified By", readonly=True, copy=False)
    verified_on = fields.Datetime(readonly=True, copy=False)

    # ------------------------------------------------------------- Outcome
    negotiation_rounds = fields.Integer(
        readonly=True,
        copy=False,
        help="How many times the owner sent the offer back. Kept because a "
        "building agreed on the fourth round is a different deal from one "
        "agreed on the first, and nothing else records that.",
    )
    offer_sent_on = fields.Date(string="Offer Sent")
    owner_response_on = fields.Date(string="Owner Responded")
    building_id = fields.Many2one("c2p.building", readonly=True, copy=False)
    head_lease_id = fields.Many2one("c2p.head.lease", readonly=True, copy=False)

    # --------------------------------------------------------------- guards
    @api.constrains("apartment_count", "shop_count", "indicative_annual_rent", "proposed_annual_cost")
    def _check_figures_are_not_negative(self):
        for rec in self:
            if min(rec.apartment_count, rec.shop_count, rec.indicative_annual_rent, rec.proposed_annual_cost) < 0:
                raise ValidationError(self.env._("Counts and amounts cannot be negative."))

    @api.depends("document_check_ids.level", "document_check_ids.mandatory")
    def _compute_documents_progress(self):
        for rec in self:
            mandatory = rec.document_check_ids.filtered("mandatory")
            missing = mandatory.filtered(lambda c: c.level < SATISFIED)
            rec.documents_complete = bool(mandatory) and not missing
            rec.documents_outstanding = ", ".join(missing.mapped("requirement_id.name"))
            rec.documents_progress = self.env._(
                "%(collected)s collected, %(verified)s verified of %(total)s",
                collected=len(mandatory.filtered(lambda c: c.level >= COLLECTED)),
                verified=len(mandatory) - len(missing),
                total=len(mandatory),
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["state"] = "sourced"
            vals["sourced_by_id"] = self.env.uid
        records = super().create(vals_list)
        # BR-038. Built when the record exists, so the first hand-off is gated
        # from the start and nobody has to remember to ask for the list.
        records.action_build_checklist()
        return records

    def action_build_checklist(self):
        """Add a line for each active requirement the record lacks.

        Additive, so a requirement the client adds later reaches records
        already in flight - including any created before the checklist
        existed - without disturbing anything verified on them.
        """
        Requirement = self.env["c2p.document.requirement"].sudo()
        Check = self.env["c2p.document.check"].sudo()
        for rec in self:
            # Owner's documents only: the tenant's file is the lease's (BR-077).
            wanted = Requirement.search([("company_id", "in", [False, rec.company_id.id]), ("subject", "=", "owner")])
            missing = wanted - rec.document_check_ids.requirement_id
            Check.create([{"requirement_id": req.id, "opportunity_id": rec.id} for req in missing])
        return True

    def _refuse_unless_documents_reach(self, level, what, stage=None):
        """BR-038's gate. Called from the transitions, never from a button alone.

        Reads the checklist lines, not `documents_complete`: a stored compute
        can still be written through the ORM, and a gate whose input can be
        written is a gate with its bypass beside it.
        """
        for rec in self:
            if not rec.document_check_ids:
                raise UserError(self.env._("%s has no owner's document checklist. Build it first.", rec.display_name))
            lines = rec.document_check_ids.filtered("mandatory")
            if stage:
                lines = lines.filtered(lambda c, s=stage: c.stage == s)
            short = lines.filtered(lambda c, lv=level: c.level < lv)
            if short:
                raise UserError(
                    self.env._(
                        "%(name)s cannot go %(what)s yet. Still outstanding: %(missing)s.",
                        name=rec.display_name,
                        what=what,
                        missing=", ".join(short.mapped("requirement_id.name")),
                    )
                )

    def action_view_documents(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Owner's Documents"),
            "res_model": "c2p.document.check",
            "view_mode": "list,form",
            "domain": [("opportunity_id", "=", self.id)],
            "context": {"default_opportunity_id": self.id},
        }

    def write(self, vals):
        if "state" in vals and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            raise UserError(
                self.env._(
                    "An opportunity's stage follows its buttons. Each one checks the move "
                    "is allowed, records who made it and tells the next person."
                )
            )
        return super().write(vals)

    def _set_state(self, target, **extra):
        self.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write({"state": target, **extra})

    def _require(self, *states):
        labels = dict(OPPORTUNITY_STATES)
        for rec in self:
            if rec.state not in states:
                raise UserError(
                    self.env._(
                        "%(name)s is %(state)s; this step expects %(expected)s.",
                        name=rec.name,
                        state=labels[rec.state],
                        expected=", ".join(labels[s] for s in states),
                    )
                )

    def _require_group(self, xmlid, what):
        """Role checks ignore the state-move context key, deliberately."""
        if self.env.su:
            return
        if not self.env.user.has_group(f"{MODULE}.{xmlid}"):
            raise UserError(self.env._("%s", what))

    def _hand_to(self, user, summary):
        """Schedule the receiving person's activity, so the handoff is real.

        Without this the stage changes and nobody is told, which is the
        failure the client's flow chart is drawn to prevent: work sitting
        between two departments because each thinks the other has it.
        """
        for rec in self:
            if not user:
                continue
            rec.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=summary,
                user_id=user.id,
            )

    # ----------------------------------------------------------- the lanes
    def action_send_to_finance(self):
        """Business Development hands over for costing."""
        self._require("sourced", "with_management")
        # Flow chart, Business Development lane: collect the initial property
        # and ownership documents, then submit for evaluation. Collected is
        # enough here; verifying them is Admin's lane, later.
        self._refuse_unless_documents_reach(COLLECTED, self.env._("to Finance"), stage="sourcing")
        for rec in self:
            if not rec.finance_user_id:
                raise UserError(self.env._("Name the Finance reviewer before sending %s over.", rec.name))
        self._set_state("with_finance")
        for rec in self:
            rec._hand_to(rec.finance_user_id, self.env._("Cost this property and recommend an annual figure"))

    def action_return_costing(self):
        """Finance returns the figure. Only Finance may."""
        self._require_group("group_finance", "Costing a property is a Finance action.")
        self._require("with_finance")
        for rec in self:
            if rec.proposed_annual_cost <= 0:
                raise UserError(self.env._("Enter the proposed annual cost for %s before returning it.", rec.name))
        self._set_state("costed", costed_by_id=self.env.uid, costed_on=fields.Datetime.now())

    def action_send_to_management(self):
        self._require("costed")
        for rec in self:
            if not rec.approver_user_id:
                raise UserError(self.env._("Name the approver before sending %s up.", rec.name))
        self._set_state("with_management")
        for rec in self:
            rec._hand_to(rec.approver_user_id, self.env._("Approve or revise the commercial terms"))

    def action_approve(self):
        """Senior Management approves the commercial terms.

        Who may is not invented here: the client's flow chart puts this in the
        Senior Management lane, and `group_ceo` is the group that carries it.
        What they may approve *up to* is OD-06's, still open.
        """
        self._require_group("group_ceo", "Approving acquisition terms is a Senior Management action.")
        self._require("with_management")
        for rec in self:
            if rec.approver_user_id == self.env.user and rec.sourced_by_id == self.env.user:
                raise UserError(
                    self.env._(
                        "%(user)s sourced this opportunity and cannot also be its only approver.",
                        user=self.env.user.display_name,
                    )
                )
        self._set_state("approved", approved_by_id=self.env.uid, approved_on=fields.Datetime.now())
        for rec in self:
            rec._hand_to(rec.sourced_by_id, self.env._("Approved — put the offer to the owner"))

    def action_request_revision(self):
        """Sent back for a revised quotation, as the flow chart's No branch."""
        self._require_group("group_ceo", "Sending terms back is a Senior Management action.")
        self._require("with_management")
        self._set_state("costed")
        for rec in self:
            rec._hand_to(rec.finance_user_id, self.env._("Terms sent back — revise the costing"))

    def action_record_offer_sent(self):
        self._require("approved")
        self._set_state("offered", offer_sent_on=fields.Date.context_today(self))

    def action_record_acceptance(self):
        self._require("offered")
        self._set_state("accepted", owner_response_on=fields.Date.context_today(self))

    def action_negotiate(self):
        """The owner wants different terms. Flow chart, Business Development
        lane: "Negotiate revised terms and resubmit".

        It returns to Approved rather than to Costed, because the chart's
        arrow goes back to "Prepare and submit approved offer" and not into
        Finance. Where the revised terms change the economics, Business
        Development sends it back to Finance itself - `action_send_to_finance`
        already accepts a return from management for exactly that.
        """
        self._require("offered")
        for rec in self:
            rec.negotiation_rounds += 1
        self._set_state("negotiating")
        for rec in self:
            rec._hand_to(
                rec.sourced_by_id,
                self.env._("Agree revised terms with the owner and resubmit the offer"),
            )

    def action_resubmit_offer(self):
        """Back to an offer the company stands behind, with the round counted."""
        self._require("negotiating")
        self._set_state("approved")

    def action_hand_to_admin(self):
        """Accepted, so the documentation goes to Admin / Property Management.

        The chart has Admin "Receive approved offer and property
        documentation" and then "Verify required documents and agreement" -
        a second check, by the department that will own the building, on the
        pack Business Development collected at sourcing. The old flow went
        from Accepted straight to creating records, which skipped the lane
        entirely.
        """
        self._require("accepted")
        # "Coordinate final agreement and documentation" precedes Admin's
        # "Receive approved offer and property documentation": the whole pack
        # travels, not part of it.
        self._refuse_unless_documents_reach(COLLECTED, self.env._("to Admin"))
        for rec in self:
            if not rec.admin_user_id:
                raise UserError(self.env._("Name who in Admin is taking %s before handing it over.", rec.name))
        self._set_state("with_admin")
        for rec in self:
            rec._hand_to(
                rec.admin_user_id,
                self.env._("Verify the documents and the signed agreement, then create the property records"),
            )

    def action_decline(self):
        self._require("sourced", "with_finance", "costed", "with_management", "approved", "offered", "negotiating")
        self._set_state("declined", owner_response_on=fields.Date.context_today(self))

    def action_withdraw(self):
        for rec in self:
            if rec.state in CLOSED_STATES:
                raise UserError(self.env._("%s is already closed.", rec.name))
        self._set_state("withdrawn")

    # -------------------------------------------------------- the handover
    def action_convert(self):
        """Create the building and a DRAFT head lease, and stop there.

        Deliberately draft. BR-027 holds a head lease closed until the signed
        agreement, the landlord's bank account, the authority to contract and
        collect, the plot and municipality references and insurance in force
        are all present. An opportunity carries none of those, so converting
        straight to Active would walk round the gate that stops this company
        committing to a landlord on incomplete evidence.
        """
        self._require("with_admin")
        # "Verify required documents and agreement" precedes "Create property
        # and unit records". Received is not verified.
        self._refuse_unless_documents_reach(SATISFIED, self.env._("into a building"))
        for rec in self:
            if rec.building_id:
                raise UserError(self.env._("%s has already been converted.", rec.name))
            if not rec.landlord_id:
                raise UserError(self.env._("Record the owner on %s before converting it.", rec.name))
            building = self.env["c2p.building"].create(
                {
                    "name": rec.name,
                    "code": (rec.plot_no or rec.name)[:8].upper().replace(" ", ""),
                    "owner_id": rec.landlord_id.id,
                    "plot_no": rec.plot_no,
                    "operating_model": "head_lease",
                    "declared_residential_units": rec.apartment_count,
                    "declared_commercial_units": rec.shop_count,
                    "company_id": rec.company_id.id,
                }
            )
            head_lease = self.env["c2p.head.lease"].create(
                {
                    "building_id": building.id,
                    "landlord_id": rec.landlord_id.id,
                    "date_start": fields.Date.context_today(rec),
                    "date_end": fields.Date.add(fields.Date.context_today(rec), years=3),
                    "annual_amount": rec.proposed_annual_cost,
                    "company_id": rec.company_id.id,
                }
            )
            rec._set_state(
                "converted",
                building_id=building.id,
                head_lease_id=head_lease.id,
                verified_by_id=self.env.uid,
                verified_on=fields.Datetime.now(),
            )
            rec.message_post(
                body=self.env._(
                    "Converted to building %(building)s and a draft head lease. Still outstanding "
                    "before it can be activated: %(blockers)s",
                    building=building.display_name,
                    blockers=head_lease.activation_blockers or self.env._("nothing"),
                )
            )

    def action_view_head_lease(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "c2p.head.lease",
            "res_id": self.head_lease_id.id,
            "view_mode": "form",
        }
