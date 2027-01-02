"""What is in the building, and what was wrong with it on the day it was handed over.

Two lists that hang off `c2p.property.opportunity`, both asked for by the
client's Business Development workflow (received 22 December 2026):

- Stage 3, "Unit List & Unit Sizes". Until now an opportunity carried two
  counts - so many apartments, so many shops - and nothing said which. The
  units were typed in for the first time after conversion, by somebody reading
  the same floor plan a second time.
- Stage 7, with the note written beside it by hand: "Also add snag list".

Neither is a second source of truth for anything. The unit list becomes the
`c2p.unit` records at conversion and is closed from then on; a snag is about a
building that already exists and points at it.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .operating_cost import SQM_PER_SQFT
from .unit import COMMERCIAL_UNIT_TYPES
from .unit import EARNING_STATES
from .unit import KITCHEN_TYPES
from .unit import UNIT_TYPES
from .unit import VIEW_FACINGS

SNAG_STATES = [
    ("open", "Open"),
    ("resolved", "Resolved"),
]

# Set by the two snag buttons. A convention for the audit trail, as on the
# opportunity itself: nothing privileged rests on it.
SNAG_MOVE_CONTEXT_KEY = "c2p_snag_state_recorded"


class C2pPropertyOpportunityUnit(models.Model):
    _name = "c2p.property.opportunity.unit"
    _description = "Unit Listed On A Property Opportunity"
    _order = "sequence, id"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="opportunity_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Unit No.", required=True)
    # The unit's own vocabulary, imported rather than repeated: the line turns
    # into a `c2p.unit` and a type that exists here and not there could not.
    unit_type = fields.Selection(UNIT_TYPES, default="1br", required=True)
    floor = fields.Char()
    area_sqft = fields.Float(string="Area (sq ft)")
    is_commercial = fields.Boolean(compute="_compute_is_commercial", store=True)
    note = fields.Char()

    @api.depends("unit_type")
    def _compute_is_commercial(self):
        for rec in self:
            rec.is_commercial = rec.unit_type in COMMERCIAL_UNIT_TYPES

    # ------------------------------------------------------------ NS-010
    # The rest of what the client's two unit sheets carry. "Details from
    # Atif" in the costing workbook has kitchen, bath, balcony and rent; the
    # Unit Details template has the size in both units and the DEWA premise
    # number. All of it used to be typed a second time on the unit.
    currency_id = fields.Many2one(related="opportunity_id.currency_id")
    # NS-047: typed in either unit. The client's points (Business Development 2
    # and 8) enter square metres; their older sheets carry square feet. Square
    # feet stays the stored fact and square metres writes through to it.
    area_sqm = fields.Float(
        compute="_compute_area_sqm", inverse="_inverse_area_sqm", string="Area (sq m)", digits=(16, 2)
    )
    kitchen = fields.Selection(KITCHEN_TYPES)
    bathrooms = fields.Integer()
    balconies = fields.Integer()
    view_facing = fields.Selection(VIEW_FACINGS, string="View")
    dewa_no = fields.Char(string="DEWA Premise No.")

    @api.depends("area_sqft")
    def _compute_area_sqm(self):
        for rec in self:
            rec.area_sqm = rec.area_sqft * SQM_PER_SQFT

    def _inverse_area_sqm(self):
        for rec in self:
            rec.area_sqft = rec.area_sqm / SQM_PER_SQFT

    # The costing sheet, one row per unit. Computed and not stored: every
    # figure follows from the record above it and from two typed cells, and a
    # stored copy would be a second sheet to keep in step with the first.
    typed_annual_cost = fields.Monetary(
        string="Annual Cost (typed)",
        help="Type a figure to cost this unit at it instead of by area - the workbook does this for shops "
        "and on some sheets for whole unit types. Empty costs the unit by its area.",
    )
    market_rent = fields.Monetary(
        string="Market Rent (annual)",
        help="What the unit is expected to fetch. Empty budgets the unit at its cost plus the target margin.",
    )
    rent_option_b = fields.Monetary(string="Proposed Rent B")
    rent_option_c = fields.Monetary(string="Proposed Rent C")
    cost_for_term = fields.Monetary(compute="_compute_costing", string="Cost For The Term")
    annual_cost = fields.Monetary(compute="_compute_costing")
    monthly_cost = fields.Monetary(compute="_compute_costing")
    asking_rent_annual = fields.Monetary(
        compute="_compute_costing", string="Asking Rent (annual)", help="Annual cost plus the target margin."
    )
    asking_rent_monthly = fields.Monetary(compute="_compute_costing", string="Asking Rent (monthly)")
    budget_rent = fields.Monetary(
        compute="_compute_costing",
        string="Budgeted Rent",
        help="The market rent where one is typed, otherwise the asking rent. What the building result is built on.",
    )
    budget_margin = fields.Monetary(compute="_compute_costing", string="Budgeted Margin")
    rent_less_vacant_discount = fields.Monetary(compute="_compute_costing", string="Rent Less Vacant Discount")
    rent_less_fixed = fields.Monetary(compute="_compute_costing", string="Rent Less Fixed Amount")

    @api.depends(
        "area_sqft",
        "typed_annual_cost",
        "market_rent",
        "opportunity_id.term_total_cost",
        "opportunity_id.listed_area_sqft",
        "opportunity_id.costing_term_months",
        "opportunity_id.target_margin_pct",
        "opportunity_id.vacant_discount_pct",
        "opportunity_id.fixed_rent_reduction",
    )
    def _compute_costing(self):
        """The workbook's row: area times the rate, over the term, plus a margin.

        ``unit cost for the term = sq ft x cost per sq ft``, then ``annual =
        term / term in years``, then ``monthly = annual / 12``, then ``asking =
        cost + margin``. A typed annual cost replaces the first two steps and
        nothing else.
        """
        for rec in self:
            opp = rec.opportunity_id
            years = opp.costing_term_months / 12.0
            if rec.typed_annual_cost:
                annual = rec.typed_annual_cost
                term = annual * years
            else:
                # From the two totals and not from `cost_per_sqft`, which is
                # the same quotient rounded to four places for the screen: on
                # a real building that rounding left the units a few fils
                # short of the building they add up to.
                rate = opp.term_total_cost / opp.listed_area_sqft if opp.listed_area_sqft else 0.0
                term = rec.area_sqft * rate
                annual = term / years if years else 0.0
            asking = annual * (1.0 + (opp.target_margin_pct or 0.0) / 100.0)
            budget = rec.market_rent or asking
            rec.cost_for_term = term
            rec.annual_cost = annual
            rec.monthly_cost = annual / 12.0
            rec.asking_rent_annual = asking
            rec.asking_rent_monthly = asking / 12.0
            rec.budget_rent = budget
            rec.budget_margin = budget - annual
            rec.rent_less_vacant_discount = budget * (1.0 - (opp.vacant_discount_pct or 0.0) / 100.0)
            rec.rent_less_fixed = budget - (opp.fixed_rent_reduction or 0.0)

    # Budget against actual, once the building is let. `unit_id` is written
    # once, by conversion, and is the only thing that ties a costed row to
    # the unit it became.
    unit_id = fields.Many2one("c2p.unit", string="Unit", readonly=True, copy=False, ondelete="set null")
    actual_state = fields.Selection(related="unit_id.state", string="Unit Status")
    actual_rent = fields.Monetary(
        compute="_compute_actual",
        compute_sudo=True,
        string="Actual Rent",
        help="The annual rent of the tenancy the unit is let on now. Nothing while it is empty.",
    )
    rent_variance = fields.Monetary(compute="_compute_actual", compute_sudo=True, string="Actual Less Budget")
    actual_margin = fields.Monetary(compute="_compute_actual", compute_sudo=True, string="Actual Margin")

    @api.depends("unit_id.state", "unit_id.current_lease_id.annual_rent", "budget_rent", "annual_cost")
    def _compute_actual(self):
        for rec in self:
            unit = rec.unit_id
            earning = bool(unit) and unit.state in EARNING_STATES
            rec.actual_rent = unit.current_lease_id.annual_rent if earning else 0.0
            rec.rent_variance = rec.actual_rent - rec.budget_rent if unit else 0.0
            rec.actual_margin = rec.actual_rent - rec.annual_cost if unit else 0.0

    def _unit_values(self, building):
        """What this row becomes on the building.

        The budgeted rent goes across as the unit's market rent: it is the
        price Finance costed and Senior Management approved, and BR-018 will
        not release a unit that has none.
        """
        self.ensure_one()
        return {
            "building_id": building.id,
            "name": self.name,
            "unit_type": self.unit_type,
            "floor": self.floor,
            "area_sqft": self.area_sqft,
            "kitchen": self.kitchen,
            "bathrooms": self.bathrooms,
            "balconies": self.balconies,
            "view_facing": self.view_facing,
            "dewa_no": self.dewa_no,
            "market_rent": self.budget_rent,
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name"):
                vals["name"] = vals["name"].strip()
        records = super().create(vals_list)
        records._refuse_once_the_units_exist()
        return records

    def write(self, vals):
        self._refuse_once_the_units_exist()
        return super().write(vals)

    def unlink(self):
        self._refuse_once_the_units_exist()
        return super().unlink()

    def _refuse_once_the_units_exist(self):
        """The list is how the units come to exist. After that it is history.

        Left editable, it would be a second unit register that agrees with the
        real one on the day of conversion and on no day after it.
        """
        for rec in self:
            if rec.opportunity_id.building_id:
                raise UserError(
                    self.env._(
                        "%(name)s has been converted and its units now exist on the building. "
                        "Change them there; this list records what was agreed before.",
                        name=rec.opportunity_id.display_name,
                    )
                )

    @api.constrains("name", "opportunity_id")
    def _check_unit_number_unique_as_written(self):
        """The same rule `c2p.unit` applies (BR-016), a stage earlier.

        Two lines that differ only in case would pass here and then fail the
        unit's own check in the middle of conversion, after the building had
        been created.
        """
        for rec in self.filtered("name"):
            key = rec.name.strip().casefold()
            twins = rec.opportunity_id.unit_line_ids.filtered(
                lambda line, k=key: (line.name or "").strip().casefold() == k
            )
            if len(twins) > 1:
                raise ValidationError(
                    self.env._(
                        "Unit %(unit)s is listed more than once on %(name)s.",
                        unit=rec.name,
                        name=rec.opportunity_id.display_name,
                    )
                )

    @api.constrains("area_sqft")
    def _check_area_is_not_negative(self):
        for rec in self:
            if rec.area_sqft < 0:
                raise ValidationError(self.env._("A unit's area cannot be negative."))

    @api.constrains("typed_annual_cost", "market_rent", "rent_option_b", "rent_option_c", "bathrooms", "balconies")
    def _check_figures_are_not_negative(self):
        """A negative cost would lower the building's cost and read as a saving."""
        for rec in self:
            figures = (
                rec.typed_annual_cost,
                rec.market_rent,
                rec.rent_option_b,
                rec.rent_option_c,
                rec.bathrooms,
                rec.balconies,
            )
            if any(value < 0 for value in figures):
                raise ValidationError(self.env._("Unit %s: costs, rents and counts cannot be negative.", rec.name))


class C2pHandoverSnag(models.Model):
    _name = "c2p.handover.snag"
    _description = "Snag Found At Building Handover"
    _inherit = ["mail.thread"]
    _order = "state, id"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="opportunity_id.company_id", store=True, index=True)
    building_id = fields.Many2one(related="opportunity_id.building_id", store=True, index=True)
    unit_id = fields.Many2one(
        "c2p.unit",
        string="Unit",
        domain="[('building_id', '=', building_id)]",
        help="Leave empty for something in the common areas or the building as a whole.",
    )
    name = fields.Char(string="What Is Wrong", required=True, tracking=True)
    location = fields.Char(string="Where", help="Lobby, roof, the kitchen of 204 - enough for somebody to find it.")
    state = fields.Selection(SNAG_STATES, default="open", required=True, tracking=True)
    raised_by_id = fields.Many2one("res.users", string="Raised By", readonly=True)
    raised_on = fields.Date(readonly=True)
    resolved_by_id = fields.Many2one("res.users", string="Resolved By", readonly=True, copy=False)
    resolved_on = fields.Date(readonly=True, copy=False)
    resolution_note = fields.Char(string="How It Was Put Right")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["state"] = "open"
            vals["raised_by_id"] = self.env.uid
            vals["raised_on"] = fields.Date.context_today(self)
        records = super().create(vals_list)
        for rec in records:
            if not rec.opportunity_id.building_id:
                raise UserError(
                    self.env._(
                        "A snag is something wrong with a building that has been handed to us. "
                        "%(name)s has not reached its handover yet.",
                        name=rec.opportunity_id.display_name,
                    )
                )
        return records

    def write(self, vals):
        if "state" in vals and not self.env.context.get(SNAG_MOVE_CONTEXT_KEY):
            raise UserError(self.env._("A snag is resolved or reopened with its buttons, which record who did it."))
        return super().write(vals)

    @api.constrains("unit_id", "opportunity_id")
    def _check_unit_is_in_this_building(self):
        for rec in self.filtered("unit_id"):
            if rec.unit_id.building_id != rec.building_id:
                raise ValidationError(
                    self.env._(
                        "Unit %(unit)s is not in %(building)s.",
                        unit=rec.unit_id.display_name,
                        building=rec.building_id.display_name,
                    )
                )

    def action_resolve(self):
        for rec in self:
            if rec.state != "open":
                raise UserError(self.env._("%s is already resolved.", rec.name))
        self.with_context(**{SNAG_MOVE_CONTEXT_KEY: True}).write(
            {"state": "resolved", "resolved_by_id": self.env.uid, "resolved_on": fields.Date.context_today(self)}
        )

    def action_reopen(self):
        for rec in self:
            if rec.state != "resolved":
                raise UserError(self.env._("%s is still open.", rec.name))
        self.with_context(**{SNAG_MOVE_CONTEXT_KEY: True}).write(
            {"state": "open", "resolved_by_id": False, "resolved_on": False}
        )
