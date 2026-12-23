"""BR-122: break-even counts what the building costs to run, not just the rent.

The client's Unit Costing workbook computes break-even and unit pricing from
**total cost** — landlord rent plus the building's operating expenses — and the
Accounts Department workflow §1.1–1.2 says so in words. This module computed it
from landlord rent alone, in three separate places, so every break-even figure
understated the occupancy a building needs. Optimistically, on the screens the
business uses to decide whether to take a building.

`test_operating_cost_raises_breakeven_on_*` are the regressions. They fail
against the old behaviour, where the cost base did not exist and the three
formulas read `landlord_rent / potential_rent`.

The method here is the client's. **The figures are not.** BRD §9.2.4 and hard
rule 4 keep source-workbook data — the watchman salary line above all — out of
every test in this public repository, so these are invented round numbers that
exercise the same arithmetic.

Runs in CI only.
"""

from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.addons.c2p_property_lease.models.operating_cost import COST_CATEGORIES
from odoo.addons.c2p_property_lease.models.operating_cost import DEFAULT_TARGET_MARGIN_PCT
from odoo.addons.c2p_property_lease.models.operating_cost import breakeven_occupancy
from odoo.addons.c2p_property_lease.models.operating_cost import expected_cash_gap
from odoo.addons.c2p_property_lease.models.operating_cost import grace_amortised_annual_cost
from odoo.addons.c2p_property_lease.models.operating_cost import suggested_annual_rent
from odoo.addons.c2p_property_lease.models.operating_cost import vacancy_loss
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

MODULE = "c2p_property_lease"

# One of each category the client's workbook carries, at invented amounts that
# sum to a round 100,000 so the arithmetic below is readable.
COST_BASE = [
    ("dewa", 20_000.0),
    ("cleaning", 10_000.0),
    ("salary", 25_000.0),
    ("insurance", 5_000.0),
    ("waste", 10_000.0),
    ("lift", 5_000.0),
    ("fire_safety", 5_000.0),
    ("dcd", 5_000.0),
    ("pest_control", 5_000.0),
    ("general", 5_000.0),
    ("sourcing_commission", 5_000.0),
]


# What the costing workbook's EXPENSES sheet lists, by our keys. Typed here on
# purpose: it is the page the code is being checked against.
WORKBOOK_EXPENSE_LINES = [key for key, _amount in COST_BASE]

# Named in the client's other documents and not on that sheet - the head lease
# agreement, the Accounts workflow, the fund-flow sheets, the Building
# Finalization workflow. Found on 23 December 2026 when the client said the
# costing had fewer lines than their documents do.
OTHER_DOCUMENT_EXPENSE_LINES = [
    "maintenance",
    "fire_alarm",
    "internet",
    "gas",
    "marketing",
    "legal",
    "ejari_government",
    "air_conditioning",
    "pool",
    "parking",
    "cctv",
    "furnishing",
    "dewa_units",
]


@tagged("post_install", "-at_install")
class TestTheCostLinesAreTheClients(TransactionCase):
    def test_every_line_the_documents_name_can_be_entered(self):
        """The list was first taken from one sheet of one workbook. A cost the
        client pays and cannot enter is a cost left out of break-even, and it
        errs the way every earlier defect on this figure erred: optimistic."""
        offered = [key for key, _label in COST_CATEGORIES]
        self.assertEqual(offered[: len(WORKBOOK_EXPENSE_LINES)], WORKBOOK_EXPENSE_LINES, "the workbook's own order")
        self.assertLessEqual(set(OTHER_DOCUMENT_EXPENSE_LINES), set(offered))
        self.assertEqual(offered[-1], "other", "a line for what nobody listed, last")
        self.assertEqual(len(offered), len(set(offered)))

    def test_a_line_from_the_other_documents_counts_towards_break_even(self):
        landlord = self.env["res.partner"].create({"name": "Cost Line Owner"})
        opp = self.env["c2p.property.opportunity"].create(
            {
                "name": "Cost Line Tower",
                "landlord_id": landlord.id,
                "indicative_annual_rent": 1_000_000.0,
                "proposed_annual_cost": 500_000.0,
            }
        )
        before = opp.breakeven_occupancy
        self.env["c2p.operating.cost.line"].create(
            {"category": "maintenance", "annual_amount": 100_000.0, "opportunity_id": opp.id}
        )
        self.assertAlmostEqual(opp.breakeven_occupancy - before, 10.0, places=6)

    def test_listing_every_line_fills_the_gaps_and_touches_nothing_else(self):
        """The workbook is a fixed sheet; a blank line there is visible. The
        button gives the record the same property without overwriting a
        figure Finance has typed or moving any total."""
        landlord = self.env["res.partner"].create({"name": "Checklist Owner"})
        opp = self.env["c2p.property.opportunity"].create(
            {
                "name": "Checklist Tower",
                "landlord_id": landlord.id,
                "indicative_annual_rent": 1_000_000.0,
                "proposed_annual_cost": 500_000.0,
            }
        )
        self.env["c2p.operating.cost.line"].create(
            {"category": "dewa", "annual_amount": 40_000.0, "opportunity_id": opp.id}
        )
        total_before = opp.annual_operating_cost
        opp.action_list_every_cost_line()
        by_key = {line.category: line.annual_amount for line in opp.operating_cost_ids}
        self.assertEqual(set(by_key), {key for key, _label in COST_CATEGORIES} - {"other"})
        self.assertEqual(by_key["dewa"], 40_000.0, "a figure already typed is kept")
        self.assertEqual(opp.annual_operating_cost, total_before)
        opp.action_list_every_cost_line()
        self.assertEqual(len(opp.operating_cost_ids), len(by_key), "pressing it twice adds nothing")

    def test_the_security_cheque_is_five_per_cent_and_is_not_a_cost(self):
        """Head Lease Art. 18. Returnable, so it must not move break-even -
        and it must reach the head lease, which has had a field for it since
        before anything filled it in."""
        landlord = self.env["res.partner"].create({"name": "Deposit Owner"})
        opp = self.env["c2p.property.opportunity"].create(
            {
                "name": "Deposit Tower",
                "landlord_id": landlord.id,
                "indicative_annual_rent": 1_000_000.0,
                "proposed_annual_cost": 600_000.0,
            }
        )
        self.assertAlmostEqual(opp.landlord_deposit_amount, 30_000.0, places=2)
        self.assertAlmostEqual(opp.breakeven_occupancy, 60.0, places=6)
        opp.landlord_deposit_pct = 10.0
        self.assertAlmostEqual(opp.landlord_deposit_amount, 60_000.0, places=2)
        self.assertAlmostEqual(opp.breakeven_occupancy, 60.0, places=6)


@tagged("post_install", "-at_install")
class TestTheFormulaItself(TransactionCase):
    """The function the three callers share. No database needed for the maths."""

    def test_breakeven_is_total_cost_over_potential_rent(self):
        self.assertAlmostEqual(breakeven_occupancy(750_000.0, 1_000_000.0), 75.0, places=6)

    def test_a_building_with_no_potential_rent_is_not_reported_as_covered(self):
        """Returning 0 for "no rent possible" is a lie either way; 100% would
        read as nearly fine, and 0% at least sorts to the bottom of a list
        sorted by risk."""
        self.assertEqual(breakeven_occupancy(750_000.0, 0.0), 0.0)

    def test_cost_above_potential_rent_exceeds_one_hundred_per_cent(self):
        """A building that cannot break even at full occupancy must say so
        rather than capping at 100 and looking merely tight."""
        self.assertAlmostEqual(breakeven_occupancy(1_200_000.0, 1_000_000.0), 120.0, places=6)

    def test_the_suggested_rent_is_cost_plus_the_margin(self):
        self.assertAlmostEqual(suggested_annual_rent(1_000_000.0, 20.0), 1_200_000.0, places=6)

    def test_no_margin_suggests_cost(self):
        self.assertAlmostEqual(suggested_annual_rent(1_000_000.0, 0.0), 1_000_000.0, places=6)


@tagged("post_install", "-at_install")
class TestVacancyAndCashGapFormulas(TransactionCase):
    """BR-122's two remaining figures, as pure functions.

    Invented round numbers throughout: BRD §9.2.4 and hard rule 4 keep the
    source workbooks out of this repository. The formula is the client's —
    their vacancy register writes it out as annual rent / 365 * days — and the
    numbers are not.
    """

    def test_vacancy_loss_is_annual_rent_over_365_times_days(self):
        """73 days is a fifth of 365, so a fifth of the rent."""
        self.assertAlmostEqual(vacancy_loss(1_000_000.0, 73), 200_000.0, places=6)

    def test_a_full_year_empty_loses_a_full_year_of_rent(self):
        self.assertAlmostEqual(vacancy_loss(365_000.0, 365), 365_000.0, places=6)

    def test_no_days_empty_is_no_loss(self):
        for days in (0, None, -5):
            with self.subTest(days=days):
                self.assertEqual(vacancy_loss(1_000_000.0, days), 0.0)

    def test_no_rent_on_record_is_no_loss_rather_than_a_guessed_one(self):
        """BR-018 refuses release without a market rent, so a missing figure
        means a unit that was never lettable. Inventing a rent would invent a
        loss."""
        for rent in (0.0, None):
            with self.subTest(rent=rent):
                self.assertEqual(vacancy_loss(rent, 90), 0.0)

    def test_the_cash_gap_is_cost_less_contracted_rent(self):
        self.assertAlmostEqual(expected_cash_gap(1_000_000.0, 750_000.0), 250_000.0, places=6)

    def test_a_building_that_covers_itself_has_no_gap(self):
        """Floored, not negative. A negative gap in a column headed Gap is
        summed with the real ones and nets them off."""
        self.assertEqual(expected_cash_gap(750_000.0, 1_000_000.0), 0.0)
        self.assertEqual(expected_cash_gap(750_000.0, 750_000.0), 0.0)

    def test_summing_floored_gaps_does_not_let_a_surplus_hide_a_deficit(self):
        """The reason the floor exists, stated as the property it protects.
        One building 200,000 short and one 200,000 ahead: the portfolio is
        200,000 short, and netting the totals would report nothing."""
        short = expected_cash_gap(1_200_000.0, 1_000_000.0)
        ahead = expected_cash_gap(1_000_000.0, 1_200_000.0)
        self.assertAlmostEqual(short + ahead, 200_000.0, places=6)
        self.assertEqual(expected_cash_gap(2_200_000.0, 2_200_000.0), 0.0)


@tagged("post_install", "-at_install")
class TestTheGraceAmortisation(TransactionCase):
    """Rent-free months spread over the term, not ignored.

    The client's management-contract list carries the landlord's annual cost as
    `contract total / contract months * 12`, where the month count **includes**
    the rent-free months. This module used the nominal annual amount, which is
    the cost per paying year and so higher than the cost per year of the term.
    Break-even and coverage were therefore pessimistic on the landlord side and,
    combined with the missing operating cost that BR-122 fixed, wrong in both
    directions at once.

    The figures below are invented round numbers. BRD §9.2.4 and hard rule 4
    keep the source workbooks out of this repository; the arithmetic is the
    client's, the numbers are not.
    """

    def test_no_grace_leaves_the_nominal_amount_alone(self):
        """The common case, and the one that keeps every other test in this
        file valid: with no rent-free months the amortised cost *is* the
        nominal cost, whatever the term length."""
        for term in (12.0, 24.0, 39.0, 40.5):
            with self.subTest(term=term):
                self.assertAlmostEqual(grace_amortised_annual_cost(1_200_000.0, term, 0.0), 1_200_000.0, places=6)

    def test_a_quarter_of_the_term_rent_free_removes_a_quarter_of_the_cost(self):
        """1,200,000 a year over a 40-month term with 10 months free: the
        money covers 30 of the 40 months, so a year of the term costs
        900,000."""
        self.assertAlmostEqual(grace_amortised_annual_cost(1_200_000.0, 40.0, 10.0), 900_000.0, places=6)

    def test_three_free_months_in_a_thirty_nine_month_term(self):
        """The shape most of the portfolio has: a three-year contract written
        over 39 months, the three free months showing up in the cheque
        calendar as gaps rather than a rent-free stretch at the front."""
        self.assertAlmostEqual(grace_amortised_annual_cost(1_300_000.0, 39.0, 3.0), 1_200_000.0, places=6)

    def test_half_months_are_not_rounded_away(self):
        """The client's divisors include 40.5 and 41.5. Rounding a half month
        moves the annual cost by thousands, so the term carries its fraction."""
        exact = grace_amortised_annual_cost(1_000_000.0, 40.5, 4.5)
        self.assertAlmostEqual(exact, 1_000_000.0 * 36.0 / 40.5, places=6)
        self.assertNotAlmostEqual(exact, grace_amortised_annual_cost(1_000_000.0, 40.0, 4.0), places=2)

    def test_an_unknown_term_returns_the_nominal_amount(self):
        """A head lease with no dates has no term to amortise over. Returning
        the nominal amount is honest; inventing a term would put a quiet
        fiction on the screen Business Development reads."""
        for term in (0.0, None):
            with self.subTest(term=term):
                self.assertAlmostEqual(grace_amortised_annual_cost(1_000_000.0, term, 6.0), 1_000_000.0)

    def test_a_wholly_rent_free_term_costs_nothing(self):
        self.assertEqual(grace_amortised_annual_cost(1_000_000.0, 12.0, 12.0), 0.0)

    def test_grace_longer_than_the_term_does_not_go_negative(self):
        """A negative landlord cost would reduce break-even and read as a
        building that pays for itself. Bad data must not become a better
        number than good data."""
        self.assertEqual(grace_amortised_annual_cost(1_000_000.0, 12.0, 18.0), 0.0)

    def test_the_amortised_cost_is_never_above_the_nominal(self):
        """Grace can only reduce what a year of the term costs. The property,
        rather than a worked example, because it is the one that must hold for
        every row in the portfolio."""
        for term, grace in ((39.0, 3.0), (40.5, 4.5), (15.0, 0.0), (26.0, 2.0), (41.5, 5.5)):
            with self.subTest(term=term, grace=grace):
                self.assertLessEqual(grace_amortised_annual_cost(1_000_000.0, term, grace), 1_000_000.0)


@tagged("post_install", "-at_install")
class TestTheCostBase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Operating Cost Landlord"})
        cls.plan = cls.env["account.analytic.plan"].create({"name": "Operating Cost Properties"})

    _seq = 0

    def _building(self, **kw):
        type(self)._seq += 1
        values = {
            "name": f"Operating Cost Tower {self._seq}",
            "code": f"OC{self._seq:02d}",
            "owner_id": self.landlord.id,
            "operating_model": "head_lease",
            # BR-027 refuses activation without these, and the building-level
            # figures only exist once a head lease is active.
            "plot_no": f"OCP{self._seq:04d}",
            "municipality_no": f"OCM{self._seq:04d}",
            "analytic_account_id": self.env["account.analytic.account"]
            .create({"name": f"OC Tower {self._seq}", "plan_id": self.plan.id})
            .id,
        }
        values.update(kw)
        return self.env["c2p.building"].create(values)

    def _cost_base(self, record, field, lines=None):
        Line = self.env["c2p.operating.cost.line"]
        for category, amount in lines or COST_BASE:
            Line.create({"category": category, "annual_amount": amount, field: record.id})
        record.invalidate_recordset()
        return record

    # ------------------------------------------------------------- the lines
    def test_the_base_sums_to_the_annual_operating_cost(self):
        building = self._cost_base(self._building(), "building_id")
        self.assertAlmostEqual(building.annual_operating_cost, 100_000.0, places=2)

    def test_a_category_appears_once_per_building(self):
        """Two DEWA lines would double-count DEWA in every figure below.

        A Python constraint, not a SQL UNIQUE: Postgres treats NULLs as
        distinct, so a unique index over (category, building_id,
        opportunity_id) accepts two (dewa, 5, NULL) rows and stops nothing.
        That is what the first version of this did, and CI showed it passing
        the duplicate straight through.
        """
        building = self._building()
        Line = self.env["c2p.operating.cost.line"]
        Line.create({"category": "dewa", "annual_amount": 1.0, "building_id": building.id})
        with self.assertRaises(ValidationError):
            Line.create({"category": "dewa", "annual_amount": 2.0, "building_id": building.id})

    def test_the_same_category_on_two_buildings_is_fine(self):
        """The guard against over-correcting: every building has a DEWA line."""
        Line = self.env["c2p.operating.cost.line"]
        for _ in range(2):
            Line.create({"category": "dewa", "annual_amount": 1.0, "building_id": self._building().id})

    def test_a_cost_line_belongs_to_one_record(self):
        """Neither parent. A database CHECK, because `@api.constrains` does
        not fire for fields absent from the create values - which is exactly
        this case, and why the Python version of this test never raised."""
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self.env["c2p.operating.cost.line"].create({"category": "dewa", "annual_amount": 1.0})
            self.env.flush_all()

    def test_a_cost_line_cannot_belong_to_both(self):
        """The other half of the CHECK."""
        building = self._building()
        opp = self.env["c2p.property.opportunity"].create({"name": "Both Parents", "landlord_id": self.landlord.id})
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self.env["c2p.operating.cost.line"].create(
                {
                    "category": "dewa",
                    "annual_amount": 1.0,
                    "building_id": building.id,
                    "opportunity_id": opp.id,
                }
            )
            self.env.flush_all()

    def test_a_negative_cost_would_read_as_a_saving(self):
        building = self._building()
        with self.assertRaises(ValidationError):
            self.env["c2p.operating.cost.line"].create(
                {"category": "dewa", "annual_amount": -1.0, "building_id": building.id}
            )

    # ------------------------------------------- the regression, on each caller
    def _let_building(self, **kw):
        """A building with a known potential rent, so break-even is checkable."""
        building = self._building(**kw)
        unit = self.env["c2p.unit"].create(
            {
                "name": f"OC-{self._seq:03d}",
                "building_id": building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 1_000_000.0,
                "dewa_no": "2200005",
            }
        )
        unit.sudo().action_release()
        building.invalidate_recordset()
        return building

    def _let(self, building, rent=500_000.0):
        """A running tenancy, so the building reports contracted rent.

        `_activate_as_loaded` is the data-load path, which is what
        `test_head_lease.py` uses for the same reason: BR-075 refuses the
        leasing path without cheques, and registering four here would test
        nothing these tests are about.
        """
        unit = building.unit_ids[:1]
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.landlord.id,
                "unit_id": unit.id,
                "date_start": fields.Date.context_today(self.env.user),
                "date_end": fields.Date.context_today(self.env.user) + timedelta(days=364),
                "annual_rent": rent,
                "cheque_count": "4",
            }
        )
        lease._activate_as_loaded()
        return lease

    def _let_and_expire(self, building, ended_days_ago, rent=500_000.0):
        """A tenancy that ran and ended `ended_days_ago` days before today.

        Ended through the expiry cron rather than by writing the state, so the
        unit moves to Vacant the way it does in production -
        `test_lease.py::test_expiring_releases_the_unit` takes the same path.
        """
        unit = building.unit_ids[:1]
        today = fields.Date.context_today(self.env.user)
        end = today - timedelta(days=ended_days_ago)
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.landlord.id,
                "unit_id": unit.id,
                "date_start": end - timedelta(days=364),
                "date_end": end,
                "annual_rent": rent,
                "cheque_count": "4",
            }
        )
        lease._activate_as_loaded()
        self.env["c2p.lease"]._cron_expire_leases()
        unit.invalidate_recordset()
        building.invalidate_recordset()
        return lease

    def _active_head_lease(self, building, amount=400_000.0):
        """An **activated** head lease.

        `c2p.building._compute_head_lease` only looks at leases in state
        active, so a draft one leaves the building reporting zero - which is
        what CI caught when the first version of these tests asserted 40%
        against a draft. BR-027 refuses activation until the agreement is
        evidenced, so the fixture carries what a signed agreement would, the
        same way `test_head_lease.py` does.
        """
        bank = self.env["res.partner.bank"].search([("partner_id", "=", self.landlord.id)], limit=1) or self.env[
            "res.partner.bank"
        ].create({"account_number": "AE070331000000000222", "partner_id": self.landlord.id})
        today = fields.Date.context_today(self.env.user)
        lease = self.env["c2p.head.lease"].create(
            {
                "building_id": building.id,
                "landlord_id": self.landlord.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_amount": amount,
                "cheque_count": "4",
                "agreement_ref": f"HLA-OC-{self._seq:03d}",
                "date_signed": today - timedelta(days=10),
                "landlord_bank_id": bank.id,
                "insurance_expiry": today + timedelta(days=500),
                "sublease_permitted": True,
                "contracting_party": "manager",
                "collection_party": "manager",
            }
        )
        lease.action_activate()
        building.invalidate_recordset()
        return lease

    def test_operating_cost_raises_breakeven_on_the_building(self):
        """The regression. 400,000 of landlord rent against 1,000,000 of
        potential rent is 40% without the cost base and 50% with it."""
        building = self._let_building()
        self._active_head_lease(building)
        before = building.breakeven_occupancy
        self.assertAlmostEqual(before, 40.0, places=2)

        self._cost_base(building, "building_id")
        self.assertAlmostEqual(building.breakeven_occupancy, 50.0, places=2)
        self.assertGreater(building.breakeven_occupancy, before)

    def test_operating_cost_lowers_the_coverage_ratio(self):
        """Coverage is collected rent over cost, so a bigger cost must move it
        down. Checked separately because a fix that touched break-even and
        left coverage alone would pass the test above and still mislead.

        It needs a **let** unit, not just a released one: coverage divides
        `contracted_rent`, which only a running tenancy produces. The first
        version of this asserted against 0.0 both sides and CI said so —
        "0.0 not less than 0.0" — which is the right complaint, because a
        test that cannot distinguish the fix from the bug is not a test.
        """
        building = self._let_building()
        self._active_head_lease(building)
        self._let(building)
        building.invalidate_recordset()
        before = building.coverage_ratio
        self.assertGreater(before, 0.0, "the fixture let no unit, so coverage cannot move")

        self._cost_base(building, "building_id")
        self.assertLess(building.coverage_ratio, before)

    def test_operating_cost_raises_breakeven_on_the_head_lease(self):
        """The head lease carries its own copy of the figures, so it needs its
        own assertion — this is one of the three places the formula lived."""
        building = self._let_building()
        lease = self._active_head_lease(building)
        self.assertAlmostEqual(lease.breakeven_occupancy, 40.0, places=2)
        self._cost_base(building, "building_id")
        lease.invalidate_recordset()
        self.assertAlmostEqual(lease.breakeven_occupancy, 50.0, places=2)

    def test_the_three_callers_agree(self):
        """They each hold their own stored field. One formula, so the numbers
        must match; three copies is how they stopped matching before."""
        building = self._let_building()
        lease = self._active_head_lease(building)
        self._cost_base(building, "building_id")
        lease.invalidate_recordset()
        self.assertAlmostEqual(building.breakeven_occupancy, lease.breakeven_occupancy, places=6)

    # ---------------------------------------------------- the grace period
    def test_the_term_is_derived_from_the_dates_and_not_typed(self):
        """The client's list types this divisor by hand and it disagrees with
        their own dates on four of sixteen buildings. Deriving it is the fix;
        a typed divisor would be a third structure to keep in step."""
        building = self._let_building()
        lease = self._active_head_lease(building)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-03-31"),
            }
        )
        self.assertAlmostEqual(lease.term_months, 39.0, places=6)

    def test_a_half_month_term_keeps_its_fraction(self):
        building = self._let_building()
        lease = self._active_head_lease(building)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-02-01"),
                "date_end": fields.Date.to_date("2029-06-15"),
            }
        )
        self.assertAlmostEqual(lease.term_months, 40.5, places=6)

    def test_grace_lowers_the_annualised_cost_below_the_nominal(self):
        """The regression on the landlord side. 1,200,000 nominal over a
        40-month term with 10 months free is 900,000 a year of the term."""
        building = self._let_building()
        lease = self._active_head_lease(building, amount=1_200_000.0)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-04-30"),
                "grace_months": 10.0,
            }
        )
        self.assertAlmostEqual(lease.term_months, 40.0, places=6)
        self.assertAlmostEqual(lease.annualised_cost, 900_000.0, places=2)
        self.assertLess(lease.annualised_cost, lease.annual_amount)

    def test_grace_lowers_breakeven_on_the_head_lease(self):
        """Fails against the old behaviour, where `_compute_margin` read
        `annual_amount` and the grace period changed nothing at all."""
        building = self._let_building()
        lease = self._active_head_lease(building, amount=1_000_000.0)
        before = lease.breakeven_occupancy
        self.assertAlmostEqual(before, 100.0, places=2)

        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-04-30"),
                "grace_months": 10.0,
            }
        )
        self.assertAlmostEqual(lease.breakeven_occupancy, 75.0, places=2)
        self.assertLess(lease.breakeven_occupancy, before)

    def test_grace_lowers_breakeven_on_the_building_too(self):
        """The building holds its own stored copy, so it needs its own
        assertion — the same reason the BR-122 tests check both."""
        building = self._let_building()
        lease = self._active_head_lease(building, amount=1_000_000.0)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-04-30"),
                "grace_months": 10.0,
            }
        )
        building.invalidate_recordset()
        self.assertAlmostEqual(building.head_lease_cost, 750_000.0, places=2)
        self.assertAlmostEqual(building.breakeven_occupancy, 75.0, places=2)

    def test_the_building_and_the_lease_still_agree_with_grace_in_play(self):
        building = self._let_building()
        lease = self._active_head_lease(building, amount=1_000_000.0)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-04-30"),
                "grace_months": 10.0,
            }
        )
        building.invalidate_recordset()
        lease.invalidate_recordset()
        self.assertAlmostEqual(building.breakeven_occupancy, lease.breakeven_occupancy, places=6)

    def test_no_grace_leaves_every_figure_where_it_was(self):
        """Guards the whole rest of this file. Every other fixture here runs a
        twelve-month term with no rent-free months, so if zero grace moved any
        figure the BR-122 assertions would be measuring the wrong change."""
        building = self._let_building()
        lease = self._active_head_lease(building, amount=400_000.0)
        self.assertEqual(lease.grace_months, 0.0)
        self.assertAlmostEqual(lease.annualised_cost, lease.annual_amount, places=2)
        self.assertAlmostEqual(lease.breakeven_occupancy, 40.0, places=2)

    def test_the_term_counts_both_ends_and_whole_calendar_months(self):
        """A lease running 01.01 to 31.12 is twelve months, not 12.02.

        Dividing residual days by 365/12 gives 12.02 and looks close enough.
        It is not: it misses the client's half-month divisors and shifts the
        annual cost on every building. The term steps whole months and measures
        the remainder against the month it falls in.
        """
        HeadLease = self.env["c2p.head.lease"]
        cases = [
            ("2026-01-01", "2026-12-31", 12.0),
            ("2028-01-01", "2028-12-31", 12.0),  # leap year
            ("2026-03-01", "2027-02-28", 12.0),
            ("2025-06-17", "2026-09-16", 15.0),
            ("2025-12-01", "2028-01-31", 26.0),
            ("2024-08-01", "2026-10-31", 27.0),
            ("2026-01-01", "2029-03-31", 39.0),
            ("2026-02-01", "2029-06-15", 40.5),
        ]
        for start, end, expected in cases:
            with self.subTest(start=start, end=end):
                self.assertAlmostEqual(
                    HeadLease._term_in_months(fields.Date.to_date(start), fields.Date.to_date(end)),
                    expected,
                    places=6,
                )

    def test_a_term_with_no_dates_or_an_inverted_one_is_zero_months(self):
        HeadLease = self.env["c2p.head.lease"]
        self.assertEqual(HeadLease._term_in_months(False, False), 0.0)
        self.assertEqual(
            HeadLease._term_in_months(fields.Date.to_date("2026-05-01"), fields.Date.to_date("2026-04-01")),
            0.0,
        )

    # ---------------------------------------------------- BR-122 vacancy
    def test_a_let_unit_carries_no_vacancy_loss(self):
        building = self._let_building()
        self._active_head_lease(building)
        self._let(building)
        unit = building.unit_ids[:1]
        unit.invalidate_recordset()
        self.assertEqual(unit.vacancy_basis, "occupied")
        self.assertEqual(unit.vacancy_loss, 0.0)

    def test_an_expired_tenancy_ages_the_loss_from_its_end_date(self):
        """The regression: nothing computed this before. 1,000,000 a year,
        empty 73 days since the tenancy ended, is 200,000 forgone."""
        building = self._let_building()
        self._active_head_lease(building)
        lease = self._let_and_expire(building, ended_days_ago=73)
        unit = building.unit_ids[:1]

        self.assertEqual(lease.state, "expired")
        self.assertIn(unit.state, ("vacant", "available"))
        self.assertEqual(unit.vacancy_basis, "lease_end")
        self.assertEqual(unit.vacancy_start, lease.date_end)
        self.assertEqual(unit.vacancy_days, 73)
        self.assertAlmostEqual(unit.vacancy_loss, 200_000.0, places=2)

    def test_the_expiry_day_itself_is_the_tenants_and_costs_nothing(self):
        """A unit relet the morning after expiry lost nothing. Counting the
        expiry date would charge a day of loss on every clean turnaround."""
        building = self._let_building()
        self._active_head_lease(building)
        self._let_and_expire(building, ended_days_ago=1)
        unit = building.unit_ids[:1]
        self.assertEqual(unit.vacancy_days, 1)

    def test_a_unit_never_let_is_named_as_such_not_reported_as_costing_nothing(self):
        """OD-20. No tenancy has ended, so there is no expiry to age from.
        The loss is zero by the client's formula, and the basis says why, so a
        new building's unlet stock does not read as free."""
        building = self._let_building()
        self._active_head_lease(building)
        unit = building.unit_ids[:1]
        unit.invalidate_recordset()
        self.assertIn(unit.state, ("available", "vacant"))
        self.assertEqual(unit.vacancy_basis, "never_let")
        self.assertEqual(unit.vacancy_loss, 0.0)
        self.assertEqual(building.never_let_count, 1)

    def test_the_building_loss_is_the_sum_of_its_units(self):
        """Two stored figures that must agree, so a test that walks both."""
        building = self._let_building()
        self._active_head_lease(building)
        self._let_and_expire(building, ended_days_ago=73)
        self.assertAlmostEqual(building.vacancy_loss, sum(building.unit_ids.mapped("vacancy_loss")), places=2)
        self.assertAlmostEqual(building.vacancy_loss, 200_000.0, places=2)

    def test_an_owner_managed_building_reports_no_vacancy_loss_as_ours(self):
        """BRD §6.1. Under Owner Management an empty unit is the landlord's
        loss. The unit still carries its own figure - it is a fact about the
        unit - but the building does not count it as this company's."""
        building = self._let_building(operating_model="owner_management")
        self._let_and_expire(building, ended_days_ago=73)
        unit = building.unit_ids[:1]
        self.assertAlmostEqual(unit.vacancy_loss, 200_000.0, places=2)
        self.assertEqual(building.vacancy_loss, 0.0)

    def test_the_refresh_cron_runs_and_leaves_the_figures_right(self):
        """The cron exists because the field's real input is the date. This
        checks it runs clean over a real vacancy and changes nothing it should
        not; ageing across a day boundary is not reproducible in a test."""
        building = self._let_building()
        self._active_head_lease(building)
        self._let_and_expire(building, ended_days_ago=73)
        self.env["c2p.unit"]._cron_refresh_vacancy()
        unit = building.unit_ids[:1]
        unit.invalidate_recordset()
        self.assertEqual(unit.vacancy_days, 73)
        self.assertAlmostEqual(unit.vacancy_loss, 200_000.0, places=2)

    # ------------------------------------------------- BR-122 cash gap
    def test_a_building_short_of_its_cost_shows_the_gap(self):
        """400,000 landlord + 100,000 operating cost against 300,000
        contracted is 200,000 short."""
        building = self._let_building()
        self._active_head_lease(building, amount=400_000.0)
        self._cost_base(building, "building_id")
        self._let(building, rent=300_000.0)
        building.invalidate_recordset()
        self.assertAlmostEqual(building.expected_cash_gap, 200_000.0, places=2)

    def test_a_building_covering_its_cost_shows_no_gap(self):
        building = self._let_building()
        self._active_head_lease(building, amount=400_000.0)
        self._let(building, rent=900_000.0)
        building.invalidate_recordset()
        self.assertEqual(building.expected_cash_gap, 0.0)
        self.assertGreater(building.gross_margin, 0.0, "the surplus belongs in gross margin")

    def test_the_cash_gap_follows_the_grace_amortised_cost(self):
        """The gap is cost less rent, and the landlord half of the cost is the
        amortised figure from 19.0.1.30.0. A gap computed on the nominal
        amount would overstate it for every building with free months."""
        building = self._let_building()
        lease = self._active_head_lease(building, amount=1_000_000.0)
        lease.write(
            {
                "date_start": fields.Date.to_date("2026-01-01"),
                "date_end": fields.Date.to_date("2029-04-30"),
                "grace_months": 10.0,
            }
        )
        self._let(building, rent=500_000.0)
        building.invalidate_recordset()
        # 1,000,000 nominal over 40 months with 10 free is 750,000 a year.
        self.assertAlmostEqual(building.expected_cash_gap, 250_000.0, places=2)

    def test_the_brd_days_field_follows_the_months_and_cannot_drift(self):
        """BRD §4.1.1 names the rent-free period in days, so the field stays —
        derived, not typed beside the months. Two fields a user could set
        independently would be the defect this module keeps hitting."""
        building = self._let_building()
        lease = self._active_head_lease(building)
        lease.grace_months = 3.0
        self.assertEqual(lease.free_period_days, round(3.0 * 365.0 / 12.0))
        lease.grace_months = 0.0
        self.assertEqual(lease.free_period_days, 0)


@tagged("post_install", "-at_install")
class TestTheAcquisitionScreen(TransactionCase):
    """The opportunity is where the decision is actually made."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Acquisition Cost Owner"})

    _seq = 0

    def _opportunity(self, **kw):
        type(self)._seq += 1
        values = {
            "name": f"Cost Base Tower {self._seq}",
            "landlord_id": self.landlord.id,
            "location": "Karama",
            "apartment_count": 24,
            "indicative_annual_rent": 1_000_000.0,
            "proposed_annual_cost": 600_000.0,
        }
        values.update(kw)
        return self.env["c2p.property.opportunity"].create(values)

    def _add_costs(self, opp):
        Line = self.env["c2p.operating.cost.line"]
        for category, amount in COST_BASE:
            Line.create({"category": category, "annual_amount": amount, "opportunity_id": opp.id})
        opp.invalidate_recordset()
        return opp

    def test_operating_cost_raises_breakeven_on_the_opportunity(self):
        """The regression on the screen Business Development uses. 600,000 of
        landlord rent against 1,000,000 indicative is 60% alone and 70% once
        running the building is counted."""
        opp = self._opportunity()
        self.assertAlmostEqual(opp.breakeven_occupancy, 60.0, places=2)
        self._add_costs(opp)
        self.assertAlmostEqual(opp.breakeven_occupancy, 70.0, places=2)

    def test_the_total_cost_is_shown_and_not_only_the_landlord_rent(self):
        """Break-even being right is not enough if the screen still shows the
        landlord's rent as "the cost"; the number a person reads has to be the
        number the percentage came from."""
        opp = self._add_costs(self._opportunity())
        self.assertAlmostEqual(opp.annual_total_cost, 700_000.0, places=2)

    def test_the_margin_is_against_total_cost(self):
        opp = self._add_costs(self._opportunity())
        self.assertAlmostEqual(opp.indicative_margin, 300_000.0, places=2)

    def test_the_suggested_rent_defaults_to_the_workbook_margin(self):
        """The costing workbook prices at cost x 1.2 on every building
        sampled, so that is the default. Whether it varies by building is an
        open question back to the client, which is why it is a field."""
        opp = self._add_costs(self._opportunity())
        self.assertAlmostEqual(opp.target_margin_pct, DEFAULT_TARGET_MARGIN_PCT, places=6)
        self.assertAlmostEqual(opp.suggested_annual_rent, 840_000.0, places=2)

    def test_a_different_margin_changes_the_suggestion_and_nothing_else(self):
        opp = self._add_costs(self._opportunity())
        breakeven = opp.breakeven_occupancy
        opp.target_margin_pct = 30.0
        self.assertAlmostEqual(opp.suggested_annual_rent, 910_000.0, places=2)
        self.assertAlmostEqual(opp.breakeven_occupancy, breakeven, places=6)

    def test_the_cost_base_follows_the_opportunity_and_not_the_building(self):
        """An opportunity is costed before any building exists, which is the
        whole point of costing it."""
        opp = self._add_costs(self._opportunity())
        self.assertFalse(opp.building_id)
        self.assertAlmostEqual(opp.annual_operating_cost, 100_000.0, places=2)
