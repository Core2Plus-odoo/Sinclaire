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
from odoo.addons.c2p_property_lease.models.operating_cost import DEFAULT_TARGET_MARGIN_PCT
from odoo.addons.c2p_property_lease.models.operating_cost import breakeven_occupancy
from odoo.addons.c2p_property_lease.models.operating_cost import suggested_annual_rent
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
    def _let_building(self):
        """A building with a known potential rent, so break-even is checkable."""
        building = self._building()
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
        ].create({"acc_number": "AE070331000000000222", "partner_id": self.landlord.id})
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
