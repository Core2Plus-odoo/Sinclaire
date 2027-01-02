"""NS-046: the charges of the client's Tenant Quotation form, and the form itself.

Client points of 2 Jan 2027, Leasing 1, 3, 4 and 13: commission and its VAT,
VAT on commercial rent, the Ejari fee, an admin fee, an advance, the expected
move-in date and the building on the enquiry.
"""

from datetime import date

from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import building_vals


@tagged("post_install", "-at_install")
class TestTenantQuotation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        owner = cls.env["res.partner"].create({"name": "Quotation Landlord"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "QTN", owner_id=owner.id))
        units = cls.env["c2p.unit"].create(
            [
                {
                    "name": name,
                    "building_id": cls.building.id,
                    "unit_type": unit_type,
                    "floor": "1",
                    "area_sqft": 800.0,
                    "market_rent": 90000.0,
                    "dewa_no": dewa,
                }
                for name, unit_type, dewa in (("101", "1br", "2600001"), ("S1", "shop", "2600002"))
            ]
        )
        units.sudo().action_release()
        cls.flat, cls.shop = units
        # The rate is Accounting's, so the test gives Accounting one: 5%.
        cls.tax = cls.env["account.tax"].create(
            {"name": "Quotation VAT 5%", "amount": 5.0, "amount_type": "percent", "type_tax_use": "sale"}
        )
        cls.env.company.account_sale_tax_id = cls.tax
        product = cls.env.ref("c2p_property_lease.product_commercial_rent")
        product.taxes_id = [(6, 0, cls.tax.ids)]
        cls.agent = new_test_user(
            cls.env,
            login="quotation_agent",
            groups="c2p_property_lease.group_property_user,sales_team.group_sale_salesman",
            name="Quotation Agent",
        )

    def _lead(self, unit, **kw):
        vals = {
            "name": "Quotation enquiry",
            "type": "opportunity",
            "contact_name": "Quoted Person",
            "c2p_unit_id": unit.id,
            "c2p_offer_rent": 90000.0,
            "c2p_offer_cheques": "4",
        }
        vals.update(kw)
        return self.env["crm.lead"].with_user(self.agent).create(vals)

    def test_a_residential_quotation_charges_commission_and_vat_on_it_only(self):
        lead = self._lead(self.flat, c2p_admin_fee=500.0)
        self.assertEqual(lead.c2p_building_id, self.building)
        self.assertAlmostEqual(lead.c2p_offer_commission, 4500.0, 2)
        self.assertAlmostEqual(lead.c2p_commission_vat, 225.0, 2)
        self.assertAlmostEqual(lead.c2p_rent_vat, 0.0, 2)
        # 22,500 rent + 4,500 deposit + 4,500 commission + 225 VAT + 250 Ejari + 500 admin
        self.assertAlmostEqual(lead.c2p_first_payment_total, 32475.0, 2)

    def test_a_commercial_quotation_adds_vat_to_the_rent(self):
        lead = self._lead(self.shop)
        self.assertTrue(lead.c2p_is_commercial)
        self.assertAlmostEqual(lead.c2p_rent_vat, 4500.0, 2)
        rows = lead._c2p_quotation_rows()
        self.assertAlmostEqual(sum(r["vat"] for r in rows), lead.c2p_rent_vat, 2)
        # 22,500 + 1,125 VAT + 4,500 + 4,500 + 225 + 250
        self.assertAlmostEqual(lead.c2p_first_payment_total, 33100.0, 2)

    def test_a_typed_commission_stands_until_the_rent_changes(self):
        """The client asked that the computed amounts can be edited."""
        lead = self._lead(self.flat)
        lead.c2p_offer_commission = 3000.0
        self.assertAlmostEqual(lead.c2p_commission_vat, 150.0, 2)
        lead.c2p_admin_fee = 100.0
        self.assertAlmostEqual(lead.c2p_offer_commission, 3000.0, 2)
        lead.c2p_offer_rent = 100000.0
        self.assertAlmostEqual(lead.c2p_offer_commission, 5000.0, 2)

    def test_an_advance_comes_off_the_first_payment(self):
        lead = self._lead(self.flat, c2p_advance_amount=5000.0)
        self.assertAlmostEqual(lead.c2p_balance_on_signing, lead.c2p_first_payment_total - 5000.0, 2)

    def test_the_tenancy_starts_from_what_was_quoted(self):
        lead = self._lead(
            self.flat, c2p_offer_rent=84000.0, c2p_offer_cheques="6", c2p_expected_move_in=date(2027, 3, 1)
        )
        lead.action_create_tenancy()
        lease = lead.sudo().c2p_lease_ids
        self.assertAlmostEqual(lease.annual_rent, 84000.0, 2)
        self.assertEqual(lease.cheque_count, "6")
        self.assertAlmostEqual(lease.security_deposit, 4200.0, 2)
        self.assertAlmostEqual(lease.commission, 4200.0, 2)
        self.assertEqual(lease.date_start, date(2027, 3, 1))

    def test_the_form_prints_the_breakdown_and_both_payees(self):
        broker = self.env["res.partner"].create({"name": "Quotation Broker Co"})
        self.env.company.c2p_commission_payee_id = broker
        lead = self._lead(self.flat, c2p_admin_fee=500.0, c2p_expected_move_in=date(2027, 3, 1))
        html = (
            self.env["ir.actions.report"]
            .with_user(self.agent)
            ._render_qweb_html("c2p_property_lease.report_tenant_quotation_form", lead.ids)[0]
        )
        text = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn("Quotation Broker Co", text)
        self.assertIn(self.env.company.name, text)
        self.assertIn("32,475", text)
        self.assertIn("225", text)
        self.assertIn("01 June 2027", text)  # the second of four cheques, three months on
