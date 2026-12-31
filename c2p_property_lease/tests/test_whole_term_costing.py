"""NS-031: the costing shown per year and for the whole agreed term, side by side.

The client's Unit Costing workbook reads every costing line twice — once a
year, once for the whole agreed term ("TOTAL RENT 3.3 YEARS" beside the annual
rent). The acquisition screen showed only the per-year figures; the Whole Term
tab adds the term column beside them. The term halves — `rent_for_term` and
`expenses_for_term` — are split out of `cost_for_term` rather than computed
afresh, so the two columns cannot drift from the total they sum to. That is the
recurring defect this repository keeps hitting: two structures that must agree
about a set of values, with nothing asserting it.

`TestTheTermHalvesSumToTheTotal` is that assertion, at the helper level and on
the screen. It fails against the old behaviour, where `term_rent` and
`term_expenses` did not exist and the opportunity carried no `rent_for_term`,
`expenses_for_term` or `cost_per_sqft_annual`.

The figures are invented round numbers. BRD §9.2.4 and hard rule 4 keep the
source workbooks out of this public repository; the arithmetic is the client's,
the numbers are not.

Runs in CI only.
"""

from odoo.addons.c2p_property_lease.models.operating_cost import annualised
from odoo.addons.c2p_property_lease.models.operating_cost import cost_for_term
from odoo.addons.c2p_property_lease.models.operating_cost import term_expenses
from odoo.addons.c2p_property_lease.models.operating_cost import term_rent
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestTheTermHalvesAreTheTotal(TransactionCase):
    """The split, as pure functions. No database needed for the maths."""

    # contract years, rent-free months, expense months, rent override, expense
    # adjustment: a spread that exercises grace, a shorter expense count than
    # the term (the workbook's 40-vs-39 quirk), a negotiated term rent, and an
    # adjustment, so the identity below is checked where the two halves differ
    # most from a plain multiply.
    GRID = [
        (3.0, 0.0, 0.0, 0.0, 0.0),
        (3.0, 3.0, 0.0, 0.0, 0.0),
        (5.0, 3.0, 0.0, 0.0, 0.0),
        (3.25, 3.0, 40.0, 0.0, 0.0),
        (3.0, 3.0, 0.0, 3_000_000.0, 0.0),
        (3.0, 3.0, 0.0, 0.0, 25_000.0),
    ]

    def test_cost_for_term_is_exactly_its_two_halves(self):
        """The reason the halves exist: `cost_for_term` is now defined as their
        sum, so a Whole Term column that reads the halves and a total that reads
        `cost_for_term` cannot disagree. Walked over the grid because one worked
        example would not catch a half that drifts only when grace is in play."""
        for years, grace, exp_m, rent_over, exp_adj in self.GRID:
            with self.subTest(years=years, grace=grace):
                rent = term_rent(1_100_000.0, years, rent_over)
                exp = term_expenses(74_500.0, years, grace, exp_m, exp_adj)
                total = cost_for_term(
                    1_100_000.0,
                    years,
                    74_500.0,
                    grace_months=grace,
                    expense_months=exp_m,
                    rent_for_term=rent_over,
                    expense_adjustment=exp_adj,
                )
                self.assertAlmostEqual(rent + exp, total, places=4)

    def test_term_rent_is_the_annual_rent_over_the_contract_years(self):
        self.assertAlmostEqual(term_rent(1_100_000.0, 3.0), 3_300_000.0, places=2)

    def test_a_negotiated_term_rent_wins_over_the_multiply(self):
        """OD-29: some buildings have a term total agreed with the owner that is
        not the annual rent times the years. The override is that total."""
        self.assertAlmostEqual(term_rent(1_100_000.0, 3.0, 3_000_000.0), 3_000_000.0, places=2)

    def test_term_expenses_run_the_whole_term_unless_a_month_count_is_given(self):
        """Three free months in a three-year contract is a 39-month term, and
        the expenses run all 39. The workbook's 40-month count is the exception,
        entered as `expense_months`."""
        self.assertAlmostEqual(term_expenses(74_500.0, 3.0, 3.0), 74_500.0 * 39.0 / 12.0, places=2)
        self.assertAlmostEqual(term_expenses(74_500.0, 3.0, 3.0, 40.0), 74_500.0 * 40.0 / 12.0, places=2)


@tagged("post_install", "-at_install")
class TestTheWholeTermTabOnTheScreen(TransactionCase):
    """The fields the Whole Term tab reads, on the opportunity itself."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Whole Term Owner"})

    _seq = 0

    def _opportunity(self, **kw):
        type(self)._seq += 1
        values = {
            "name": f"Whole Term Tower {self._seq}",
            "landlord_id": self.landlord.id,
            "location": "Karama",
            "apartment_count": 24,
            "indicative_annual_rent": 1_500_000.0,
            "proposed_annual_cost": 1_100_000.0,
            "contract_years": 3.0,
            "grace_months": 3.0,
        }
        values.update(kw)
        opp = self.env["c2p.property.opportunity"].create(values)
        # One operating-cost line so the expense half is not zero.
        self.env["c2p.operating.cost.line"].create(
            {"category": "dewa", "annual_amount": 74_500.0, "opportunity_id": opp.id}
        )
        opp.invalidate_recordset()
        return opp

    def test_the_two_term_halves_sum_to_the_term_total(self):
        """The whole-term column, read line by line, is the total the screen
        also shows. The derive-don't-type assertion, on the record."""
        opp = self._opportunity()
        self.assertAlmostEqual(opp.rent_for_term + opp.expenses_for_term, opp.term_total_cost, places=2)

    def test_the_term_rent_is_the_annual_cost_over_the_contract_years(self):
        """The per-year figure beside it is `proposed_annual_cost`; the term is
        that times the years. 1,100,000 over three years is 3,300,000."""
        opp = self._opportunity()
        self.assertAlmostEqual(opp.rent_for_term, 3_300_000.0, places=2)

    def test_the_term_expenses_are_the_annual_expenses_over_the_whole_term(self):
        """Three free months make a 39-month term, and the expenses run all of
        it: 74,500 a year over 39 months."""
        opp = self._opportunity()
        self.assertAlmostEqual(opp.costing_term_months, 39.0, places=6)
        self.assertAlmostEqual(opp.expenses_for_term, 74_500.0 * 39.0 / 12.0, places=2)

    def test_the_annual_total_is_the_term_total_spread_over_the_term(self):
        """The per-year "Total cost" on the tab is `annual_total_cost`, the same
        figure the main costing tab shows as Cost Per Year. It is the term total
        annualised over the ownership months, free months included — which is
        why it is below the nominal annual rent plus running cost, and the free
        months are shown on the tab so that gap is explained."""
        opp = self._opportunity()
        self.assertAlmostEqual(
            opp.annual_total_cost, annualised(opp.term_total_cost, opp.costing_term_months), places=2
        )

    def test_the_cost_per_sqft_columns_are_the_totals_over_the_area(self):
        """Each column's cost per sq ft is that column's total over the listed
        area — the term figure the workbook carries, and its per-year twin."""
        opp = self._opportunity()
        # Two units give the opportunity a listed area to divide by.
        for name, area in (("WT-1", 500.0), ("WT-2", 400.0)):
            self.env["c2p.property.opportunity.unit"].create(
                {"opportunity_id": opp.id, "name": name, "unit_type": "studio", "area_sqft": area}
            )
        opp.invalidate_recordset()
        self.assertAlmostEqual(opp.listed_area_sqft, 900.0, places=2)
        self.assertAlmostEqual(opp.cost_per_sqft, opp.term_total_cost / 900.0, places=4)
        self.assertAlmostEqual(opp.cost_per_sqft_annual, opp.annual_total_cost / 900.0, places=4)

    def test_a_negotiated_term_rent_flows_to_the_term_column(self):
        """OD-29 again, on the record: the override replaces the multiply in the
        term rent, and the halves still sum to the total."""
        opp = self._opportunity(term_rent_override=3_000_000.0)
        self.assertAlmostEqual(opp.rent_for_term, 3_000_000.0, places=2)
        self.assertAlmostEqual(opp.rent_for_term + opp.expenses_for_term, opp.term_total_cost, places=2)
