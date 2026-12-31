"""NS-040: the management-contract letter prints from the building and from the
signatory the company holds, not from code.

The signatory and the Emirates ID are company configuration - a name does not
belong in code, and the EID never reaches this public repository. The test sets
an obviously-fake EID and asserts it renders, so the mechanism is proven without
a real one.
"""

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import building_vals

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestManagementContract(TransactionCase):
    def test_the_letter_prints_the_building_owner_and_the_company_signatory(self):
        """NS-040. The letter shows the building and its municipality number, the
        owner, the owner number, and the signatory and EID the company holds -
        each a value only the data produces, not a heading."""
        self.env.company.write(
            {
                "c2p_authorised_signatory_id": self.env.user.id,
                "c2p_signatory_eid": "784-FAKE-0000000-0",
                "c2p_trade_licence": "TL-TEST-999",
            }
        )
        owner = self.env["res.partner"].create({"name": "Budoor Owner"})
        building = self.env["c2p.building"].create(
            building_vals(
                self.env,
                "MKC",
                name="Management Tower",
                owner_id=owner.id,
                municipality_no="645-MKC",
                dld_owner_no="OWN-5521",
            )
        )
        html = self.env["ir.actions.report"]._render_qweb_html(f"{MODULE}.report_management_contract", building.ids)[0]
        text = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn("Management Tower", text)
        self.assertIn("645-MKC", text)
        self.assertIn("Budoor Owner", text)
        self.assertIn(self.env.user.name, text)
        self.assertIn("784-FAKE-0000000-0", text)
        self.assertIn("OWN-5521", text)
        self.assertIn("TL-TEST-999", text)
