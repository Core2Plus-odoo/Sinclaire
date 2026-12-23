"""BR-037: an enquiry becomes a tenancy without anybody typing it again."""

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import building_vals


@tagged("post_install", "-at_install")
class TestLeadToTenancy(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        owner = cls.env["res.partner"].create({"name": "Lead Landlord"})
        building = cls.env["c2p.building"].create(building_vals(cls.env, "LDT", owner_id=owner.id))
        cls.unit = cls.env["c2p.unit"].create(
            {
                "name": "201",
                "building_id": building.id,
                "unit_type": "1br",
                "floor": "2",
                "area_sqft": 800.0,
                "market_rent": 90000.0,
                "dewa_no": "2500001",
            }
        )
        cls.unit.sudo().action_release()
        cls.agent = new_test_user(
            cls.env,
            login="lead_agent",
            groups="c2p_property_lease.group_property_user,sales_team.group_sale_salesman",
            name="Lead Agent",
        )

    def _lead(self, **kw):
        vals = {"name": "1BR enquiry", "type": "opportunity", "contact_name": "Enquiring Person"}
        vals.update(kw)
        return self.env["crm.lead"].with_user(self.agent).create(vals)

    def test_the_tenancy_carries_the_person_the_unit_and_the_rent(self):
        lead = self._lead(c2p_unit_id=self.unit.id)
        lead.action_create_tenancy()
        lease = lead.c2p_lease_ids
        self.assertEqual(lease.state, "draft")
        self.assertEqual(lease.unit_id, self.unit)
        self.assertEqual(lease.tenant_id.name, "Enquiring Person")
        self.assertEqual(lead.partner_id, lease.tenant_id)
        self.assertEqual(lease.annual_rent, 90000.0)
        self.assertEqual(lease.lead_id, lead)
        self.assertTrue(lease.document_check_ids)

    def test_one_enquiry_makes_one_tenancy_unless_it_was_cancelled(self):
        lead = self._lead(c2p_unit_id=self.unit.id)
        lead.action_create_tenancy()
        with self.assertRaisesRegex(UserError, "already has a tenancy"):
            lead.action_create_tenancy()
        lead.c2p_lease_ids.action_cancel()
        lead.action_create_tenancy()
        self.assertEqual(len(lead.c2p_lease_ids), 2)

    def test_it_needs_a_unit_and_a_person(self):
        with self.assertRaisesRegex(UserError, "unit"):
            self._lead().action_create_tenancy()
        with self.assertRaisesRegex(UserError, "Contact"):
            self._lead(c2p_unit_id=self.unit.id, contact_name=False).action_create_tenancy()

    def test_the_unit_counts_enquiries_that_are_still_open(self):
        first = self._lead(c2p_unit_id=self.unit.id)
        self._lead(c2p_unit_id=self.unit.id, name="Second")
        lost = self._lead(c2p_unit_id=self.unit.id, name="Third")
        lost.action_set_lost()
        unit = self.unit.with_user(self.agent)
        self.assertEqual(unit.enquiry_count, 2)
        first.action_create_tenancy()
        unit.invalidate_recordset(["enquiry_count"])
        self.assertEqual(unit.enquiry_count, 1)
