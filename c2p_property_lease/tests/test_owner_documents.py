"""NS-039: the owner-facing documents print from the opportunity's own data.

Each test asserts a value only the record could have produced - the plot, the
owner, the 400,000 indicative rent - not just a heading, because a v20 report
with every t-field missing still renders its headings (the t-esc lesson).
"""

from odoo.tests import tagged

from .test_bdm_workflow import BdmWorkflowCase

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestOwnerDocuments(BdmWorkflowCase):
    def _render(self, report):
        opp = self._lead()
        html = self.env["ir.actions.report"].with_user(self.bd)._render_qweb_html(f"{MODULE}.{report}", opp.ids)[0]
        return opp, (html.decode() if isinstance(html, bytes) else str(html))

    def test_the_management_offer_prints_the_deal_and_the_fixed_fee(self):
        """NS-039. The LOI shows the plot, the owner and the 400,000 indicative
        rent from the record, and the fee that is fixed in the wording (3%)."""
        opp, text = self._render("report_management_offer")
        self.assertIn(opp.plot_no, text)
        self.assertIn("Workflow Owner", text)
        self.assertIn("400,000", text)
        self.assertIn("3%", text)

    def test_the_ejari_noc_names_the_owner_and_addresses_rera(self):
        opp, text = self._render("report_ejari_noc")
        self.assertIn("Workflow Owner", text)
        self.assertIn(opp.plot_no, text)
        self.assertIn("RERA", text)

    def test_the_signage_noc_names_the_plot_and_location(self):
        opp, text = self._render("report_signage_noc")
        self.assertIn(opp.plot_no, text)
        self.assertIn("Al Karama", text)
