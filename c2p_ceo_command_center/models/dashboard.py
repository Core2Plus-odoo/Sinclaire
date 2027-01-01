from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.addons.c2p_property_lease.models.lease import LIVE_STATES
from odoo.addons.c2p_property_lease.models.operating_cost import breakeven_occupancy
from odoo.addons.c2p_property_lease.models.unit import EMPTY_STATES

# A lease inside this window is close enough to expiry to need a decision.
RENEWAL_HORIZON_DAYS = 90


class CeoDashboard(models.TransientModel):
    _name = "c2p.ceo.dashboard"
    _description = "CEO Command Center"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_from = fields.Date(
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(month=1, day=1),
        help="Year-to-date figures are measured from here.",
    )
    date_to = fields.Date(required=True, default=fields.Date.context_today)

    # ---------------------------------------------------------------- portfolio
    building_count = fields.Integer(compute="_compute_portfolio")
    unit_count = fields.Integer(compute="_compute_portfolio")
    occupied_count = fields.Integer(compute="_compute_portfolio")
    vacant_count = fields.Integer(compute="_compute_portfolio")
    occupancy_rate = fields.Float(compute="_compute_portfolio", string="Occupancy %")
    contracted_rent = fields.Monetary(compute="_compute_portfolio")
    vacant_market_rent = fields.Monetary(
        compute="_compute_portfolio",
        string="Revenue Foregone",
        help="Annual market rent of the units standing empty - what vacancy costs per year.",
    )
    avg_rent_per_unit = fields.Monetary(compute="_compute_portfolio", string="Average Rent")
    avg_rent_per_sqft = fields.Float(
        compute="_compute_portfolio",
        string="Rent per sq ft",
        help="Contracted annual rent divided by the leased area.",
    )

    # ---------------------------------------------------------------- leases
    active_lease_count = fields.Integer(compute="_compute_leases")
    expiring_lease_count = fields.Integer(compute="_compute_leases", string="Expiring in 90 Days")
    expiring_rent = fields.Monetary(
        compute="_compute_leases",
        string="Rent at Risk",
        help="Annual rent on leases expiring within the renewal horizon.",
    )
    expiring_30 = fields.Integer(compute="_compute_leases", string="Within 30 Days")
    expiring_60 = fields.Integer(compute="_compute_leases", string="31-60 Days")
    expiring_90 = fields.Integer(compute="_compute_leases", string="61-90 Days")
    lease_at_risk_rate = fields.Float(
        compute="_compute_leases",
        string="Portfolio at Risk %",
        help="Share of active leases expiring inside the renewal horizon.",
    )

    # ---------------------------------------------------------------- cheques
    pdc_expected_amount = fields.Monetary(
        compute="_compute_cheques",
        string="Cheques Expected",
        help="Instruments the agreed schedule says are coming but which have not "
        "been received. Never counted as cash or as cover.",
    )
    pdc_expected_count = fields.Integer(compute="_compute_cheques")
    pdc_held_amount = fields.Monetary(compute="_compute_cheques", string="Cheques in Hand")
    pdc_held_count = fields.Integer(compute="_compute_cheques")
    pdc_bounced_amount = fields.Monetary(compute="_compute_cheques", string="Bounced")
    pdc_bounced_count = fields.Integer(compute="_compute_cheques")
    pdc_deposited_amount = fields.Monetary(compute="_compute_cheques", string="Deposited")
    pdc_deposited_count = fields.Integer(compute="_compute_cheques")
    pdc_cleared_amount = fields.Monetary(compute="_compute_cheques", string="Cleared")
    pdc_cleared_count = fields.Integer(compute="_compute_cheques")
    pdc_ever_bounced_count = fields.Integer(
        compute="_compute_cheques",
        string="Ever Bounced",
        help="Instruments returned unpaid at least once, including those since replaced.",
    )
    bounce_rate = fields.Float(
        compute="_compute_cheques",
        string="Bounce Rate %",
        help="Instruments that were returned unpaid at least once, as a share of "
        "those that reached a conclusion. Cheques still in hand or merely "
        "expected are not counted, and replacing a bounced cheque does not "
        "remove it from the numerator.",
    )

    # ---------------------------------------------------------------- income
    rent_invoiced = fields.Monetary(
        compute="_compute_income",
        help="Posted customer invoices in the period. Invoiced, not collected - "
        "a cheque that later bounces does not reduce this.",
    )
    head_lease_cost = fields.Monetary(
        compute="_compute_underwriting",
        string="Committed to Landlords",
        help="Annual cost of active head leases, with each lease's rent-free "
        "months spread over its term. Payable whether or not the units are let.",
    )
    # The three help texts below described the old rule - landlord rent alone
    # - until 19.0.1.2.8, two releases after the arithmetic beneath them
    # changed. A help text is the figure's definition on screen, so one that
    # disagrees with the computation is the same defect as a fourth copy of
    # the formula, only in prose.
    gross_margin = fields.Monetary(
        compute="_compute_underwriting",
        help="Contracted tenant rent less total cost: landlord cost plus the buildings' operating costs.",
    )
    margin_pct = fields.Float(compute="_compute_underwriting", string="Margin %")
    coverage_ratio = fields.Float(
        compute="_compute_underwriting",
        string="Coverage",
        help="Contracted rent divided by total cost - landlord cost plus "
        "operating costs. Below 1.0 the portfolio is not covering its cost.",
    )
    breakeven_occupancy = fields.Float(compute="_compute_underwriting", string="Break-even Occupancy %")
    buildings_below_cost = fields.Integer(
        compute="_compute_underwriting",
        string="Buildings Below Cost",
        help="Active head leases where contracted rent does not cover the building's total cost.",
    )
    # --- BR-122 ---
    vacancy_loss = fields.Monetary(
        compute="_compute_underwriting",
        string="Vacancy Loss To Date",
        help="Rent forgone on head-leased units standing empty since their last "
        "tenancy ended. Excludes units never let; see Empty, Never Let.",
    )
    never_let_count = fields.Integer(
        compute="_compute_underwriting",
        string="Empty, Never Let",
        help="Empty units with no tenancy ever ended, so no expiry to age a "
        "loss from. Shown so a new building's unlet stock is not mistaken for "
        "costing nothing.",
    )
    expected_cash_gap = fields.Monetary(
        compute="_compute_underwriting",
        string="Expected Cash Gap",
        help="The sum of each building's shortfall against its own cost. Not "
        "the portfolio's cost less its rent: that would let a building in "
        "surplus cancel out one in deficit, and hide the deficit.",
    )

    # --- landlord side of the cheque book ---
    landlord_due_30 = fields.Monetary(compute="_compute_landlord_cheques", string="Due in 30 Days")
    landlord_due_90 = fields.Monetary(compute="_compute_landlord_cheques", string="Due in 90 Days")
    landlord_outstanding = fields.Monetary(compute="_compute_landlord_cheques", string="Issued, Not Cleared")
    landlord_bounced_count = fields.Integer(compute="_compute_landlord_cheques", string="Our Cheques Bounced")

    # --- can we meet them? ---
    tenant_inflow_90 = fields.Monetary(compute="_compute_cash", string="Tenant Cheques In")
    net_position_90 = fields.Monetary(
        compute="_compute_cash",
        string="Net 90-Day Position",
        help="Tenant cheques maturing in the next 90 days less landlord cheques "
        "falling due in the same window. Negative means the gap needs funding.",
    )
    facility_limit = fields.Monetary(compute="_compute_cash", string="Facility Limit")
    facility_available = fields.Monetary(compute="_compute_cash", string="Headroom")
    facility_utilisation = fields.Float(compute="_compute_cash", string="Facilities Used %")
    funding_gap = fields.Monetary(
        compute="_compute_cash",
        help="Shortfall left after available banking facilities are applied. Anything above zero needs a decision.",
    )
    overdue_receivable = fields.Monetary(compute="_compute_income", string="Overdue")

    # ------------------------------------------------------------------ helpers
    def _company_domain(self):
        return [("company_id", "in", [False, self.company_id.id])]

    @staticmethod
    def _sum(groups):
        """First aggregate of a groupby-less _read_group, or zero."""
        return groups[0][0] or 0.0 if groups else 0.0

    # ----------------------------------------------------------------- computes
    @api.depends("company_id")
    def _compute_portfolio(self):
        Unit = self.env["c2p.unit"]
        Building = self.env["c2p.building"]
        Lease = self.env["c2p.lease"]
        for rec in self:
            domain = rec._company_domain()
            rec.building_count = Building.search_count(domain)
            # One grouped query for the whole state breakdown rather than a
            # search_count per state.
            by_state = dict(Unit._read_group(domain, ["state"], ["__count"]))
            rec.unit_count = sum(by_state.values())
            rec.occupied_count = by_state.get("occupied", 0)
            rec.vacant_count = sum(by_state.get(st, 0) for st in EMPTY_STATES)
            rec.occupancy_rate = rec.occupied_count / rec.unit_count * 100.0 if rec.unit_count else 0.0

            # BRD §6.1. Revenue is the buildings' own contracted rent, which is
            # already zero off Head Lease at source: an owner-managed building's
            # tenant rent is the landlord's, administered by this company, and
            # must never reach a revenue or margin figure. Summing the building
            # figure keeps one definition of what counts as this company's rent -
            # re-summing every active lease here also counted the rent this
            # company only administers, which is the defect this fixes.
            rec.contracted_rent = rec.currency_id.round(
                rec._sum(Building._read_group(domain, [], ["contracted_rent:sum"]))
            )
            # The average is per revenue-generating (head-leased) unit, to match
            # the numerator; an owner-managed tenancy is administered, not ours.
            revenue_leases = [
                *domain,
                ("state", "=", "active"),
                ("building_id.operating_model", "=", "head_lease"),
            ]
            lease_count = Lease.search_count(revenue_leases)
            rec.avg_rent_per_unit = rec.currency_id.round(rec.contracted_rent / lease_count if lease_count else 0.0)

            # What the empty units would earn at market rate.
            rec.vacant_market_rent = rec.currency_id.round(
                rec._sum(Unit._read_group([*domain, ("state", "in", EMPTY_STATES)], [], ["market_rent:sum"]))
            )

            # Area of the revenue-generating (head-leased) let units, to match
            # the rent in the numerator (BRD §6.1).
            leased_area = rec._sum(
                Unit._read_group(
                    [*domain, ("state", "=", "occupied"), ("building_id.operating_model", "=", "head_lease")],
                    [],
                    ["area_sqft:sum"],
                )
            )
            rec.avg_rent_per_sqft = rec.contracted_rent / leased_area if leased_area else 0.0

    @api.depends("company_id")
    def _compute_leases(self):
        Lease = self.env["c2p.lease"]
        today = fields.Date.context_today(self)
        for rec in self:
            domain = rec._company_domain()
            rec.active_lease_count = Lease.search_count([*domain, ("state", "=", "active")])

            def window(start_day, end_day, head_lease_only=False, _dom=domain, _today=today):
                # The count is every expiring tenancy this company manages; the
                # rent at risk is only the rent that is ours to lose - head-leased,
                # not the rent administered for an owner (BRD §6.1) - so the money
                # figure passes head_lease_only.
                operating = [("building_id.operating_model", "=", "head_lease")] if head_lease_only else []
                return Lease._read_group(
                    [
                        *_dom,
                        ("state", "in", LIVE_STATES),
                        ("date_end", ">=", _today + relativedelta(days=start_day)),
                        ("date_end", "<=", _today + relativedelta(days=end_day)),
                        *operating,
                    ],
                    [],
                    ["__count", "annual_rent:sum"],
                )

            for field_name, (start, end) in (
                ("expiring_30", (0, 30)),
                ("expiring_60", (31, 60)),
                ("expiring_90", (61, 90)),
            ):
                bucket = window(start, end)
                rec[field_name] = bucket[0][0] if bucket else 0

            groups = window(0, RENEWAL_HORIZON_DAYS)
            rec.expiring_lease_count = groups[0][0] if groups else 0
            at_risk = window(0, RENEWAL_HORIZON_DAYS, head_lease_only=True)
            rec.expiring_rent = rec.currency_id.round((at_risk[0][1] or 0.0) if at_risk else 0.0)
            rec.lease_at_risk_rate = (
                rec.expiring_lease_count / rec.active_lease_count * 100.0 if rec.active_lease_count else 0.0
            )

    @api.depends("company_id")
    def _compute_cheques(self):
        Payment = self.env["account.payment"]
        for rec in self:
            # Tenants' cheques only. Without the third term the rent this company
            # pays its landlords was added to the rent it had received.
            base = [
                ("company_id", "=", rec.company_id.id),
                ("is_pdc", "=", True),
                ("is_landlord_cheque", "=", False),
            ]
            # One grouped query covers every cheque state.
            by_state = {
                state: (count, amount or 0.0)
                for state, count, amount in Payment._read_group(base, ["pdc_state"], ["__count", "amount:sum"])
            }

            def bucket(state, _by=by_state):
                return _by.get(state, (0, 0.0))

            for state, amount_field, count_field in (
                ("expected", "pdc_expected_amount", "pdc_expected_count"),
                ("held", "pdc_held_amount", "pdc_held_count"),
                ("deposited", "pdc_deposited_amount", "pdc_deposited_count"),
                ("cleared", "pdc_cleared_amount", "pdc_cleared_count"),
                ("bounced", "pdc_bounced_amount", "pdc_bounced_count"),
            ):
                count, amount = bucket(state)
                rec[count_field] = count
                rec[amount_field] = rec.currency_id.round(amount)

            # Only instruments that reached a conclusion belong in the ratio;
            # counting those still in hand, or merely expected, would flatter it.
            #
            # The numerator is "ever bounced", not "currently Bounced". A
            # replacement is a recovery, not a retraction: if replacing a
            # returned cheque moved it out of the numerator, working through the
            # bounces would walk this figure down to zero while the tenant's
            # payment behaviour stayed exactly as bad.
            rec.pdc_ever_bounced_count = Payment.search_count([*base, ("has_bounced", "=", True)])
            rec.bounce_rate = Payment._c2p_bounce_rate(rec.pdc_ever_bounced_count, rec.pdc_cleared_count)

    @api.depends("company_id", "date_from", "date_to")
    def _compute_income(self):
        Line = self.env["account.move.line"]
        today = fields.Date.context_today(self)
        for rec in self:
            period = [
                ("company_id", "=", rec.company_id.id),
                ("parent_state", "=", "posted"),
                ("date", ">=", rec.date_from),
                ("date", "<=", rec.date_to),
                ("move_id.move_type", "=", "out_invoice"),
                # A deposit is owed back to the tenant. It is not rent.
                ("move_id.c2p_is_deposit", "=", False),
                ("display_type", "=", "product"),
            ]
            rec.rent_invoiced = rec.currency_id.round(rec._sum(Line._read_group(period, [], ["price_subtotal:sum"])))
            rec.overdue_receivable = rec.currency_id.round(
                rec._sum(
                    Line._read_group(
                        [
                            ("company_id", "=", rec.company_id.id),
                            ("parent_state", "=", "posted"),
                            ("account_id.account_type", "=", "asset_receivable"),
                            ("full_reconcile_id", "=", False),
                            ("date_maturity", "<", today),
                        ],
                        [],
                        ["amount_residual:sum"],
                    )
                )
            )

    @api.depends("company_id")
    def _compute_underwriting(self):
        HeadLease = self.env["c2p.head.lease"]
        for rec in self:
            active = [
                ("company_id", "=", rec.company_id.id),
                ("state", "=", "active"),
            ]
            # BR-122, and the fourth copy of this arithmetic. Three were fixed
            # in one place; this one was not, so the board's figures stayed on
            # the old rule - landlord rent alone, no operating cost - while
            # every other screen moved. Two structures that must agree about a
            # set of values, with nothing asserting that they do, is the defect
            # CLAUDE.md names, and a gate for it is in
            # tools/check_breakeven_callers.py.
            #
            # `annualised_cost` is the landlord half: the rent-free months
            # spread over the term, as the client's contract list states it.
            landlord = rec._sum(HeadLease._read_group(active, [], ["annualised_cost:sum"]))
            opex = rec._sum(
                self.env["c2p.building"]._read_group(rec._company_domain(), [], ["annual_operating_cost:sum"])
            )
            cost = landlord + opex
            rec.head_lease_cost = rec.currency_id.round(landlord)
            income = rec.contracted_rent
            rec.gross_margin = rec.currency_id.round(income - cost)
            rec.margin_pct = (rec.gross_margin / income * 100.0) if income else 0.0
            rec.coverage_ratio = (income / cost) if cost else 0.0

            potential = rec._sum(
                self.env["c2p.building"]._read_group(rec._company_domain(), [], ["potential_rent:sum"])
            )
            rec.breakeven_occupancy = breakeven_occupancy(cost, potential)
            # Per-building, because a portfolio that covers overall can still
            # hide a building bleeding money.
            rec.buildings_below_cost = len(
                HeadLease.search(active).filtered(lambda hl: hl.annualised_cost and hl.coverage_ratio < 1.0)
            )

            # BR-122. Vacancy loss and never-let are stored on the building,
            # so they sum in SQL. The cash gap is not stored - it hangs off the
            # building's current head lease, which is itself a non-stored
            # compute - so it sums in Python, and it must: the gap of the
            # portfolio's totals would net surplus buildings against deficit
            # ones, which is the failure `buildings_below_cost` above exists to
            # prevent, restated in money.
            buildings = self.env["c2p.building"].search(rec._company_domain())
            rec.vacancy_loss = rec.currency_id.round(sum(buildings.mapped("vacancy_loss")))
            rec.expected_cash_gap = rec.currency_id.round(sum(buildings.mapped("expected_cash_gap")))
            # The building reports its never-let units whatever its operating
            # model - it is a fact about the building. The board is this
            # company's position, so only head-leased stock counts here: an
            # owner-managed building's empty unit is the landlord's problem
            # (BRD §6.1). The two figures above are already zero off Head
            # Lease at source, which is why only this one needs the filter.
            underwritten = buildings.filtered(lambda b: b.operating_model == "head_lease")
            rec.never_let_count = sum(underwritten.mapped("never_let_count"))

    @api.depends("company_id")
    def _compute_landlord_cheques(self):
        Payment = self.env["account.payment"]
        today = fields.Date.context_today(self)
        for rec in self:
            base = [
                ("company_id", "=", rec.company_id.id),
                ("head_lease_id", "!=", False),
            ]
            pending = [*base, ("pdc_state", "in", ("held", "deposited"))]
            rec.landlord_outstanding = rec.currency_id.round(rec._sum(Payment._read_group(pending, [], ["amount:sum"])))
            for days, field_name in ((30, "landlord_due_30"), (90, "landlord_due_90")):
                rec[field_name] = rec.currency_id.round(
                    rec._sum(
                        Payment._read_group(
                            [
                                *pending,
                                ("maturity_date", ">=", today),
                                ("maturity_date", "<=", today + relativedelta(days=days)),
                            ],
                            [],
                            ["amount:sum"],
                        )
                    )
                )
            groups = Payment._read_group([*base, ("pdc_state", "=", "bounced")], [], ["__count"])
            rec.landlord_bounced_count = groups[0][0] if groups else 0

    @api.depends("company_id")
    def _compute_cash(self):
        Payment = self.env["account.payment"]
        Facility = self.env["c2p.bank.facility"]
        today = fields.Date.context_today(self)
        for rec in self:
            horizon = today + relativedelta(days=90)
            inflow = rec._sum(
                Payment._read_group(
                    [
                        ("company_id", "=", rec.company_id.id),
                        ("lease_id", "!=", False),
                        ("pdc_state", "in", ("held", "deposited")),
                        ("maturity_date", ">=", today),
                        ("maturity_date", "<=", horizon),
                    ],
                    [],
                    ["amount:sum"],
                )
            )
            rec.tenant_inflow_90 = rec.currency_id.round(inflow)
            rec.net_position_90 = rec.currency_id.round(inflow - rec.landlord_due_90)

            facilities = Facility._read_group(
                [("company_id", "=", rec.company_id.id)],
                [],
                ["limit_amount:sum", "available_amount:sum"],
            )
            limit = (facilities[0][0] or 0.0) if facilities else 0.0
            available = (facilities[0][1] or 0.0) if facilities else 0.0
            rec.facility_limit = rec.currency_id.round(limit)
            rec.facility_available = rec.currency_id.round(available)
            rec.facility_utilisation = (limit - available) / limit * 100.0 if limit else 0.0
            # Only a negative position is a gap; a surplus is not a negative gap.
            shortfall = max(0.0, -rec.net_position_90)
            rec.funding_gap = rec.currency_id.round(max(0.0, shortfall - available))

    def _compute_display_name(self):
        """The page's own name, where the record's would otherwise show.

        The Command Center is a form on a record that is never saved. A model
        with no name field titles such a record by its technical name and its
        temporary id, and that is what stood at the top left of the page and
        on the browser tab - the first thing on the first screen a reviewer
        opens (seen on the walk-through of 2026-12-24).
        """
        for rec in self:
            rec.display_name = self.env._("Command Center")

    # ------------------------------------------------------------------ actions
    def _drill(self, name, model, domain, view_mode="list,form", list_view=None):
        """Open the records behind a figure.

        ``list_view`` names the list to use where Odoo's default is the wrong
        one. A cheque is an ``account.payment``, and Odoo's own payment list
        shows neither the tenant's unit nor the cheque's state, and offers a
        Confirm that the register refuses.
        """
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": model,
            "view_mode": view_mode,
            "domain": domain,
            "context": {"create": False},
        }
        if list_view:
            modes = view_mode.split(",")
            action["views"] = [(self.env.ref(list_view).id if mode == "list" else False, mode) for mode in modes]
        return action

    def action_open_vacant_units(self):
        return self._drill(
            self.env._("Vacant Units"),
            "c2p.unit",
            [*self._company_domain(), ("state", "in", EMPTY_STATES)],
            view_mode="kanban,list,form",
        )

    def action_open_expiring_leases(self):
        today = fields.Date.context_today(self)
        return self._drill(
            self.env._("Leases Expiring in %s Days", RENEWAL_HORIZON_DAYS),
            "c2p.lease",
            [
                *self._company_domain(),
                ("state", "in", LIVE_STATES),
                ("date_end", ">=", today),
                ("date_end", "<=", today + relativedelta(days=RENEWAL_HORIZON_DAYS)),
            ],
        )

    def action_open_bounced_cheques(self):
        return self._drill(
            self.env._("Bounced Cheques"),
            "account.payment",
            [
                ("company_id", "=", self.company_id.id),
                ("is_pdc", "=", True),
                ("is_landlord_cheque", "=", False),
                ("pdc_state", "=", "bounced"),
            ],
            list_view="c2p_property_lease.view_pdc_list",
        )

    def action_open_cheques_in_hand(self):
        return self._drill(
            self.env._("Cheques in Hand"),
            "account.payment",
            [
                ("company_id", "=", self.company_id.id),
                ("is_pdc", "=", True),
                ("is_landlord_cheque", "=", False),
                ("pdc_state", "=", "held"),
            ],
            list_view="c2p_property_lease.view_pdc_list",
        )

    def action_open_vacant_market_rent(self):
        return self.action_open_vacant_units()

    def action_lease_expiry_profile(self):
        """Expiry by month - where the renewal workload actually falls."""
        return self._drill(
            self.env._("Lease Expiry Profile"),
            "c2p.lease",
            [*self._company_domain(), ("state", "in", LIVE_STATES)],
            view_mode="graph,pivot,list,form",
        )

    def action_rent_by_building(self):
        return self._drill(
            self.env._("Rent by Building"),
            "c2p.lease",
            [*self._company_domain(), ("state", "=", "active")],
            view_mode="pivot,graph,list,form",
        )

    def action_open_unit_mix(self):
        return self._drill(
            self.env._("Unit Mix"),
            "c2p.unit",
            self._company_domain(),
            view_mode="graph,pivot,kanban,list,form",
        )

    def action_open_cheque_register(self):
        return self._drill(
            self.env._("Cheque Register"),
            "account.payment",
            [("company_id", "=", self.company_id.id), ("is_pdc", "=", True)],
            view_mode="pivot,graph,list,form",
        )

    def action_open_head_leases(self):
        return self._drill(
            self.env._("Head Leases"),
            "c2p.head.lease",
            [("company_id", "=", self.company_id.id), ("state", "=", "active")],
        )

    def action_open_landlord_cheques(self):
        return self._drill(
            self.env._("Landlord Cheques"),
            "account.payment",
            [
                ("company_id", "=", self.company_id.id),
                ("head_lease_id", "!=", False),
                ("pdc_state", "in", ("held", "deposited")),
            ],
            list_view="c2p_property_lease.view_landlord_cheque_list",
        )

    def action_open_bank_facilities(self):
        return self._drill(
            self.env._("Banking Facilities"),
            "c2p.bank.facility",
            [("company_id", "=", self.company_id.id)],
        )

    def action_open_active_leases(self):
        return self._drill(
            self.env._("Active Leases"),
            "c2p.lease",
            [*self._company_domain(), ("state", "=", "active")],
        )
