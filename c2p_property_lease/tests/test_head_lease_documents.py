"""NS-045: the head lease agreement and its payment schedule print from the deal.

The client's acquisition pack has five documents (ODOO CRM POINTS, Business
Development, point 6). Three printed already; these are the other two. Each
test asserts a value only the record could have produced, because a v20 report
with every expression missing still renders its headings (the t-esc lesson).
"""

from datetime import date

from odoo.tests import tagged

from ..models.head_lease import CHEQUE_PLAN
from ..models.head_lease import LANDLORD_CHEQUE_OPTIONS
from .test_bdm_workflow import BdmWorkflowCase

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestHeadLeaseDocuments(BdmWorkflowCase):
    def _deal(self, **kw):
        opp = self._lead()
        values = {
            "proposed_annual_cost": 250_000.0,
            "contract_years": 1.0,
            "grace_months": 0.0,
            "lease_start_date": date(2027, 2, 1),
            "landlord_cheque_count": "4",
        }
        values.update(kw)
        opp.sudo().write(values)
        return opp

    def _render(self, report, opp):
        html = self.env["ir.actions.report"].with_user(self.bd)._render_qweb_html(f"{MODULE}.{report}", opp.ids)[0]
        return html.decode() if isinstance(html, bytes) else str(html)

    def test_the_schedule_rows_sum_to_the_rent_for_the_term_exactly(self):
        """Every yearly cheque count the head lease offers, on a rent that does
        not divide evenly: the last cheque takes the rounding."""
        for key, _label in LANDLORD_CHEQUE_OPTIONS:
            opp = self._deal(proposed_annual_cost=100_000.01, landlord_cheque_count=key)
            rows = opp._landlord_payment_schedule()
            self.assertEqual(len(rows), int(key), key)
            self.assertAlmostEqual(sum(r["amount"] for r in rows), opp.rent_for_term, 2, key)

    def test_a_two_year_term_has_two_years_of_cheques(self):
        opp = self._deal(contract_years=2.0, landlord_cheque_count="4")
        rows = opp._landlord_payment_schedule()
        self.assertEqual(len(rows), 8)
        self.assertAlmostEqual(sum(r["amount"] for r in rows), 500_000.0, 2)

    def test_the_cheque_options_are_the_head_leases_own(self):
        """One list for the acquisition and the head lease, keyed as the
        months-per-cheque plan is. A second list typed on the acquisition is
        this module's recurring defect."""
        self.assertEqual({int(key) for key, _label in LANDLORD_CHEQUE_OPTIONS}, set(CHEQUE_PLAN))
        opp_field = self.env["c2p.property.opportunity"]._fields["landlord_cheque_count"]
        lease_field = self.env["c2p.head.lease"]._fields["cheque_count"]
        self.assertEqual(opp_field.selection, lease_field.selection)

    def test_the_agreement_ends_the_term_after_it_starts(self):
        opp = self._deal(contract_years=1.0, grace_months=2.0)
        self.assertEqual(opp.lease_end_date, date(2028, 4, 1))

    def test_the_payment_schedule_prints_the_instalments_and_the_security_cheque(self):
        opp = self._deal()
        text = self._render("report_payment_schedule", opp)
        self.assertIn(opp.plot_no, text)
        self.assertIn("Workflow Owner", text)
        self.assertIn("62,500", text)  # 250,000 in four cheques
        self.assertIn("Instalment 4 of 4", text)
        self.assertIn("12,500", text)  # the 5% undated security cheque
        self.assertIn("sixty-two thousand, five hundred", text)

    def test_the_head_lease_agreement_prints_the_deal(self):
        opp = self._deal()
        text = self._render("report_head_lease_agreement", opp)
        self.assertIn(opp.plot_no, text)
        self.assertIn("Workflow Owner", text)
        self.assertIn("250,000", text)
        self.assertIn("two hundred and fifty thousand", text)
        self.assertIn("4 Cheques", text)
        self.assertIn("Article Eighteen", text)
