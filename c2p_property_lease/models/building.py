from odoo import api
from odoo import fields
from odoo import models

from .operating_cost import breakeven_occupancy
from .operating_cost import expected_cash_gap
from .unit import COMMERCIAL_UNIT_TYPES
from .unit import EMPTY_STATES

# BR-019 / BRD §4.1.2. The three models the business runs, and the single field
# that decides whose money the tenant rent is.
#
# This module was built when the engagement was head-lease only, so margin,
# coverage and break-even occupancy were computed for every building without
# asking. Under the BRD that is wrong and quietly so: an owner-managed building
# has no head lease, so head_lease_cost is zero, and the old formula reported
# the landlord's entire tenant rent as this company's gross margin. BRD §6.1
# says the opposite in terms - owner funds are "not New Sinclair cash or rental
# income".
#
# Brokerage sits under Sinclair Real Estate Brokers L.L.C. and earns commission
# on transactions rather than rent on units, so a brokerage building carries no
# margin of its own here at all.
OPERATING_MODELS = [
    ("head_lease", "Head Lease"),
    ("owner_management", "Owner Management"),
    ("brokerage", "Brokerage"),
]


class C2pBuilding(models.Model):
    _name = "c2p.building"
    _description = "Building"
    _inherit = ["mail.thread", "image.mixin", "c2p.operating.cost.mixin"]

    # BR-122. Which column on c2p.operating.cost.line points back here.
    COST_LINE_FIELD = "building_id"

    operating_cost_ids = fields.One2many("c2p.operating.cost.line", "building_id", string="Operating Costs")
    _order = "name"
    _check_company_auto = True

    operating_model = fields.Selection(
        OPERATING_MODELS,
        required=True,
        default="head_lease",
        tracking=True,
        help="BRD §4.1.2. Decides how this building's money is treated: under Head Lease the "
        "tenant rent is this company's income, under Owner Management it is the landlord's.",
    )
    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, help="Short code used as the unit number prefix, e.g. MKH.")
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    owner_id = fields.Many2one(
        "res.partner", string="Landlord", required=True, tracking=True, domain="[('is_company','in',[True,False])]"
    )
    head_lease_ids = fields.One2many("c2p.head.lease", "building_id", string="Head Leases")
    head_lease_id = fields.Many2one(
        "c2p.head.lease",
        compute="_compute_head_lease",
        string="Current Head Lease",
        help="The underwriting agreement in force: what we owe the landlord this year.",
    )
    head_lease_cost = fields.Monetary(
        compute="_compute_head_lease",
        string="Landlord Cost Per Year",
        help="What the landlord's rent costs per year of the term, with the "
        "rent-free months spread across it — not the nominal annual amount, "
        "which ignores the grace and so overstates the cost of most of the "
        "portfolio. Zero outside Head Lease, where there is no spread to "
        "measure (BRD §6.1).",
    )
    managed_rent = fields.Monetary(
        compute="_compute_unit_stats",
        store=True,
        string="Rent Administered for the Owner",
        help="Gross tenant rent collected on the landlord's behalf. Owner funds, "
        "never this company's revenue (BRD §6.1).",
    )
    # NS-034. The owner statement, for an Owner Management building: what the
    # owner's rent came to, less what it cost to run the building and C2P's fee,
    # leaving what is remitted. Meaningful only under Owner Management - under a
    # head lease the tenant rent is this company's income, so managed_rent is
    # zero and so are these (BRD §6.1).
    management_fee_pct = fields.Float(
        string="Management Fee %",
        tracking=True,
        help="C2P's fee for managing the building, as a percentage of the rent administered for the owner. "
        "Owner Management only.",
    )
    management_fee = fields.Monetary(
        compute="_compute_owner_statement",
        store=True,
        string="Management Fee",
        help="The rent administered times the fee percentage. C2P's revenue for managing the building.",
    )
    net_to_owner = fields.Monetary(
        compute="_compute_owner_statement",
        store=True,
        string="Net Remitted To Owner",
        help="Rent administered, less the operating cost run on the building and the management fee.",
    )
    gross_margin = fields.Monetary(
        compute="_compute_head_lease",
        help="Contracted tenant rent less the head lease cost. This is ours to keep, "
        "and ours to lose when units stand empty.",
    )
    coverage_ratio = fields.Float(compute="_compute_head_lease", string="Coverage")
    breakeven_occupancy = fields.Float(compute="_compute_head_lease", string="Break-even Occupancy %")
    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Analytic Account",
        help="All rent, expenses and fees for this building are posted against this analytic account.",
    )
    street = fields.Char()
    city = fields.Char(default="Dubai")
    community = fields.Char()

    # BR-021 / BRD §4.1.1. The references a building is identified by in Dubai.
    # A head lease cannot be activated without them (BR-027), because a
    # building nobody can identify to the municipality is one whose tenancies
    # cannot be registered.
    plot_no = fields.Char(string="Plot No.", tracking=True)
    municipality_no = fields.Char(
        string="Municipality No.",
        tracking=True,
        help="The Dubai Municipality building number. Required before a head lease can be activated.",
    )
    makani_no = fields.Char(string="Makani No.")
    # NS-040. What the management-contract letter to the Land Department needs
    # beyond the fields above: the owner's DLD owner number and the period the
    # management contract runs. Plain inputs; blank until entered.
    dld_owner_no = fields.Char(string="Owner No. (DLD)", help="The owner's Dubai Land Department owner number.")
    management_start_date = fields.Date(string="Management Contract Start")
    management_end_date = fields.Date(string="Management Contract End")
    # NS-048. Client point, Leasing 5: each building has its own addendum to
    # the tenancy contract, and some have one for flats and one for shops. The
    # wording is the client's and differs by building, so it is kept on the
    # building and entered in the database, not written into a template.
    addendum_residential = fields.Html(
        string="Tenancy Addendum (Residential)",
        help="The additional conditions printed as the addendum to a residential tenancy in this building.",
    )
    addendum_commercial = fields.Html(
        string="Tenancy Addendum (Commercial)",
        help="The additional conditions printed as the addendum to a shop or office tenancy in this building. "
        "Left empty, the residential wording is used.",
    )
    handover_date = fields.Date(string="Handed Over On")
    handover_condition = fields.Selection(
        [
            ("shell", "Shell and core"),
            ("fitted", "Fitted"),
            ("furnished", "Furnished"),
        ],
        string="Handover Condition",
        help="What was handed over. Drives the move-in inspection template and "
        "what the landlord is responsible for making good.",
    )
    amenities = fields.Text(
        string="Amenities",
        help="Pool, gym, parking, security and so on, as the agreement describes them.",
    )

    # BR-016: what the head lease or the building declaration says this
    # building contains. Units are then reconciled against it, so an import
    # that silently drops rows is visible as a variance rather than as a
    # portfolio that looks complete and is not.
    declared_residential_units = fields.Integer(string="Declared Residential Units")
    declared_commercial_units = fields.Integer(string="Declared Commercial Units")
    declared_unit_count = fields.Integer(compute="_compute_declared", store=True, string="Declared Units")
    unit_variance = fields.Integer(
        compute="_compute_unit_stats",
        store=True,
        string="Variance",
        help="Units on record less units declared. Zero means the building reconciles.",
    )
    # The total alone is not a reconciliation: 20 residential and 4 commercial
    # declared, against 24 flats on record, balances on the total and is wrong
    # in a way that changes the VAT (BRD §6.4) and the rent each unit can earn.
    residential_unit_count = fields.Integer(compute="_compute_unit_stats", store=True)
    commercial_unit_count = fields.Integer(compute="_compute_unit_stats", store=True)
    residential_variance = fields.Integer(compute="_compute_unit_stats", store=True)
    commercial_variance = fields.Integer(compute="_compute_unit_stats", store=True)
    units_reconciled = fields.Boolean(
        compute="_compute_unit_stats",
        store=True,
        help="Residential and commercial units on record each match the declared counts.",
    )

    unit_ids = fields.One2many("c2p.unit", "building_id", string="Units")
    unit_count = fields.Integer(compute="_compute_unit_stats", store=True)
    occupied_count = fields.Integer(compute="_compute_unit_stats", store=True)
    vacant_count = fields.Integer(compute="_compute_unit_stats", store=True)
    occupancy_rate = fields.Float(string="Occupancy %", compute="_compute_unit_stats", store=True, aggregator="avg")
    contracted_rent = fields.Monetary(compute="_compute_unit_stats", store=True, string="Contracted Annual Rent")
    potential_rent = fields.Monetary(
        compute="_compute_unit_stats",
        store=True,
        string="Market Rent of All Units",
        help="What the building would earn fully let at market rates. The denominator for break-even occupancy.",
    )
    currency_id = fields.Many2one(related="company_id.currency_id")

    # --- BR-122: vacancy loss and expected cash gap ------------------------
    vacancy_loss = fields.Monetary(
        compute="_compute_unit_stats",
        store=True,
        string="Vacancy Loss To Date",
        help="Rent forgone on units standing empty since their last tenancy "
        "ended, at market rent / 365 x days. Ours only under a head lease: "
        "under Owner Management the empty unit is the landlord's loss, and "
        "reporting it here would report the landlord's money as ours (BRD §6.1).",
    )
    never_let_count = fields.Integer(
        compute="_compute_unit_stats",
        store=True,
        string="Empty, Never Let",
        help="Units standing empty with no tenancy ever ended, so no expiry to "
        "age a loss from. Not in Vacancy Loss To Date, and shown here so that "
        "a newly acquired building does not read as costing nothing (OD-20).",
    )
    expected_cash_gap = fields.Monetary(
        compute="_compute_head_lease",
        string="Expected Cash Gap",
        help="What the building still needs, beyond its contracted rent, to "
        "cover its own annual cost. Zero when it covers itself: the surplus is "
        "Gross Margin, with its sign.",
    )

    _code_uniq = models.Constraint(
        "UNIQUE (code, company_id)",
        "The building code must be unique.",
    )

    @api.depends(
        "head_lease_ids.state",
        "head_lease_ids.annualised_cost",
        "head_lease_ids.date_end",
        "contracted_rent",
        "potential_rent",
        "operating_model",
        "annual_operating_cost",
    )
    def _compute_head_lease(self):
        """Underwriting figures, and only where underwriting is what is happening.

        Margin, coverage and break-even answer one question: is the rent we
        collect covering the rent we owe the landlord? That question only
        exists under a head lease. Under Owner Management the landlord keeps
        the tenancy income and this company earns a fee, so there is no spread
        to measure - and reporting one would be reporting the landlord's money
        as ours. Under Brokerage there are no units let at all.

        So the three figures are zero outside Head Lease, rather than computed
        from a missing head lease and quietly coming out as the whole rent.
        """
        HeadLease = self.env["c2p.head.lease"]
        for rec in self:
            if rec.operating_model != "head_lease":
                rec.head_lease_id = False
                rec.head_lease_cost = 0.0
                rec.gross_margin = 0.0
                rec.coverage_ratio = 0.0
                rec.breakeven_occupancy = 0.0
                rec.expected_cash_gap = 0.0
                continue
            lease = HeadLease.search(
                [("building_id", "=", rec.id), ("state", "=", "active")],
                order="date_end desc",
                limit=1,
            )
            rec.head_lease_id = lease
            # `annualised_cost` and not `annual_amount`: the grace months are
            # spread over the term, which is how the client's contract list
            # states the landlord cost and how the cheque schedule pays it.
            rec.head_lease_cost = lease.annualised_cost
            # BR-122. Total cost is the landlord's rent *plus* what it costs to
            # run the building - DEWA, cleaning, the watchman, insurance, the
            # AMCs. Break-even on landlord rent alone understates the occupancy
            # the building needs, which is the optimistic direction to be wrong
            # in. The formula is in operating_cost.py because this was one of
            # three copies of it.
            total_cost = lease.annualised_cost + rec.annual_operating_cost
            rec.gross_margin = rec.contracted_rent - total_cost
            rec.coverage_ratio = rec.contracted_rent / total_cost if total_cost else 0.0
            rec.breakeven_occupancy = breakeven_occupancy(total_cost, rec.potential_rent)
            rec.expected_cash_gap = expected_cash_gap(total_cost, rec.contracted_rent)

    @api.depends("declared_residential_units", "declared_commercial_units")
    def _compute_declared(self):
        for rec in self:
            rec.declared_unit_count = rec.declared_residential_units + rec.declared_commercial_units

    @api.depends(
        "unit_ids.state",
        "unit_ids.current_lease_id.annual_rent",
        "unit_ids.market_rent",
        "unit_ids.unit_type",
        "unit_ids.vacancy_loss",
        "unit_ids.vacancy_basis",
        "declared_unit_count",
        "declared_residential_units",
        "declared_commercial_units",
        "operating_model",
    )
    def _compute_unit_stats(self):
        for rec in self:
            units = rec.unit_ids
            rec.unit_count = len(units)
            # A building with nothing declared is not "reconciled" - it has
            # nothing to reconcile against. Reporting it as balanced would
            # hide exactly the buildings nobody has filled in yet.
            rec.unit_variance = rec.unit_count - rec.declared_unit_count
            rec.commercial_unit_count = len(units.filtered(lambda u: u.unit_type in COMMERCIAL_UNIT_TYPES))
            rec.residential_unit_count = rec.unit_count - rec.commercial_unit_count
            rec.residential_variance = rec.residential_unit_count - rec.declared_residential_units
            rec.commercial_variance = rec.commercial_unit_count - rec.declared_commercial_units
            rec.units_reconciled = (
                bool(rec.declared_unit_count) and not rec.residential_variance and not rec.commercial_variance
            )
            rec.occupied_count = len(units.filtered(lambda u: u.state == "occupied"))
            rec.vacant_count = len(units.filtered(lambda u: u.state in EMPTY_STATES))
            rec.occupancy_rate = (rec.occupied_count / rec.unit_count * 100.0) if rec.unit_count else 0.0
            let_rent = sum(units.mapped("current_lease_id.annual_rent"))
            # BRD §6.1: the same number means two different things depending on
            # the operating model, so it is carried in two fields rather than
            # one. Under a head lease the tenant rent is this company's income.
            # Under Owner Management it is the landlord's, administered by this
            # company, and must never reach a revenue or margin figure.
            own = rec.operating_model == "head_lease"
            rec.contracted_rent = let_rent if own else 0.0
            rec.managed_rent = 0.0 if own else let_rent
            rec.potential_rent = sum(units.mapped("market_rent"))
            # BR-122. The same split as the rent above, for the same reason.
            rec.vacancy_loss = sum(units.mapped("vacancy_loss")) if own else 0.0
            rec.never_let_count = len(units.filtered(lambda u: u.vacancy_basis == "never_let"))

    @api.depends("managed_rent", "annual_operating_cost", "management_fee_pct", "operating_model")
    def _compute_owner_statement(self):
        """NS-034. The owner statement's two figures, from the one rent number
        the unit stats already carry. Confined to Owner Management: under a head
        lease the rent is this company's, so remitting it to the owner is not
        what happens, and both stay zero rather than reporting a negative
        remittance built from operating cost alone."""
        for rec in self:
            if rec.operating_model == "owner_management":
                rec.management_fee = rec.managed_rent * (rec.management_fee_pct or 0.0) / 100.0
                rec.net_to_owner = rec.managed_rent - rec.annual_operating_cost - rec.management_fee
            else:
                rec.management_fee = 0.0
                rec.net_to_owner = 0.0

    def _rent_is_collected_for_owner(self):
        """Whether tenants' rent here is the landlord's money, not ours.

        Under Owner Management always; under a head lease when the agreement
        in force says rent is collected in the landlord's name (BR-022). The
        cheque's payee and the rent invoice both ask this, so they cannot
        disagree about whose income it is.
        """
        if self.operating_model == "owner_management":
            return True
        active = self.head_lease_ids.filtered(lambda h: h.state == "active")[:1]
        return self.operating_model == "head_lease" and active.collection_party == "owner"

    def action_view_units(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": "c2p.unit",
            "view_mode": "kanban,list,form",
            "domain": [("building_id", "=", self.id)],
            "context": {"default_building_id": self.id},
        }
