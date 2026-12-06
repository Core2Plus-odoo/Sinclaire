"""BR-122: the operating-cost base, and the one place break-even is computed.

The client's Unit Costing workbook does not compute break-even from landlord
rent. It computes it from **total cost** — landlord rent for the term plus the
building's operating expenses for the term — and the Accounts Department
workflow §1.1–1.2 says so in words:

    1.1 Calculate the unit cost based on the annual rent payable to the
        landlord, considering any rent-free period.
    1.2 Include average maintenance, DEWA, utilities and other operating
        expenses to determine the total unit cost.

BR-122 asked for the same thing — "landlord cost … operating costs, vacancy
loss, gross margin, coverage, break-even occupancy" — and the cost side was
never built. Three models each carried their own copy of the landlord-rent-only
formula: `c2p.building`, `c2p.head.lease` and `c2p.property.opportunity`. All
three understated the occupancy a building needs, in the optimistic direction,
on the screens the business uses to decide whether to take a building.

So the formula lives here once and the three callers call it. Three copies of
an arithmetic rule that must agree, with nothing asserting that they do, is the
defect CLAUDE.md names; fixing the arithmetic in three places and leaving three
places would have been the ninth instance rather than a fix.

## What is deliberately not decided here

The workbook prices units at **cost × 1.2**. That 20% is the client's figure
and it is the default below, but whether it is fixed or varies by building is
an open question back to them, so it is a field and not a constant.

The workbook also derives "average" maintenance, DEWA and utilities without
saying averaged over what. That is why this is a table the client maintains
per building rather than a formula: whatever they put in a line is the average
they meant.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import ValidationError

# The expense lines the client's own costing workbook carries, in its order.
# `sourcing_commission` is the one nobody would have guessed: the commission
# paid to the Business Development agent who found the building sits inside
# the building's cost base, and the Prepaid workbook amortises it monthly over
# the contract term.
COST_CATEGORIES = [
    ("dewa", "DEWA"),
    ("cleaning", "Cleaning"),
    ("salary", "Salary — Watchman"),
    ("insurance", "Insurance"),
    ("waste", "Waste Collection"),
    ("lift", "Lift Maintenance"),
    ("fire_safety", "Fire Safety"),
    ("dcd", "DCD 24×7"),
    ("pest_control", "Pest Control"),
    ("general", "General Expenses"),
    ("sourcing_commission", "Sourcing Commission"),
    ("other", "Other"),
]

# Default target margin on cost, from the Unit Costing workbook, where asking
# rent is cost × 1.2 on every building sampled. A default, not a rule.
DEFAULT_TARGET_MARGIN_PCT = 20.0


def breakeven_occupancy(total_annual_cost, potential_annual_rent):
    """Share of a fully-let building's rent needed to cover what it costs.

    One definition, three callers. `total_annual_cost` is landlord rent **plus**
    operating cost; passing landlord rent alone is the defect this function
    exists to stop being written a fourth time.

    Returns 0.0 when there is no potential rent, because a building with no
    lettable value has no occupancy that would cover it and reporting 100%
    would read as "nearly fine".
    """
    if not potential_annual_rent:
        return 0.0
    return total_annual_cost / potential_annual_rent * 100.0


def suggested_annual_rent(total_annual_cost, margin_pct):
    """The workbook's pricing rule: cost plus a target margin."""
    return total_annual_cost * (1.0 + (margin_pct or 0.0) / 100.0)


class OperatingCostLine(models.Model):
    """One annual operating expense of a building, or of one being considered."""

    _name = "c2p.operating.cost.line"
    _description = "Building Operating Cost"
    _order = "building_id, opportunity_id, category"

    category = fields.Selection(COST_CATEGORIES, required=True, default="dewa")
    annual_amount = fields.Monetary(required=True)
    note = fields.Char(help="Where the figure comes from — a quote, an AMC, last year's actual.")

    building_id = fields.Many2one("c2p.building", ondelete="cascade", index="btree_not_null")
    opportunity_id = fields.Many2one("c2p.property.opportunity", ondelete="cascade", index="btree_not_null")

    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")

    _one_line_per_category = models.Constraint(
        "UNIQUE (category, building_id, opportunity_id)",
        "That cost category is already on this building's base.",
    )

    @api.constrains("building_id", "opportunity_id")
    def _check_it_hangs_off_exactly_one_record(self):
        for rec in self:
            if bool(rec.building_id) == bool(rec.opportunity_id):
                raise ValidationError(
                    self.env._(
                        "An operating cost belongs to one building or one acquisition, not both and not neither."
                    )
                )

    @api.constrains("annual_amount")
    def _check_the_amount_is_not_negative(self):
        """A negative cost line would reduce break-even and read as a saving."""
        for rec in self:
            if rec.annual_amount < 0:
                raise ValidationError(self.env._("An operating cost cannot be negative."))


class OperatingCostMixin(models.AbstractModel):
    """The cost base and the figures derived from it.

    Shared so `c2p.building` and `c2p.property.opportunity` cannot drift about
    what "total annual cost" means.
    """

    _name = "c2p.operating.cost.mixin"
    _description = "Operating Cost Base"

    # Each concrete model names the column pointing back at it.
    COST_LINE_FIELD = None

    # A Monetary field needs a currency field on the model that declares it,
    # and an abstract model has none to inherit - the registry check says so
    # on install, which is how CI caught this. Both concrete models declare
    # exactly these two already and their definitions win; this pair is here
    # so the mixin is self-consistent for the next model that uses it.
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")

    operating_cost_ids = fields.One2many(
        "c2p.operating.cost.line",
        compute="_compute_operating_cost_ids",
        inverse="_inverse_operating_cost_ids",
        string="Operating Costs",
    )
    annual_operating_cost = fields.Monetary(
        compute="_compute_annual_operating_cost",
        store=True,
        help="Maintenance, DEWA, utilities, insurance and the rest, per year. "
        "The half of the cost base that break-even used to ignore.",
    )
    target_margin_pct = fields.Float(
        string="Target Margin %",
        default=DEFAULT_TARGET_MARGIN_PCT,
        help="Applied to total cost to suggest an asking rent. The client's "
        "costing workbook uses 20% throughout; whether it varies by building "
        "is an open question, so it is a field.",
    )

    def _cost_line_field(self):
        return self.COST_LINE_FIELD

    def _compute_operating_cost_ids(self):
        Line = self.env["c2p.operating.cost.line"]
        field = self._cost_line_field()
        for rec in self:
            rec.operating_cost_ids = Line.search([(field, "=", rec.id)]) if rec.id else Line

    def _inverse_operating_cost_ids(self):
        field = self._cost_line_field()
        for rec in self:
            rec.operating_cost_ids.write({field: rec.id})

    @api.depends("operating_cost_ids.annual_amount")
    def _compute_annual_operating_cost(self):
        for rec in self:
            rec.annual_operating_cost = sum(rec.operating_cost_ids.mapped("annual_amount"))
