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
    # Everything from here down is named in the client's *other* documents and
    # absent from the costing workbook's EXPENSES sheet. The first eleven were
    # taken from that one sheet, on the reasoning that it is the costing; read
    # line by line beside the rest (23 December 2026), it is plainly a subset
    # of what a building costs them to run. Each line below says where it was
    # found. None is mandatory: a building is costed with whichever apply.
    #
    # Accounts workflow 1.2, "average maintenance", and 14, "Building AMC";
    # the fund-flow sheets carry it as a row of its own, "MAINTENANCE, AMC".
    # Head lease Art. 6 makes every repair bill up to AED 5,000 the head
    # tenant's, so this is not a cost that can be assumed away.
    ("maintenance", "Maintenance & AMC"),
    # Head lease Art. 17 names four mandatory contracts - fire fighting, lifts,
    # fire alarm, 24/7 DCD - and the workbook has a line for three of them.
    ("fire_alarm", "Fire Alarm Contract"),
    # Accounts workflow 9.2, "Wi-Fi and other utility expenses"; the fund-flow
    # row is "DEWA, TEL, WIFI" and its notes list Wi-Fi building by building.
    ("internet", "Wi-Fi & Telephone"),
    # A recurring line in the bank sheets, separate from DEWA.
    ("gas", "Gas"),
    # Head lease Art. 7 leaves "marketing ... to fill any vacant flats" with
    # the head tenant, and step 8 of the Building Finalization workflow is
    # "set up rental listings and advertisements". Art. 5 adds advertising
    # boards on the building, and there is a signage NOC template for them.
    ("marketing", "Advertising, Signage & Marketing"),
    # Art. 7 again: "legal and eviction management" is the head tenant's.
    ("legal", "Legal & Eviction"),
    # Building Finalization step 7, "complete Ejari registration", and the
    # government charges that come with holding a building.
    ("ejari_government", "Ejari & Government Fees"),
    # Head lease Art. 4: "reactive maintenance for central air conditioning
    # units ... whilst performing periodical maintenance" is the head
    # tenant's, on top of the AMCs. The bank sheets carry it as its own line.
    ("air_conditioning", "Air Conditioning Maintenance"),
    # The next three are contractors the client's own cheque register pays -
    # a pool service company, a parking-system company, a camera installer -
    # and the acquisition record already asks whether the building has a
    # pool and parking without anywhere to cost them. No gym line: the one
    # gym in their documents is a unit let to a tenant, not a cost.
    ("pool", "Swimming Pool Maintenance"),
    ("parking", "Parking System"),
    ("cctv", "CCTV & Security Systems"),
    # A furniture supplier is in the same register, and the management LOI
    # s.4 lists "furnishing, appliances" among what the market may require.
    ("furnishing", "Furniture & Appliances"),
    # Business Development's own costing note says "Include Flat DEWA", LOI
    # s.4 allows "DEWA-inclusive arrangements", and head lease Art. 4 leaves
    # with the head tenant every apartment bill a tenant walks away from. A
    # line apart from "DEWA", which is the common areas, because one category
    # may appear once per building and these are two different bills.
    ("dewa_units", "DEWA — Flats"),
    ("other", "Other"),
]

# The undated security cheque the head lease asks for: "5% of the annual
# rental value as a guarantee cheque", returnable (Head Lease Art. 18; the
# Landlord Rent workbook keeps a register of them, building by building). The
# client's figure and the default, not a constant - one landlord asking for
# something else should not need a developer.
DEFAULT_LANDLORD_DEPOSIT_PCT = 5.0

# Default target margin on cost, from the Unit Costing workbook, where asking
# rent is cost × 1.2 on every building sampled. A default, not a rule.
DEFAULT_TARGET_MARGIN_PCT = 20.0

# The client's own divisor for every part-period calculation: their rent rolls
# prorate as annual/365*days, written out as live formulas and once as a
# worked scratch sum in a corner of a sheet. Not 360, not the days in the
# actual year.
DAYS_PER_YEAR = 365.0

# The term the conversion to a head lease has always assumed. It is now also
# the default of the costing's "contract years", so the two cannot differ:
# one constant, read in both places.
DEFAULT_CONTRACT_YEARS = 3.0

SQM_PER_SQFT = 0.092903


def costing_term_months(contract_years, grace_months):
    """The term the workbook spreads a building's cost over.

    Contract years **plus** the rent-free months: a three-year lease with
    three months free is costed over 39 months, of which 36 are paid for. The
    workbook's sheets say so in their headings ("RENT AS PER SQF - 3.3 YEARS").
    """
    return (contract_years or 0.0) * 12.0 + (grace_months or 0.0)


def cost_for_term(
    annual_rent,
    contract_years,
    annual_expenses,
    grace_months=0.0,
    expense_months=0.0,
    rent_for_term=0.0,
    expense_adjustment=0.0,
):
    """What the building costs over the whole term: the top of every costing sheet.

    ``TOTAL RENT`` is the annual rent times the contract years - the rent-free
    months cost nothing, which is the point of them. ``EXPENSES`` run for the
    whole term including those months, because the watchman is paid whether or
    not the landlord is.

    Three figures on the sheets do not follow from the others, and each is an
    argument here and not a rule, because the client has not said which is the
    rule (see OD-29):

    - ``expense_months``: one sheet spreads the rent over 39 months and the
      expenses over 40;
    - ``rent_for_term``: a negotiated total typed over the calculated one;
    - ``expense_adjustment``: an amount added to, or taken off, the expenses.
    """
    return term_rent(annual_rent, contract_years, rent_for_term) + term_expenses(
        annual_expenses, contract_years, grace_months, expense_months, expense_adjustment
    )


def term_rent(annual_rent, contract_years, override=0.0):
    """Landlord rent for the whole term, on its own.

    The negotiated total where one was typed, otherwise the annual rent times
    the contract years. The rent-free months add no rent - that is the point of
    them - so grace does not enter here. Split out from ``cost_for_term`` so the
    costing screen can show rent and expenses side by side with the total they
    sum to, and no second formula to drift from it.
    """
    return override or (annual_rent or 0.0) * (contract_years or 0.0)


def term_expenses(annual_expenses, contract_years, grace_months=0.0, expense_months=0.0, adjustment=0.0):
    """Operating cost for the whole term, on its own.

    The rent-free months are included, because the building is run through them;
    the period is the ownership term (contract plus grace) unless a sheet counts
    a different number of months. The other half of ``cost_for_term``.
    """
    months = expense_months or costing_term_months(contract_years, grace_months)
    return (annual_expenses or 0.0) * months / 12.0 + (adjustment or 0.0)


def annualised(term_amount, term_months):
    """A term figure per year: divided by the term in years, grace included."""
    return term_amount / term_months * 12.0 if term_months else 0.0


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


def vacancy_loss(annual_rent, vacant_days):
    """Rent forgone while a unit stands empty, accrued to date.

    The client's vacancy register states this as a formula, so it is settled
    rather than inferred: annual rent / 365 * days. Their columns are
    Building, Unit, Amount, Expiry, Ageing, Vacancy Loss and Comments, and
    "Expiry" is the date the last tenancy ended — so the clock starts at lease
    expiry, not on the day somebody noticed the unit was empty.

    365 and not 360 or the days in the actual year, because the same /365 is
    written out across their rent rolls for every part-period calculation and
    once as a worked scratch sum. A leap year therefore accrues a day more
    than a year's rent; that is their convention, not an error to correct
    here.

    Returns 0.0 for a unit with no rent on record rather than guessing one.
    BR-018 already refuses to release a unit without a market rent, so a
    missing figure means a unit that was never lettable, and inventing a rent
    for it would invent a loss.
    """
    if not annual_rent or not vacant_days or vacant_days <= 0:
        return 0.0
    return annual_rent / DAYS_PER_YEAR * vacant_days


def expected_cash_gap(total_annual_cost, contracted_annual_rent):
    """What a building still needs in order to cover its own cost this year.

    BR-122 asks for this beside break-even, and the two answer different
    questions. Break-even is a percentage: how full the building has to be.
    This is the money, and it is the figure the client's fund-flow projection
    needs per building.

    Floored at zero, deliberately. A building that covers itself has no gap,
    and a negative gap in a column headed Gap would be summed with the real
    ones and net them off — so a portfolio with one building 200,000 short and
    another 200,000 ahead would report no gap at all, which is the opposite of
    what the reader needs. The surplus is already reported, with its sign, as
    `gross_margin`.
    """
    shortfall = (total_annual_cost or 0.0) - (contracted_annual_rent or 0.0)
    return shortfall if shortfall > 0.0 else 0.0


def grace_amortised_annual_cost(annual_amount, term_months, grace_months):
    """Landlord cost per year, with the rent-free months spread over the term.

    The client's management-contract list carries this as a column of its own,
    beside the contract amount, computed as::

        contract total / contract months * 12

    where "contract months" is the term **including** the rent-free months.
    Their divisors are 15, 26, 27, 39, 40, 40.5 and 41.5 — they are not
    rounded year counts, and the fractions are not noise.

    Worked through on invented round numbers, because BRD §9.2.4 and hard rule
    4 keep the source workbooks out of this public repository. Take a 1,200,000
    contract over a 40-month term with 10 of those months rent-free, so the
    money covers 30 months:

        cost per *paying* year  = 1,200,000 / 30 * 12 = 480,000
        cost per year of *term* = 1,200,000 / 40 * 12 = 360,000

    `annual_amount` holds the first. Break-even wants the second, because the
    building is held for 40 months and not 30. This function is the bridge::

        480,000 * 30 / 40 = 360,000

    The schedule shows the free months as gaps between cheques rather than a
    lump at the front, which is why the whole term and not the paying period
    is the divisor.

    This function takes the nominal annual amount rather than the contract
    total, because `annual_amount` is what the model stores and what the
    importer, the dashboard and the opportunity conversion all pass around.
    The two forms are the same arithmetic::

        annual * (term - grace) / term  ==  (annual * (term - grace) / 12) / term * 12
                                            \\________ contract total ________/

    Returns the nominal amount unchanged when the term is unknown, because a
    head lease with no dates has no term to amortise over and guessing one
    would put a quiet fiction on the screen Business Development reads.
    Returns 0.0 when the whole term is rent-free, which is a building held for
    nothing — rare, but it is what the arithmetic means.
    """
    if not term_months or term_months <= 0:
        return annual_amount or 0.0
    paying_months = term_months - (grace_months or 0.0)
    if paying_months <= 0:
        return 0.0
    return (annual_amount or 0.0) * paying_months / term_months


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

    # A SQL CHECK and not `@api.constrains`, because a Python constraint on
    # these two columns does not fire when **neither** is in the create
    # values - Odoo validates the fields it was handed - and "neither" is
    # precisely the case to catch. CI caught that: the first version asserted
    # a ValidationError that was never raised.
    _exactly_one_parent = models.Constraint(
        "CHECK ((building_id IS NULL) != (opportunity_id IS NULL))",
        "An operating cost belongs to one building or one acquisition, not both and not neither.",
    )

    @api.constrains("category", "building_id", "opportunity_id")
    def _check_the_category_appears_once(self):
        """One DEWA line per building, or every figure derived from the base
        double-counts DEWA.

        Not a SQL UNIQUE, which is what this was. Postgres treats NULLs as
        distinct, so `UNIQUE (category, building_id, opportunity_id)` happily
        accepts two rows of (dewa, 5, NULL): the constraint existed, the index
        existed, and it stopped nothing. CI caught that too.
        """
        for rec in self:
            # A domain term is three parts. The first version of this wrote
            # a two-tuple and Odoo 19 refused the whole domain:
            # "Domain() invalid item in domain: ('building_id', 168)".
            field = "building_id" if rec.building_id else "opportunity_id"
            domain = [("id", "!=", rec.id), ("category", "=", rec.category), (field, "=", rec[field].id)]
            if self.search_count(domain):
                raise ValidationError(
                    self.env._(
                        "%s is already on this cost base. Change the amount on the existing "
                        "line rather than adding a second - two lines would be counted twice.",
                        dict(COST_CATEGORIES).get(rec.category, rec.category),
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

    # `operating_cost_ids` is declared by each concrete model as a real
    # One2many on its own inverse column, not here as a computed one.
    # `@api.depends` cannot traverse a non-stored compute - "Cannot convert
    # c2p.building.operating_cost_ids to SQL because it is not stored" - which
    # is the same family as CLAUDE.md's warning that a non-stored compute
    # cannot appear in a search domain. CI said so on install.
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

    @api.depends("operating_cost_ids.annual_amount")
    def _compute_annual_operating_cost(self):
        for rec in self:
            rec.annual_operating_cost = sum(rec.operating_cost_ids.mapped("annual_amount"))

    def action_list_every_cost_line(self):
        """Put every category on the cost base at zero, so the page is a
        checklist to fill in rather than a dropdown to remember.

        The client's workbook is a fixed sheet: every line is on the page
        whether or not it has a figure, and a line left out is visibly blank.
        An add-a-line list loses that - a cost nobody thought to add looks
        exactly like a cost the building does not have. Lines already entered
        are left alone, a zero adds nothing to any total, and "Other" is not
        listed: an empty catch-all prompts nobody.
        """
        Line = self.env["c2p.operating.cost.line"]
        for rec in self:
            present = set(rec.operating_cost_ids.mapped("category"))
            parent = {rec.COST_LINE_FIELD: rec.id, "company_id": rec.company_id.id}
            Line.create(
                [
                    {"category": key, "annual_amount": 0.0, **parent}
                    for key, _label in COST_CATEGORIES
                    if key not in present and key != "other"
                ]
            )
        return True
