"""NS-048: the tenant-side documents print from the tenancy.

Client points of 2 Jan 2027, Leasing 5, 9 and 11. Each test asserts a value
only the record could have produced, not a heading (the t-esc lesson).
"""

from datetime import date

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import building_vals

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestTenantDocuments(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        owner = cls.env["res.partner"].create({"name": "Documents Landlord"})
        cls.tenant = cls.env["res.partner"].create(
            {"name": "Documents Tenant", "email": "tenant.docs@example.com", "phone": "0500000001"}
        )
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "DOC", owner_id=owner.id))
        units = cls.env["c2p.unit"].create(
            [
                {
                    "name": name,
                    "building_id": cls.building.id,
                    "unit_type": unit_type,
                    "floor": "1",
                    "area_sqft": 812.0,
                    "market_rent": 90000.0,
                    "dewa_no": dewa,
                }
                for name, unit_type, dewa in (("DOC-101", "1br", "2800001"), ("DOC-S1", "shop", "2800002"))
            ]
        )
        units.sudo().action_release()
        cls.flat, cls.shop = units

    def _lease(self, unit, **kw):
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": unit.id,
            "date_start": date(2027, 3, 1),
            "date_end": date(2028, 2, 29),
            "annual_rent": 90000.0,
            "cheque_count": "4",
            "security_deposit": 4500.0,
            "dewa_no": unit.dewa_no,
        }
        vals.update(kw)
        return self.env["c2p.lease"].create(vals)

    def _render(self, report, record):
        html = self.env["ir.actions.report"]._render_qweb_html(f"{MODULE}.{report}", record.ids)[0]
        return html.decode() if isinstance(html, bytes) else str(html)

    def test_the_particulars_carry_what_the_official_contract_asks_for(self):
        text = self._render("report_tenancy_particulars", self._lease(self.flat))
        for value in ("Documents Landlord", "Documents Tenant", "tenant.docs@example.com", "DOC-101", "2800001"):
            self.assertIn(value, text)
        self.assertIn("812", text)
        self.assertIn("90,000", text)
        self.assertIn("4,500", text)
        self.assertIn("Residential", text)

    def test_the_addendum_prints_the_buildings_wording_for_the_kind_of_unit(self):
        self.building.addendum_residential = "<ol><li>Flat clause about balconies.</li></ol>"
        self.building.addendum_commercial = "<ol><li>Shop clause about signage.</li></ol>"
        flat = self._render("report_tenancy_addendum", self._lease(self.flat))
        self.assertIn("Flat clause about balconies", flat)
        self.assertNotIn("Shop clause", flat)
        shop = self._render("report_tenancy_addendum", self._lease(self.shop))
        self.assertIn("Shop clause about signage", shop)
        self.assertNotIn("Flat clause", shop)

    def test_a_shop_falls_back_to_the_residential_wording(self):
        self.building.addendum_residential = "<p>Only wording on file.</p>"
        self.building.addendum_commercial = False
        self.assertIn("Only wording on file", self._render("report_tenancy_addendum", self._lease(self.shop)))

    def test_a_building_with_no_wording_says_so(self):
        self.building.addendum_residential = False
        self.assertIn("No addendum wording", self._render("report_tenancy_addendum", self._lease(self.flat)))

    def test_the_move_in_permit_and_the_acknowledgement_name_the_tenancy(self):
        lease = self._lease(self.flat, ejari_no="EJ-DOC-1")
        permit = self._render("report_move_in_permit", lease)
        for value in ("Documents Tenant", "DOC-101", "0500000001", "EJ-DOC-1", "2800001"):
            self.assertIn(value, permit)
        receipt = self._render("report_key_acknowledgement", lease)
        self.assertIn("Documents Tenant", receipt)
        self.assertIn("DOC-101", receipt)

    def test_the_move_out_request_prints_its_dates(self):
        lease = self._lease(self.flat)
        lease._activate_as_loaded()
        request = self.env["c2p.lease.moveout"].create(
            {"lease_id": lease.id, "move_out_date": date(2027, 9, 30), "inspection_date": date(2027, 9, 28)}
        )
        text = self._render("report_move_out_request", request)
        self.assertIn("Documents Tenant", text)
        self.assertIn("DOC-101", text)
        self.assertIn("09/30/2027", text)
        self.assertIn("09/28/2027", text)
