"""NS-010 - the client's costing sheet, unit by unit.

The costing workbook costs a building over its whole term, divides that by
the lettable area, and prices every unit from its share. Until this change the
acquisition record did the first step only, for the building as a whole, and
the per-unit sheet lived on the Odoo Online trial as a second costing that
could disagree with the first.

Every number below is invented and round. None is the client's: BRD 9.2.4 and
the repository's hard rule 4 keep the workbook's figures out of the code. The
*method* is the workbook's, and the arithmetic is written out beside each
assertion so it can be checked without running anything.
"""

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.operating_cost import DEFAULT_CONTRACT_YEARS
from ..models.operating_cost import annualised
from ..models.operating_cost import cost_for_term
from ..models.operating_cost import costing_term_months
from .common import building_vals
from .test_bdm_workflow import BdmWorkflowCase

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestTheWorkbooksArithmetic(TransactionCase):
    """The three functions every caller shares. No database needed."""

    def test_the_term_is_the_contract_plus_the_rent_free_months(self):
        """Their headings read "3.3 YEARS": thirty-six paid months and three free."""
        self.assertEqual(costing_term_months(3, 3), 39.0)
        self.assertEqual(costing_term_months(2, 6), 30.0)

    def test_rent_is_paid_for_the_contract_and_expenses_for_the_whole_term(self):
        # rent 250,000 x 2 years = 500,000; expenses 40,000 x 30/12 = 100,000.
        self.assertAlmostEqual(cost_for_term(250_000.0, 2, 40_000.0, grace_months=6), 600_000.0, places=2)

    def test_each_of_the_three_typed_cells_enters_the_total_directly(self):
        # expenses over 24 months instead of 30: 40,000 x 2 = 80,000.
        self.assertAlmostEqual(
            cost_for_term(250_000.0, 2, 40_000.0, grace_months=6, expense_months=24), 580_000.0, places=2
        )
        # a negotiated 480,000 for the term in place of 500,000.
        self.assertAlmostEqual(
            cost_for_term(250_000.0, 2, 40_000.0, grace_months=6, rent_for_term=480_000.0), 580_000.0, places=2
        )
        self.assertAlmostEqual(
            cost_for_term(250_000.0, 2, 40_000.0, grace_months=6, expense_adjustment=5_000.0), 605_000.0, places=2
        )

    def test_with_no_grace_the_annual_cost_is_what_it_always_was(self):
        """The property that lets this change go in without moving one
        existing figure: rent plus expenses, whatever the number of years."""
        for years in (1, DEFAULT_CONTRACT_YEARS, 5):
            months = costing_term_months(years, 0)
            self.assertAlmostEqual(annualised(cost_for_term(250_000.0, years, 40_000.0), months), 290_000.0, places=2)

    def test_rent_free_months_make_the_year_cheaper(self):
        # 600,000 over 30 months = 240,000 a year, against 290,000 without grace.
        self.assertAlmostEqual(annualised(600_000.0, 30.0), 240_000.0, places=2)


@tagged("post_install", "-at_install")
class TestUnitCosting(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Costing Owner"})

    def _deal(self, **kw):
        """Two 500 sq ft flats and a 1,000 sq ft shop; 250,000 a year for two
        years with six months free; 40,000 a year to run.

        Term 30 months. Cost for the term 600,000. 2,000 sq ft, so 300 a
        square foot. 240,000 a year.
        """
        values = {
            "name": "Costing Tower",
            "landlord_id": self.landlord.id,
            "indicative_annual_rent": 300_000.0,
            "proposed_annual_cost": 250_000.0,
            "contract_years": 2.0,
            "grace_months": 6.0,
            "operating_cost_ids": [(0, 0, {"category": "dewa", "annual_amount": 40_000.0})],
            "unit_line_ids": [
                (0, 0, {"name": "101", "unit_type": "1br", "area_sqft": 500.0}),
                (0, 0, {"name": "102", "unit_type": "1br", "area_sqft": 500.0}),
                (0, 0, {"name": "S1", "unit_type": "shop", "area_sqft": 1_000.0}),
            ],
        }
        values.update(kw)
        return self.env["c2p.property.opportunity"].create(values)

    def _line(self, deal, name):
        return deal.unit_line_ids.filtered(lambda line: line.name == name)

    def test_the_building_is_costed_over_its_term(self):
        deal = self._deal()
        self.assertEqual(deal.costing_term_months, 30.0)
        self.assertAlmostEqual(deal.term_total_cost, 600_000.0, places=2)
        self.assertAlmostEqual(deal.cost_per_sqft, 300.0, places=4)
        self.assertAlmostEqual(deal.annual_total_cost, 240_000.0, places=2)

    def test_a_new_record_costs_what_it_did_before_the_term_existed(self):
        """No terms typed: three years, no grace. Landlord rent plus running
        costs - the figure every earlier test in this module asserts."""
        deal = self._deal(contract_years=DEFAULT_CONTRACT_YEARS, grace_months=0.0)
        self.assertAlmostEqual(deal.annual_total_cost, 290_000.0, places=2)

    def test_a_unit_carries_its_share_by_area(self):
        """500 sq ft x 300 = 150,000 for the term; over 2.5 years, 60,000 a
        year; 5,000 a month; plus 20%, 6,000 a month to ask."""
        flat = self._line(self._deal(), "101")
        self.assertAlmostEqual(flat.cost_for_term, 150_000.0, places=2)
        self.assertAlmostEqual(flat.annual_cost, 60_000.0, places=2)
        self.assertAlmostEqual(flat.monthly_cost, 5_000.0, places=2)
        self.assertAlmostEqual(flat.asking_rent_monthly, 6_000.0, places=2)
        self.assertAlmostEqual(flat.asking_rent_annual, 72_000.0, places=2)
        self.assertAlmostEqual(flat.area_sqm, 46.45, places=2)

    def test_the_units_together_carry_the_whole_building(self):
        """The check the workbook cannot make: the rows add up to the total.
        60,000 + 60,000 + 120,000 = 240,000."""
        deal = self._deal()
        self.assertAlmostEqual(deal.unit_cost_total, deal.annual_total_cost, places=2)
        self.assertAlmostEqual(deal.unallocated_cost, 0.0, places=2)

    def test_awkward_areas_still_add_up_to_the_building(self):
        """Seven units of 650, 420 and 900 sq ft over 39 months divide into
        nothing round. Costed from the rate as shown - four decimal places -
        they came to three fils less than the building, and the screen
        reported a cost that no unit carried."""
        areas = [650.0, 650.0, 420.0, 650.0, 650.0, 420.0, 900.0]
        deal = self._deal(
            proposed_annual_cost=300_000.0,
            contract_years=3.0,
            grace_months=3.0,
            operating_cost_ids=[(0, 0, {"category": "dewa", "annual_amount": 69_000.0})],
            unit_line_ids=[
                (0, 0, {"name": f"U{number}", "unit_type": "1br", "area_sqft": area})
                for number, area in enumerate(areas, start=1)
            ],
        )
        self.assertAlmostEqual(deal.unit_cost_total, deal.annual_total_cost, delta=0.07)
        self.assertEqual(deal.unallocated_cost, 0.0)

    def test_the_building_result_is_the_foot_of_the_sheet(self):
        """Income 72,000 + 72,000 + 144,000 = 288,000. Cost 240,000. Profit
        48,000, a sixth of income. Break-even at 240/288 = 83.3%."""
        deal = self._deal()
        self.assertAlmostEqual(deal.budget_income, 288_000.0, places=2)
        self.assertAlmostEqual(deal.budget_profit, 48_000.0, places=2)
        self.assertAlmostEqual(deal.budget_profit_pct, 100.0 / 6.0, places=4)
        self.assertAlmostEqual(deal.budget_breakeven_pct, 240.0 / 288.0 * 100.0, places=4)
        self.assertAlmostEqual(deal.avg_rent_per_apartment, 72_000.0, places=2)
        self.assertAlmostEqual(deal.avg_cost_per_unit, 80_000.0, places=2)

    def test_the_margin_is_the_one_field_there_already_was(self):
        """One markup, not two. The sheets use 20% on some buildings and 10%
        on others; it is the record's existing target margin."""
        deal = self._deal(target_margin_pct=10.0)
        self.assertAlmostEqual(self._line(deal, "101").asking_rent_annual, 66_000.0, places=2)

    def test_a_market_rent_is_budgeted_in_place_of_the_asking_rent(self):
        deal = self._deal()
        shop = self._line(deal, "S1")
        shop.market_rent = 150_000.0
        self.assertAlmostEqual(shop.budget_rent, 150_000.0, places=2)
        self.assertAlmostEqual(shop.budget_margin, 30_000.0, places=2)
        self.assertAlmostEqual(deal.budget_income, 294_000.0, places=2)

    def test_a_typed_cost_replaces_the_area_and_the_gap_is_shown(self):
        """The workbook costs shops at flat figures, and on one sheet the
        typed costs add up to less than the building's. There the difference
        is invisible. 240,000 - (60,000 + 60,000 + 100,000) = 20,000."""
        deal = self._deal()
        shop = self._line(deal, "S1")
        shop.typed_annual_cost = 100_000.0
        self.assertAlmostEqual(shop.annual_cost, 100_000.0, places=2)
        self.assertAlmostEqual(shop.cost_for_term, 250_000.0, places=2)
        self.assertAlmostEqual(deal.unallocated_cost, 20_000.0, places=2)

    def test_the_two_extra_prices_change_no_total(self):
        deal = self._deal()
        before = (deal.budget_income, deal.annual_total_cost)
        deal.write({"vacant_discount_pct": 5.0, "fixed_rent_reduction": 2_000.0})
        flat = self._line(deal, "101")
        self.assertAlmostEqual(flat.rent_less_vacant_discount, 68_400.0, places=2)
        self.assertAlmostEqual(flat.rent_less_fixed, 70_000.0, places=2)
        self.assertEqual((deal.budget_income, deal.annual_total_cost), before)

    def test_a_cost_line_added_later_moves_every_unit(self):
        """A stored figure with an incomplete dependency goes stale silently.
        Another 20,000 a year is 50,000 over the term, 25 a square foot."""
        deal = self._deal()
        self.env["c2p.operating.cost.line"].create(
            {"category": "cleaning", "annual_amount": 20_000.0, "opportunity_id": deal.id}
        )
        self.assertAlmostEqual(deal.cost_per_sqft, 325.0, places=4)
        self.assertAlmostEqual(self._line(deal, "101").annual_cost, 65_000.0, places=2)

    def test_a_contract_of_no_length_is_refused(self):
        with self.assertRaises(ValidationError):
            self._deal(contract_years=0.0)

    def test_a_negative_cost_is_refused(self):
        deal = self._deal()
        with self.assertRaises(ValidationError):
            self._line(deal, "S1").typed_annual_cost = -1.0

    def test_the_costing_summary_prints(self):
        """A template error surfaces only when somebody presses Print. This
        renders it, with a unit row and the building result on it."""
        deal = self._deal(cost_note="Recommended at the asking rents.")
        html = self.env["ir.actions.report"]._render_qweb_html(f"{MODULE}.report_costing_summary", deal.ids)[0]
        text = html.decode() if isinstance(html, bytes) else str(html)
        for expected in ("Costing Summary for Management", "Costing Tower", "Recommended at the asking rents.", "S1"):
            self.assertIn(expected, text)
        # The two percentages were blank on the first print: Odoo 20 renders
        # nothing for `t-esc` and says nothing about it. 48/288 and 240/288.
        self.assertIn("16.7", text)
        self.assertIn("83.3", text)


@tagged("post_install", "-at_install")
class TestTheCostingReachesTheBuilding(BdmWorkflowCase):
    """Conversion, through the same buttons and users as the workflow tests."""

    def _costed_and_converted(self):
        opp = self._detailed()
        for number, line in enumerate(opp.unit_line_ids, start=1):
            line.write({"kitchen": "closed", "bathrooms": 1, "balconies": 1, "dewa_no": f"30{number:06d}"})
        opp.action_send_to_finance()
        opp.with_user(self.finance).write(
            {"proposed_annual_cost": 250_000.0, "contract_years": 2.0, "grace_months": 6.0}
        )
        opp.with_user(self.finance).action_return_costing()
        opp.action_send_to_management()
        return self._carry_to_handover(opp)

    def test_the_units_are_created_with_what_the_sheet_knew(self):
        """Kitchen, bathrooms, balconies and the DEWA premise number were on
        Business Development's sheet and typed again on each unit."""
        opp = self._costed_and_converted()
        for line in opp.unit_line_ids:
            unit = line.unit_id
            self.assertTrue(unit, "each row is tied to the unit it became")
            self.assertEqual(unit.building_id, opp.building_id)
            self.assertEqual((unit.kitchen, unit.bathrooms, unit.balconies), ("closed", 1, 1))
            self.assertEqual(unit.dewa_no, line.dewa_no)
            self.assertAlmostEqual(unit.market_rent, line.budget_rent, places=2)
            self.assertGreater(unit.market_rent, 0.0)

    def test_the_head_lease_takes_the_term_that_was_costed(self):
        """It was three years whatever had been agreed. Two years and six
        months free is a thirty-month term with six months of grace."""
        opp = self._costed_and_converted()
        lease = opp.head_lease_id
        today = fields.Date.context_today(opp)
        self.assertEqual(lease.date_end, fields.Date.add(today, months=30))
        self.assertEqual(lease.grace_months, 6.0)

    def test_budget_against_actual_starts_with_nothing_let(self):
        opp = self._costed_and_converted()
        self.assertEqual(opp.units_not_let, len(opp.unit_line_ids))
        self.assertEqual(opp.actual_income, 0.0)
        self.assertAlmostEqual(opp.income_variance, -opp.budget_income, places=2)

    def test_a_let_unit_shows_its_rent_against_the_budget(self):
        opp = self._costed_and_converted()
        line = opp.unit_line_ids[0]
        tenant = self.env["res.partner"].create({"name": "Costing Tenant"})
        # Conversion does not give the building its analytic account, and
        # BR-018 will not release a unit without one. Supplied here as the
        # other fixtures supply it; who creates it after a conversion is a
        # gap in the workflow, noted in NS-010 and not papered over there.
        account = building_vals(self.env, "NS010")["analytic_account_id"]
        opp.building_id.sudo().analytic_account_id = account
        line.unit_id.sudo().action_release()
        lease = self.env["c2p.lease"].create(
            {
                "unit_id": line.unit_id.id,
                "tenant_id": tenant.id,
                "date_start": "2027-01-01",
                "date_end": "2027-12-31",
                "annual_rent": line.budget_rent + 1_000.0,
                "cheque_count": "1",
            }
        )
        self.assertEqual(line.actual_rent, 0.0, "a tenancy that has not started earns nothing")
        line.unit_id.sudo()._set_state("occupied")
        line.unit_id.sudo().current_lease_id = lease
        line.invalidate_recordset()
        opp.invalidate_recordset()
        self.assertAlmostEqual(line.actual_rent, line.budget_rent + 1_000.0, places=2)
        self.assertAlmostEqual(line.rent_variance, 1_000.0, places=2)
        self.assertEqual(opp.units_not_let, len(opp.unit_line_ids) - 1)

    def test_the_costing_rows_are_closed_once_the_units_exist(self):
        """The list was already closed after conversion. The costing cells on
        it must be too, or the budget could be rewritten to match the actual."""
        opp = self._costed_and_converted()
        with self.assertRaises(UserError):
            opp.unit_line_ids[0].market_rent = 1.0
