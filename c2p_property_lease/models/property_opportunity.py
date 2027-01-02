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

Since 22 December 2026 it also follows a second client document, the Business
Development Manager's own workflow: New Building Lead, Site Inspection,
Building Details & Inventory, Building Calculation, Building Finalization,
Documentation, Building Handover, and then Building Handed Over. That
document draws seven boxes and no lanes; the flow chart draws five lanes and
no inspection or handover. They describe the same deal and neither replaces
the other, so the record keeps both: `stage` is the box it is in, in the
BDM's words, and `state` is the step inside that box, which is where the
flow chart's hand-offs to Finance, Senior Management and Admin still happen.
One table below says which step belongs to which box.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .document_requirement import COLLECTED
from .document_requirement import SATISFIED
from .head_lease import DEFAULT_LANDLORD_CHEQUES
from .head_lease import LANDLORD_CHEQUE_OPTIONS
from .operating_cost import DEFAULT_CONTRACT_YEARS
from .operating_cost import DEFAULT_LANDLORD_DEPOSIT_PCT
from .operating_cost import annualised
from .operating_cost import breakeven_occupancy
from .operating_cost import cost_for_term
from .operating_cost import costing_term_months
from .operating_cost import suggested_annual_rent
from .operating_cost import term_expenses
from .operating_cost import term_rent

# The BDM workflow's boxes, in its order and its words. "Not Proceeding" is
# ours: the document has no box for a building that was turned down, and a
# pipeline with nowhere to put one shows it for ever in the stage it died in.
OPPORTUNITY_STAGES = [
    ("lead", "New Building Lead"),
    ("inspection", "Site Inspection"),
    ("details", "Building Details & Inventory"),
    ("calculation", "Building Calculation"),
    ("finalization", "Building Finalization"),
    ("documentation", "Documentation"),
    ("handover", "Building Handover"),
    ("handed_over", "Building Handed Over"),
    ("closed", "Not Proceeding"),
]

# (step, its label, the box it sits in). One table, because the states and the
# stages are two structures that have to agree about a set of values and this
# codebase has been bitten by exactly that many times over (CLAUDE.md). Both
# selections and the mapping are read off it; a step added here without a box
# does not load, and test_every_step_sits_in_a_stage_the_workflow_draws walks
# the other direction.
OPPORTUNITY_STATE_TABLE = [
    ("sourced", "Sourced", "lead"),
    ("inspection", "Being Inspected", "inspection"),
    ("details", "Details & Inventory", "details"),
    ("with_finance", "With Finance", "calculation"),
    ("costed", "Costed", "calculation"),
    ("with_management", "With Management", "finalization"),
    ("approved", "Approved", "finalization"),
    ("offered", "Offer With Owner", "finalization"),
    # The flow chart's "Owner accepts offer? -> No -> Negotiate revised terms
    # and resubmit", which loops back into the offer rather than ending. A
    # refused offer was terminal here, which made every owner who wanted a
    # better number look like a lost building.
    ("negotiating", "Negotiating Revised Terms", "finalization"),
    ("accepted", "Accepted", "finalization"),
    # Admin / Property Management, the fifth lane. The approved offer and the
    # documentation arrive here and are verified a second time - by a
    # different department from the one that collected them - before any
    # record is created. Converting straight from Accepted skipped that.
    ("with_admin", "With Admin — Verification", "documentation"),
    # Was "converted", and the end of the record. The BDM workflow has a
    # stage after the building exists: it has to be handed over, counted and
    # snagged before it is "ready for property management operations".
    ("handover", "Handover In Progress", "handover"),
    ("handed_over", "Handed Over", "handed_over"),
    ("declined", "Declined", "closed"),
    ("withdrawn", "Withdrawn", "closed"),
]
OPPORTUNITY_STATES = [(key, label) for key, label, _stage in OPPORTUNITY_STATE_TABLE]
STAGE_OF_STATE = {key: stage for key, _label, stage in OPPORTUNITY_STATE_TABLE}

# Nothing moves on from here; the opportunity is finished either way.
CLOSED_STATES = ("handed_over", "declined", "withdrawn")

# The building and its units exist. There is nothing left to decline or
# withdraw: what is wrong from here on is a snag, or a matter for the head lease.
# While the figures are still being worked out: the steps in which the costing
# can be changed, on the screen and by an uploaded workbook alike.
COSTING_OPEN_STATES = ("sourced", "inspection", "details", "with_finance", "costed")
# Before the hand-off to Finance. Business Development may enter the costing
# here - the landlord's figure and the running costs they were told on the
# visit - so that Finance receives a building with numbers on it (decided
# 23 December 2026, OD-30). From With Finance on, the costing is Finance's:
# Business Development can read it and no longer change it. The access row
# for cost lines in security/ir.access.csv carries the same states and
# test_costing_before_finance.py holds the two together.
BEFORE_FINANCE_STATES = tuple(state for state in COSTING_OPEN_STATES if state not in ("with_finance", "costed"))

RECORDS_EXIST_STATES = ("handover", "handed_over")

INSPECTION_STATUSES = [
    ("pending", "Pending"),
    ("suitable", "Suitable"),
    ("unsuitable", "Not Suitable"),
]

# Set by the transition methods. A convention for the audit trail and not a
# boundary: every role check below ignores it, because a privileged act whose
# bypass is a context key is not guarded (CLAUDE.md).
STATE_MOVE_CONTEXT_KEY = "c2p_opportunity_state_recorded"

# What `_hand_to` leaves with the next person, and what moving the building on
# takes away again. A type of its own for the reason the tenancy's approval has
# one (NS-027): the hand-offs can be found and closed without touching a
# reminder somebody added to the building themselves.
HANDOFF_ACTIVITY = "c2p_property_lease.mail_activity_acquisition_handoff"

# What a lead needs before somebody is sent to look at the building: each entry
# is a field, or several any one of which will do. The refusal names them by
# the label the form shows, read from the field itself. It used to describe
# them in words of its own, and "who we are speaking to" sent the client's
# first reviewer to the box labelled Speaking To - which was filled - while the
# empty one was Agent / Owner Name (NS-027).
INSPECTION_NEEDS = (("contact_name",), ("contact_phone", "contact_email"), ("location",))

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
    stage = fields.Selection(
        OPPORTUNITY_STAGES,
        compute="_compute_stage",
        store=True,
        index=True,
        group_expand="_group_expand_stage",
        help="Where it is in the Business Development workflow. Follows from the step; it is never set.",
    )

    @api.depends("state")
    def _compute_stage(self):
        for rec in self:
            rec.stage = STAGE_OF_STATE.get(rec.state)

    @api.model
    def _group_expand_stage(self, stages, domain):
        """Every box is a column, including the empty ones: a pipeline that
        hides Site Inspection because nothing is being inspected today no
        longer looks like the workflow it follows."""
        return [key for key, _label in OPPORTUNITY_STAGES]

    # ------------------------------------------- Stage 1, New Building Lead
    # "Agent / Owner Name" and "Contact Details". Plain text on purpose: a
    # lead is often a name and a mobile number on a hoarding, and making
    # somebody create a contact record for it is how leads end up in a
    # notebook instead. `landlord_id` below is the owner as a party, and is
    # only needed once there is a deal to put a name on.
    contact_name = fields.Char(string="Agent / Owner Name", tracking=True)
    contact_role = fields.Selection(
        [("owner", "Owner"), ("agent", "Agent")],
        string="Speaking To",
        default="owner",
    )
    contact_phone = fields.Char(string="Phone")
    contact_email = fields.Char(string="Email")

    # ------------------------------------------------ Stage 2, Site Inspection
    inspection_date = fields.Date(tracking=True)
    inspected_by_id = fields.Many2one("res.users", string="Inspection By", tracking=True)
    inspection_remarks = fields.Text()
    inspection_media_ids = fields.Many2many(
        "ir.attachment",
        "c2p_opportunity_inspection_media_rel",
        "opportunity_id",
        "attachment_id",
        string="Photos / Videos",
    )
    inspection_media_count = fields.Integer(
        compute="_compute_inspection_media_count", string="Photos / Videos Attached"
    )
    # The workflow names the field and not its values. These three are the
    # least that lets the stage end one way or the other; whether the client
    # wants more of them is OD-24.
    inspection_status = fields.Selection(INSPECTION_STATUSES, default="pending", required=True, tracking=True)

    @api.depends("inspection_media_ids")
    def _compute_inspection_media_count(self):
        for rec in self:
            rec.inspection_media_count = len(rec.sudo().inspection_media_ids)

    # ------------------------------- Stage 3, Building Details & Inventory
    furnishing = fields.Selection(
        [("furnished", "Furnished"), ("unfurnished", "Unfurnished")],
        tracking=True,
    )
    has_gym = fields.Boolean(string="Gym")
    has_pool = fields.Boolean(string="Swimming Pool")
    has_parking = fields.Boolean(string="Parking")
    # NS-047. Client point, Business Development 1: how many, not only whether.
    parking_spaces = fields.Integer(string="Parking Spaces")
    unit_line_ids = fields.One2many("c2p.property.opportunity.unit", "opportunity_id", string="Unit List")
    unit_line_count = fields.Integer(compute="_compute_unit_list", store=True, string="Units Listed")
    listed_apartment_count = fields.Integer(compute="_compute_unit_list", store=True)
    listed_shop_count = fields.Integer(compute="_compute_unit_list", store=True)
    listed_area_sqft = fields.Float(compute="_compute_unit_list", store=True, string="Total Area (sq ft)")

    @api.depends("unit_line_ids.is_commercial", "unit_line_ids.area_sqft")
    def _compute_unit_list(self):
        for rec in self:
            commercial = rec.unit_line_ids.filtered("is_commercial")
            rec.unit_line_count = len(rec.unit_line_ids)
            rec.listed_shop_count = len(commercial)
            rec.listed_apartment_count = len(rec.unit_line_ids) - len(commercial)
            rec.listed_area_sqft = sum(rec.unit_line_ids.mapped("area_sqft"))

    # ------------------------------------------------- Business Development
    sourced_by_id = fields.Many2one("res.users", string="Sourced By", readonly=True)
    landlord_id = fields.Many2one("res.partner", string="Owner", tracking=True)
    # The label is here and not on the form, so that the form, the list and the
    # refusal that asks for it all call it the same thing.
    location = fields.Char(string="Area / Location", help="Area or community, as the owner describes it.")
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
        help="What we would commit to pay the owner each year. Business Development may enter the "
        "landlord's figure before the building goes to Finance; from then on it is Finance's "
        "to change, and Finance confirms it when the costing is returned.",
    )
    costed_by_id = fields.Many2one("res.users", string="Costed By", readonly=True)
    costed_on = fields.Datetime(readonly=True)
    cost_note = fields.Text(string="Finance's Recommendation")
    # Not a cost - it comes back - and for that reason kept out of the cost
    # base and out of break-even. It is still money the building ties up from
    # the day it is signed, and "confirm rent, deposit and other agreed
    # payments" is a line of the client's own finalization checklist that the
    # record had nowhere to answer.
    landlord_deposit_pct = fields.Float(
        string="Security Cheque % of Annual Rent",
        default=DEFAULT_LANDLORD_DEPOSIT_PCT,
        help="The undated guarantee cheque the head lease asks for, as a percentage of the annual rent. "
        "5% in the client's agreement.",
    )
    landlord_deposit_amount = fields.Monetary(
        compute="_compute_landlord_deposit",
        store=True,
        string="Security Cheque to Landlord",
        help="Returnable, so not part of the cost. Carried to the head lease at conversion.",
    )

    @api.depends("proposed_annual_cost", "landlord_deposit_pct")
    def _compute_landlord_deposit(self):
        for rec in self:
            rec.landlord_deposit_amount = rec.proposed_annual_cost * (rec.landlord_deposit_pct or 0.0) / 100.0

    # ------------------------------------------------ The workbook's terms
    # NS-010. "Details from Atif" at the head of the costing workbook: rent a
    # year, contract years, months of grace. With the defaults - three years,
    # no grace, nothing typed over - the costing below comes to exactly what
    # it came to before these fields existed: landlord rent plus running
    # costs, per year. They change the answer only when somebody fills them in.
    contract_years = fields.Float(
        default=DEFAULT_CONTRACT_YEARS,
        required=True,
        tracking=True,
        help="Years the landlord is paid for. The rent-free months are added to this, not taken out of it.",
    )
    grace_months = fields.Float(
        string="Rent-Free Months",
        tracking=True,
        help="Months at the landlord's cost. The building's cost is spread over the contract years plus these.",
    )
    # NS-045. The two facts the head lease agreement and its payment schedule
    # (Appendix 2) state that the costing never needed: when the term starts and
    # how many cheques a year the owner is paid in. Both are carried to the head
    # lease at conversion, so they are typed once.
    lease_start_date = fields.Date(
        string="Agreement Start",
        tracking=True,
        help="The date the head lease starts. Printed on the agreement and the payment schedule, and "
        "carried to the head lease at conversion.",
    )
    lease_end_date = fields.Date(
        string="Agreement End",
        compute="_compute_lease_end_date",
        help="The start plus the contract years and the rent-free months.",
    )
    landlord_cheque_count = fields.Selection(
        LANDLORD_CHEQUE_OPTIONS,
        default=DEFAULT_LANDLORD_CHEQUES,
        string="Landlord Paid In (per year)",
        help="Cheques a year to the owner. Printed on the payment schedule and carried to the head lease.",
    )

    def _agreement_end(self, start):
        """The one place the agreement's end is derived: the conversion dates
        the head lease with it and the documents print it."""
        self.ensure_one()
        return fields.Date.add(start, months=round(self.costing_term_months))

    @api.depends("lease_start_date", "costing_term_months")
    def _compute_lease_end_date(self):
        for rec in self:
            rec.lease_end_date = rec._agreement_end(rec.lease_start_date) if rec.lease_start_date else False

    def _landlord_payment_schedule(self):
        """NS-045. The instalment rows of the payment schedule (Appendix 2).

        The landlord's rent for the term in equal cheques - the yearly count
        times the contract years - with the last cheque taking the rounding so
        the rows sum to the term's rent exactly. Dates and cheque numbers are
        not here: they are written on the cheques when they are drawn, and the
        client's form leaves them to be filled in by hand.
        """
        self.ensure_one()
        per_year = int(self.landlord_cheque_count or DEFAULT_LANDLORD_CHEQUES)
        count = max(1, round(per_year * (self.contract_years or 0.0)))
        total = self.rent_for_term or 0.0
        currency = self.currency_id
        rows, allocated = [], 0.0
        for number in range(1, count + 1):
            amount = currency.round(total / count) if number < count else currency.round(total - allocated)
            allocated += amount
            rows.append({"number": number, "count": count, "amount": amount, "words": currency.amount_to_text(amount)})
        return rows

    expense_months = fields.Float(
        string="Months Of Expenses",
        help="Leave empty to run the expenses for the whole term. One of the client's sheets "
        "counts a month more than the term; this is where that goes.",
    )
    term_rent_override = fields.Monetary(
        string="Rent For The Term (negotiated)",
        help="A total agreed with the owner that is not simply the annual rent times the years. "
        "Empty uses the calculation.",
    )
    term_expense_adjustment = fields.Monetary(
        string="Adjustment To Term Expenses",
        help="Added to the expenses for the term. Negative to take something off.",
    )
    vacant_discount_pct = fields.Float(
        string="Discount For Vacant Units %",
        help="Shown beside each unit's rent as a second price. It changes no total.",
    )
    fixed_rent_reduction = fields.Monetary(
        string="Fixed Reduction Per Unit",
        help="Shown beside each unit's rent as a third price. It changes no total.",
    )
    costing_term_months = fields.Float(compute="_compute_breakeven", store=True, string="Costing Term (months)")
    term_total_cost = fields.Monetary(
        compute="_compute_breakeven",
        store=True,
        string="Total Cost For The Term",
        help="Rent for the term plus expenses for the term.",
    )
    cost_per_sqft = fields.Float(
        compute="_compute_breakeven",
        store=True,
        digits=(16, 4),
        string="Cost Per Sq Ft (term)",
        help="Total cost for the term over the listed area. Each unit's cost is its area times this.",
    )
    # NS-031. The costing screen shows the figures per year; the client's sheet
    # shows the same figures for the whole agreed term, side by side. These are
    # the term halves of the cost, so a Whole Term tab can set each term figure
    # beside its own per-year one. They are the parts term_total_cost sums, read
    # from the same helpers, so the three cannot drift.
    rent_for_term = fields.Monetary(
        compute="_compute_breakeven",
        store=True,
        string="Landlord Rent For The Term",
        help="The annual rent times the contract years (or the negotiated total). Beside Proposed Annual Cost.",
    )
    expenses_for_term = fields.Monetary(
        compute="_compute_breakeven",
        store=True,
        string="Operating Cost For The Term",
        help="The running cost over the whole ownership term. Beside the annual operating cost.",
    )
    cost_per_sqft_annual = fields.Float(
        compute="_compute_breakeven",
        store=True,
        digits=(16, 4),
        string="Cost Per Sq Ft (year)",
        help="Total annual cost over the listed area. The per-year twin of Cost Per Sq Ft (term).",
    )

    @api.constrains("contract_years", "grace_months", "expense_months", "vacant_discount_pct")
    def _check_the_terms_make_a_term(self):
        for rec in self:
            if rec.contract_years <= 0:
                raise ValidationError(self.env._("The contract must run for some time: enter the contract years."))
            if rec.grace_months < 0 or rec.expense_months < 0:
                raise ValidationError(self.env._("Months cannot be negative."))
            if not 0 <= rec.vacant_discount_pct < 100:
                raise ValidationError(self.env._("A discount is between 0 and 100 per cent."))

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
    # Stage 4's "Profit Margin". A percentage of the rent, because that is the
    # figure the costing workbook carries and the one a target is set against.
    indicative_margin_pct = fields.Float(
        compute="_compute_breakeven",
        store=True,
        string="Profit Margin %",
        help="The margin as a share of the indicative rent.",
    )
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
        "contract_years",
        "grace_months",
        "expense_months",
        "term_rent_override",
        "term_expense_adjustment",
        "listed_area_sqft",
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
            # NS-010. One figure, not two: the annual cost on this screen and
            # the annual cost the unit costing divides among the units are the
            # same number, so a second "costing" cannot disagree with the
            # first - which is what the two tabs on the trial did.
            months = costing_term_months(rec.contract_years, rec.grace_months)
            term_cost = cost_for_term(
                rec.proposed_annual_cost,
                rec.contract_years,
                rec.annual_operating_cost,
                grace_months=rec.grace_months,
                expense_months=rec.expense_months,
                rent_for_term=rec.term_rent_override,
                expense_adjustment=rec.term_expense_adjustment,
            )
            total = annualised(term_cost, months)
            rec.costing_term_months = months
            rec.term_total_cost = term_cost
            rec.rent_for_term = term_rent(rec.proposed_annual_cost, rec.contract_years, rec.term_rent_override)
            rec.expenses_for_term = term_expenses(
                rec.annual_operating_cost,
                rec.contract_years,
                rec.grace_months,
                rec.expense_months,
                rec.term_expense_adjustment,
            )
            rec.cost_per_sqft = term_cost / rec.listed_area_sqft if rec.listed_area_sqft else 0.0
            rec.cost_per_sqft_annual = total / rec.listed_area_sqft if rec.listed_area_sqft else 0.0
            rec.annual_total_cost = total
            rec.breakeven_occupancy = breakeven_occupancy(total, rent)
            rec.indicative_margin = rent - total
            rec.indicative_margin_pct = (rent - total) / rent * 100.0 if rent else 0.0
            rec.suggested_annual_rent = suggested_annual_rent(total, rec.target_margin_pct)

    # ------------------------------------- The building result (NS-010)
    # The block at the foot of the workbook's costing sheets. Not stored: it
    # is a sum over the rows above it and is read on one screen and one print.
    budget_income = fields.Monetary(
        compute="_compute_building_result",
        string="Budgeted Income",
        help="The units' budgeted rents added up. Beside Expected Rental Income, which is Business "
        "Development's estimate made before the units were costed.",
    )
    budget_profit = fields.Monetary(compute="_compute_building_result", string="Budgeted Profit")
    budget_profit_pct = fields.Float(compute="_compute_building_result", string="Budgeted Profit %")
    budget_breakeven_pct = fields.Float(compute="_compute_building_result", string="Break-Even On Budget %")
    unit_cost_total = fields.Monetary(compute="_compute_building_result", string="Cost Carried By The Units")
    unallocated_cost = fields.Monetary(
        compute="_compute_building_result",
        string="Cost Not Carried By Any Unit",
        help="The building's annual cost less what the units carry. Not zero when units are costed at "
        "typed figures, or when a unit has no area: the workbook has both, and there the difference "
        "is simply not shown.",
    )
    avg_rent_per_apartment = fields.Monetary(compute="_compute_building_result", string="Average Rent Per Apartment")
    avg_cost_per_unit = fields.Monetary(compute="_compute_building_result", string="Average Cost Per Unit")
    actual_income = fields.Monetary(
        compute="_compute_building_result", compute_sudo=True, string="Actual Income (let units)"
    )
    actual_profit = fields.Monetary(compute="_compute_building_result", compute_sudo=True, string="Actual Profit")
    income_variance = fields.Monetary(
        compute="_compute_building_result", compute_sudo=True, string="Actual Less Budgeted Income"
    )
    units_not_let = fields.Integer(compute="_compute_building_result", compute_sudo=True, string="Units Not Yet Let")

    @api.depends(
        "annual_total_cost",
        "unit_line_ids.budget_rent",
        "unit_line_ids.annual_cost",
        "unit_line_ids.is_commercial",
        "unit_line_ids.actual_rent",
    )
    def _compute_building_result(self):
        for rec in self:
            lines = rec.unit_line_ids
            income = sum(lines.mapped("budget_rent"))
            carried = sum(lines.mapped("annual_cost"))
            homes = lines.filtered(lambda line: not line.is_commercial)
            actual = sum(lines.mapped("actual_rent"))
            rec.budget_income = income
            rec.budget_profit = income - rec.annual_total_cost
            rec.budget_profit_pct = (income - rec.annual_total_cost) / income * 100.0 if income else 0.0
            rec.budget_breakeven_pct = breakeven_occupancy(rec.annual_total_cost, income)
            rec.unit_cost_total = carried
            gap = rec.annual_total_cost - carried if lines else 0.0
            # Each unit's share is rounded to the fil, so seven of them can
            # miss the total by one or two. That is not a cost nobody carries.
            rec.unallocated_cost = 0.0 if abs(gap) < 0.01 * max(len(lines), 1) else gap
            rec.avg_rent_per_apartment = sum(homes.mapped("budget_rent")) / len(homes) if homes else 0.0
            rec.avg_cost_per_unit = rec.annual_total_cost / len(lines) if lines else 0.0
            rec.actual_income = actual
            rec.actual_profit = actual - rec.annual_total_cost if rec.building_id else 0.0
            rec.income_variance = actual - income if rec.building_id else 0.0
            rec.units_not_let = len(lines.filtered(lambda line: line.unit_id and not line.actual_rent))

    def action_print_costing_summary(self):
        return self.env.ref("c2p_property_lease.action_report_costing_summary").report_action(self)

    # ---------------------------------------------------------- Management
    approver_user_id = fields.Many2one("res.users", string="Approver", tracking=True)
    approved_by_id = fields.Many2one("res.users", string="Approved By", readonly=True)
    approved_on = fields.Datetime(readonly=True)
    decision_note = fields.Text(
        string="Management Remarks",
        help="The approver's note, and the reason when it is sent back or rejected.",
    )
    rejected_by_id = fields.Many2one("res.users", string="Rejected By", readonly=True, copy=False)
    rejected_on = fields.Datetime(readonly=True, copy=False)
    # Stage 5's three words - Approved, Rejected, Pending Approval. Derived:
    # each is already a fact on the record, and a fourth field somebody sets
    # would be free to disagree with all three.
    approval_status = fields.Selection(
        [("pending", "Pending Approval"), ("approved", "Approved"), ("rejected", "Rejected")],
        compute="_compute_approval_status",
        store=True,
        string="Management Decision",
    )

    @api.depends("state", "approved_on", "rejected_on")
    def _compute_approval_status(self):
        for rec in self:
            if rec.rejected_on:
                rec.approval_status = "rejected"
            elif rec.state == "with_management":
                rec.approval_status = "pending"
            elif rec.approved_on:
                rec.approval_status = "approved"
            else:
                rec.approval_status = False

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

    # ---------------------------------------------- Stage 7, Building Handover
    handover_date = fields.Date(tracking=True, copy=False)
    handover_document_ids = fields.Many2many(
        "ir.attachment",
        "c2p_opportunity_handover_document_rel",
        "opportunity_id",
        "attachment_id",
        string="Handover Documents",
        copy=False,
    )
    keys_received = fields.Integer(string="Keys Received", copy=False)
    access_cards_received = fields.Integer(string="Access Cards Received", copy=False)
    unit_inventory_confirmed = fields.Boolean(
        readonly=True,
        copy=False,
        help="Somebody stood in the building and confirmed the units handed over are the units on the list.",
    )
    unit_inventory_confirmed_by_id = fields.Many2one(
        "res.users", string="Inventory Confirmed By", readonly=True, copy=False
    )
    unit_inventory_confirmed_on = fields.Datetime(readonly=True, copy=False)
    handover_remarks = fields.Text(copy=False)
    snag_ids = fields.One2many("c2p.handover.snag", "opportunity_id", string="Snag List")
    open_snag_count = fields.Integer(compute="_compute_open_snag_count", store=True, string="Open Snags")
    handed_over_by_id = fields.Many2one("res.users", string="Handover Completed By", readonly=True, copy=False)
    handed_over_on = fields.Datetime(string="Handover Completed On", readonly=True, copy=False)

    @api.depends("snag_ids.state")
    def _compute_open_snag_count(self):
        for rec in self:
            rec.open_snag_count = len(rec.snag_ids.filtered(lambda snag: snag.state == "open"))

    # --------------------------------------------------------------- guards
    @api.constrains(
        "apartment_count",
        "shop_count",
        "indicative_annual_rent",
        "proposed_annual_cost",
        "keys_received",
        "access_cards_received",
    )
    def _check_figures_are_not_negative(self):
        for rec in self:
            if (
                min(
                    rec.apartment_count,
                    rec.shop_count,
                    rec.indicative_annual_rent,
                    rec.proposed_annual_cost,
                    rec.keys_received,
                    rec.access_cards_received,
                )
                < 0
            ):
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

    # The opportunity's own field, and the company default it is proposed from.
    COMPANY_DEFAULTS = {
        "finance_user_id": "c2p_acquisition_finance_user_id",
        "approver_user_id": "c2p_acquisition_approver_user_id",
        "admin_user_id": "c2p_acquisition_admin_user_id",
    }

    @api.model
    def default_get(self, fields_list):
        """Propose the company's three reviewers on a new record.

        Here and not in `create`, so the person opening the form sees who it
        will go to and can change it before saving - a default applied
        silently after the fact is one nobody knew to correct.
        """
        defaults = super().default_get(fields_list)
        company = self.env["res.company"].browse(defaults.get("company_id")) or self.env.company
        for name, source in self.COMPANY_DEFAULTS.items():
            if name in fields_list and not defaults.get(name) and company[source]:
                defaults[name] = company[source].id
        return defaults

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

        A company can switch the hold off (NS-021). The step then goes through,
        and what was outstanding is written on the record: the gap becomes a
        matter of record instead of a refusal, which is the difference between
        a control relaxed on purpose and one that has quietly gone.
        """
        for rec in self:
            hold = rec.company_id.c2p_documents_hold_steps
            if not rec.document_check_ids:
                if hold:
                    raise UserError(
                        self.env._("%s has no owner's document checklist. Build it first.", rec.display_name)
                    )
                continue
            lines = rec.document_check_ids.filtered("mandatory")
            if stage:
                lines = lines.filtered(lambda c, s=stage: c.stage == s)
            short = lines.filtered(lambda c, lv=level: c.level < lv)
            if not short:
                continue
            missing = ", ".join(short.mapped("requirement_id.name"))
            if hold:
                raise UserError(
                    self.env._(
                        "%(name)s cannot go %(what)s yet. Still outstanding: %(missing)s.",
                        name=rec.display_name,
                        what=what,
                        missing=missing,
                    )
                )
            rec.message_post(
                body=self.env._(
                    "Went %(what)s with documents outstanding: %(missing)s. Holding a step for "
                    "its documents is switched off in Settings.",
                    what=what,
                    missing=missing,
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
        if "stage" in vals:
            # A stored compute can still be written through the ORM. Nothing
            # reads the stage to decide anything, so this opens no gate - but
            # the pipeline would then show a building in a box it is not in.
            raise UserError(self.env._("An opportunity's stage follows its step and is not set directly."))
        if "state" in vals and not self.env.context.get(STATE_MOVE_CONTEXT_KEY):
            raise UserError(
                self.env._(
                    "An opportunity's stage follows its buttons. Each one checks the move "
                    "is allowed, records who made it and tells the next person."
                )
            )
        if "proposed_annual_cost" in vals:
            self._refuse_the_lease_cost_once_it_is_finances()
        # The hand-off's other half, on the write for the reason the refusal
        # above is: every move passes through here, whichever button made it.
        moving = self.browse()
        if "state" in vals:
            moving = self.filtered(lambda rec: rec.state != vals["state"])
        result = super().write(vals)
        moving._close_the_handoffs()
        return result

    def _refuse_the_lease_cost_once_it_is_finances(self):
        """On the write and not on the screen: the field's read-only state is
        a courtesy, and until this existed nothing else stood behind it."""
        if self.env.su or self.env.user.has_group(f"{MODULE}.group_finance"):
            return
        if self.env.user.has_group(f"{MODULE}.group_property_manager"):
            return
        held = self.filtered(lambda rec: rec.state not in BEFORE_FINANCE_STATES)
        if held:
            raise UserError(
                self.env._(
                    "%s is with Finance or past it. Its lease cost is Finance's to change from here.",
                    held[0].display_name,
                )
            )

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
                HANDOFF_ACTIVITY,
                summary=summary,
                user_id=user.id,
            )

    def _close_the_handoffs(self):
        """The building has moved on, so whoever it was handed to is no longer
        waited on.

        Until NS-028 nothing closed a hand-off. Every move gave the next person
        a to-do and left the last one open, so a building at handover still
        asked Finance to cost it and Senior Management to approve it. Found on
        28 December 2026, writing the client's handbook: the production
        database had eleven open on five buildings, ten of them for a step
        already taken and four of those on a building already handed over. A
        list that fills with work already done is a list nobody reads, which
        is the failure `_hand_to` was written to prevent, arrived at from the
        other side.

        As the tenancy's approval does (`_close_the_approval_todos`): done for
        whoever moved it, if it was theirs, so the history carries their name
        against the step; removed for anybody else, whose step somebody else
        took. sudo for that half only - they are other people's.

        Called from `write` before the move's own hand-off is scheduled, so
        the one to-do left open is the one the move made.
        """
        if not self:
            return
        self.activity_feedback([HANDOFF_ACTIVITY], user_id=self.env.uid)
        self.sudo().activity_unlink([HANDOFF_ACTIVITY])

    # ----------------------------------------------------------- the lanes
    def action_start_inspection(self):
        """Stage 1 to Stage 2. A lead is worth a visit once somebody can be
        rung about it and it can be found."""
        self._require("sourced")
        either = self.env._(" or ")
        for rec in self:
            missing = [
                either.join(rec._fields[name]._description_string(self.env) for name in names)
                for names in INSPECTION_NEEDS
                if not any(rec[name] for name in names)
            ]
            if missing:
                raise UserError(
                    self.env._(
                        "%(name)s is not ready for a site inspection. Fill in first: %(missing)s.",
                        name=rec.display_name,
                        missing="; ".join(missing),
                    )
                )
        self._set_state("inspection")
        for rec in self:
            rec._hand_to(rec.inspected_by_id, self.env._("Inspect the building and record what you find"))

    def action_record_inspection(self):
        """Stage 2 to Stage 3. The inspection happened, somebody is named as
        having done it, and it did not rule the building out."""
        self._require("inspection")
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.inspection_date or not rec.inspected_by_id:
                raise UserError(
                    self.env._("Record when %s was inspected and by whom before moving it on.", rec.display_name)
                )
            if rec.inspection_date > today:
                raise UserError(
                    self.env._(
                        "The inspection of %s is dated in the future. It moves on once it has happened.",
                        rec.display_name,
                    )
                )
            if rec.inspection_status == "pending":
                raise UserError(self.env._("Set the inspection status of %s; it is still Pending.", rec.display_name))
            if rec.inspection_status == "unsuitable":
                raise UserError(
                    self.env._(
                        "%s was found not suitable on inspection. Decline it, or change the "
                        "status if the inspection was repeated.",
                        rec.display_name,
                    )
                )
        self._set_state("details")

    def _refuse_unless_the_inventory_is_complete(self):
        """Stage 3's gate, and the reason the unit list exists.

        `apartment_count` and `shop_count` are what the owner says is there;
        the list is what was found. BR-016 reconciles the same two things on a
        building after it is held. Here they are reconciled before Finance
        costs it, because a costing built on 24 apartments is the wrong
        costing if there are 22.
        """
        for rec in self:
            if not rec.furnishing:
                raise UserError(self.env._("Say whether %s is furnished or unfurnished.", rec.display_name))
            if not rec.unit_line_ids:
                raise UserError(
                    self.env._("List the units of %s, with their sizes, before it is costed.", rec.display_name)
                )
            unsized = rec.unit_line_ids.filtered(lambda line: line.area_sqft <= 0)
            if unsized:
                raise UserError(
                    self.env._(
                        "%(name)s: these units have no size yet: %(units)s.",
                        name=rec.display_name,
                        units=", ".join(unsized.mapped("name")),
                    )
                )
            if (rec.listed_apartment_count, rec.listed_shop_count) != (rec.apartment_count, rec.shop_count):
                raise UserError(
                    self.env._(
                        "%(name)s is stated as %(apartments)s apartments and %(shops)s shops and offices, and the unit "
                        "list has %(listed_apartments)s and %(listed_shops)s. Correct whichever is wrong.",
                        name=rec.display_name,
                        apartments=rec.apartment_count,
                        shops=rec.shop_count,
                        listed_apartments=rec.listed_apartment_count,
                        listed_shops=rec.listed_shop_count,
                    )
                )

    def action_send_to_finance(self):
        """Business Development hands over for costing."""
        self._require("details", "with_management")
        self._refuse_unless_the_inventory_is_complete()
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

    def action_reject(self):
        """Stage 5's "Rejected": Senior Management turns the building down.

        Distinct from `action_decline`, which is the owner saying no or
        Business Development letting it go. The workflow asks for the
        management decision as a fact on the record, and a reason belongs
        with a refusal - the next person to be offered this building will
        want to know what was wrong with it last time.
        """
        self._require_group("group_ceo", "Rejecting an acquisition is a Senior Management action.")
        self._require("with_management")
        for rec in self:
            if not (rec.decision_note or "").strip():
                raise UserError(self.env._("Say in Management Remarks why %s is rejected.", rec.display_name))
        self._set_state("declined", rejected_by_id=self.env.uid, rejected_on=fields.Datetime.now())
        for rec in self:
            rec._hand_to(rec.sourced_by_id, self.env._("Rejected by management — see the remarks"))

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
        pack collected for it. The old flow went
        from Accepted straight to creating records, which skipped the lane
        entirely.
        """
        self._require("accepted")
        # The BDM workflow's Documentation stage is where the agreement, the
        # letter, the schedule and the NOCs are gathered, so entering it asks
        # for none of them. Conversion (action_convert) asks for all, verified.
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
        self._require(
            "sourced",
            "inspection",
            "details",
            "with_finance",
            "costed",
            "with_management",
            "approved",
            "offered",
            "negotiating",
        )
        self._set_state("declined", owner_response_on=fields.Date.context_today(self))

    def action_withdraw(self):
        for rec in self:
            if rec.state in CLOSED_STATES:
                raise UserError(self.env._("%s is already closed.", rec.name))
            if rec.state in RECORDS_EXIST_STATES:
                raise UserError(
                    self.env._(
                        "%s is already a building with units. It cannot be withdrawn from here; "
                        "what happens to it now is a matter for its head lease.",
                        rec.name,
                    )
                )
        self._set_state("withdrawn")

    # -------------------------------------------------------- the handover
    def _building_code(self):
        """The building's short code - the unit-number prefix, e.g. MKH.

        Derived once, from the plot number, or the name when there is no plot:
        the first eight characters, upper-cased, spaces removed. The create at
        conversion and the duplicate check before it both call this, so the two
        cannot read the plot differently - the code is UNIQUE (code, company),
        and a second derivation would be the recurring defect (CLAUDE.md).
        """
        self.ensure_one()
        return (self.plot_no or self.name or "")[:8].upper().replace(" ", "")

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
            # NS-030. The building code is UNIQUE (code, company_id). Until now
            # the only sign of a clash was the raw constraint message - "The
            # building code must be unique" - raised by the create at the foot
            # of a long verify-and-create, with nothing to say which building
            # already holds it. A reviewer hit it on a second lead for a plot
            # that was already a building - the same plot entered twice, one
            # copy already handed over. This names the clash before the create; the
            # constraint stays the backstop for the race the check cannot close.
            code = rec._building_code()
            clash = self.env["c2p.building"].search(
                [("code", "=", code), ("company_id", "=", rec.company_id.id)], limit=1
            )
            if clash:
                raise UserError(
                    self.env._(
                        "Plot %(plot)s already belongs to the building '%(name)s' (code %(code)s). "
                        "If this is the same building, withdraw this lead instead of creating it again; "
                        "if it is a different building, give it its own plot number before converting.",
                        plot=rec.plot_no or self.env._("(none)"),
                        name=clash.name,
                        code=code,
                    )
                )
            building = self.env["c2p.building"].create(
                {
                    "name": rec.name,
                    "code": code,
                    "owner_id": rec.landlord_id.id,
                    "plot_no": rec.plot_no,
                    "operating_model": "head_lease",
                    "declared_residential_units": rec.apartment_count,
                    "declared_commercial_units": rec.shop_count,
                    "company_id": rec.company_id.id,
                    **rec._building_details(),
                }
            )
            # "Create property and unit records" - the flow chart's words, and
            # until now only the first half happened. The list was reconciled
            # with the stated counts before Finance costed it, so what is
            # created here is what was costed and approved.
            # NS-010: with everything the list knows about them, and at the
            # rent the costing arrived at - "enter property details, unit
            # information and approved rental prices" is the next box on the
            # flow chart, and it was being done by hand from the same sheet.
            for line in rec.unit_line_ids:
                line.unit_id = self.env["c2p.unit"].create(line._unit_values(building))
            head_lease = self.env["c2p.head.lease"].create(
                {
                    "building_id": building.id,
                    "landlord_id": rec.landlord_id.id,
                    "date_start": rec.lease_start_date or fields.Date.context_today(rec),
                    "date_end": rec._agreement_end(rec.lease_start_date or fields.Date.context_today(rec)),
                    "cheque_count": rec.landlord_cheque_count or DEFAULT_LANDLORD_CHEQUES,
                    "grace_months": rec.grace_months,
                    "annual_amount": rec.proposed_annual_cost,
                    "security_deposit": rec.landlord_deposit_amount,
                    "company_id": rec.company_id.id,
                }
            )
            rec._set_state(
                "handover",
                building_id=building.id,
                head_lease_id=head_lease.id,
                verified_by_id=self.env.uid,
                verified_on=fields.Datetime.now(),
            )
            rec.message_post(
                body=self.env._(
                    "Converted to building %(building)s with %(units)s units and a draft head lease. "
                    "Still outstanding before it can be activated: %(blockers)s",
                    building=building.display_name,
                    units=len(rec.unit_line_ids),
                    blockers=head_lease.activation_blockers or self.env._("nothing"),
                )
            )

    AMENITY_FIELDS = ("has_gym", "has_pool", "has_parking")

    def _building_details(self):
        """Stage 3's answers, in the building's own fields.

        `c2p.building.amenities` is prose, "as the agreement describes them".
        The labels are read off the fields rather than typed again, so an
        amenity added to this record reaches the building without a second
        list to keep in step.
        """
        self.ensure_one()
        present = [self._fields[name].string for name in self.AMENITY_FIELDS if self[name]]
        details = {"amenities": ", ".join(present) or False}
        # Unfurnished is not written across: the building's field asks shell
        # or fitted, and nothing recorded here says which.
        if self.furnishing == "furnished":
            details["handover_condition"] = "furnished"
        return details

    def _unit_lists_differ(self):
        """Whether the building still holds exactly the units that were listed."""
        self.ensure_one()
        listed = sorted((line.name or "").strip().casefold() for line in self.unit_line_ids)
        held = sorted((unit.name or "").strip().casefold() for unit in self.building_id.sudo().unit_ids)
        return listed != held

    def _handover_outstanding(self):
        """NS-049. What still stands between this building and Handed Over.

        The one list both the button and the screen read: Complete Handover
        refuses with it and the Handover tab shows it, so the screen cannot
        promise a handover the button will refuse.
        """
        self.ensure_one()
        today = fields.Date.context_today(self)
        missing = []
        if not self.handover_date:
            missing.append(self.env._("Record the handover date."))
        elif self.handover_date > today:
            missing.append(self.env._("The handover date is in the future."))
        if not self.unit_inventory_confirmed:
            if self.building_id and self._unit_lists_differ():
                missing.append(
                    self.env._(
                        "The building's units no longer match the unit list. Reconcile them, then confirm the "
                        "unit inventory."
                    )
                )
            else:
                missing.append(self.env._("Confirm the unit inventory."))
        return missing

    handover_next_steps = fields.Text(
        compute="_compute_handover_next_steps",
        string="Still To Do",
        help="What is left before the building is handed over, and what the head lease still needs "
        "before it can be activated.",
    )

    @api.depends(
        "state",
        "handover_date",
        "unit_inventory_confirmed",
        "keys_received",
        "access_cards_received",
        "snag_ids.state",
        "head_lease_id.activation_blockers",
        "documents_outstanding",
    )
    def _compute_handover_next_steps(self):
        for rec in self:
            lines = []
            if rec.state == "with_admin" and rec.documents_outstanding:
                lines.append(self.env._("Before it can become a building, verify: %s.", rec.documents_outstanding))
            if rec.state == "handover":
                lines += rec._handover_outstanding()
                loose = [
                    rec._fields[name].string for name in ("keys_received", "access_cards_received") if not rec[name]
                ]
                if loose:
                    lines.append(self.env._("Not yet ticked (does not hold the handover): %s.", ", ".join(loose)))
                open_snags = len(rec.snag_ids.filtered(lambda snag: snag.state == "open"))
                if open_snags:
                    lines.append(self.env._("%s open snag(s). They do not hold the handover.", open_snags))
            if rec.state in ("handover", "handed_over") and rec.head_lease_id.sudo().activation_blockers:
                lines.append(
                    self.env._(
                        "The head lease cannot be activated until it has: %s.",
                        rec.head_lease_id.sudo().activation_blockers,
                    )
                )
            rec.handover_next_steps = "\n".join(f"- {line}" for line in lines) or False

    def action_confirm_unit_inventory(self):
        """Stage 7, "Unit Inventory Confirmation".

        Refuses if the building no longer holds the units that were listed.
        Somebody adding or deleting a unit between conversion and handover is
        exactly what this step exists to notice, and a tick that could be
        given over a different set of units would notice nothing.
        """
        self._require("handover")
        for rec in self:
            listed = rec.unit_line_ids
            held = rec.building_id.sudo().unit_ids
            if rec._unit_lists_differ():
                raise UserError(
                    self.env._(
                        "The units on %(building)s are no longer the units listed on %(name)s "
                        "(%(held)s on the building, %(listed)s listed). Reconcile them first.",
                        building=rec.building_id.display_name,
                        name=rec.display_name,
                        held=len(held),
                        listed=len(listed),
                    )
                )
        self.write(
            {
                "unit_inventory_confirmed": True,
                "unit_inventory_confirmed_by_id": self.env.uid,
                "unit_inventory_confirmed_on": fields.Datetime.now(),
            }
        )

    def action_complete_handover(self):
        """Stage 7 to "Building Handed Over - ready for property management operations".

        Needs a date and the inventory confirmation. It does **not** wait for
        the snag list to be empty: whether an open snag holds a handover up is
        the client's to say (OD-25), and until they do the open ones are named
        in the log and stay on the building.
        """
        self._require("handover")
        for rec in self:
            # NS-049. Everything that is missing, in one message. It used to
            # stop at the first, so a handover short of three things took three
            # attempts to find out - the client's point 9.
            missing = rec._handover_outstanding()
            if missing:
                raise UserError(
                    self.env._(
                        "%(name)s cannot be handed over yet:\n%(missing)s",
                        name=rec.display_name,
                        missing="\n".join(f"- {line}" for line in missing),
                    )
                )
        self._set_state("handed_over", handed_over_by_id=self.env.uid, handed_over_on=fields.Datetime.now())
        for rec in self:
            # The building has had a "Handed Over On" since before this record
            # existed. One date, written once, from the place it is decided.
            rec.building_id.sudo().handover_date = rec.handover_date
            open_snags = rec.snag_ids.filtered(lambda snag: snag.state == "open")
            rec.message_post(
                body=self.env._(
                    "Handed over on %(date)s. Keys: %(keys)s. Access cards: %(cards)s. Open snags: %(snags)s",
                    date=rec.handover_date,
                    keys=rec.keys_received,
                    cards=rec.access_cards_received,
                    snags=", ".join(open_snags.mapped("name")) or self.env._("none"),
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
