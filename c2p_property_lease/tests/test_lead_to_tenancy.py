"""BR-037: an enquiry becomes a tenancy without anybody typing it again."""

from lxml import etree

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

    def _enquiry_form(self):
        """The form as a leasing agent is sent it. Not as the superuser, who
        is in none of this module's groups and is sent neither element."""
        return etree.fromstring(self.env["crm.lead"].with_user(self.agent).get_view(view_type="form")["arch"])

    def test_create_tenancy_is_offered_before_a_unit_is_chosen(self):
        """It waited for the unit, so on a new enquiry the button was not on
        the form at all, and nothing there said a unit would bring it. Found
        in front of the client on 24 December 2026. Pressed without a unit it
        says what it needs, which the test below this one holds it to."""
        button = self._enquiry_form().xpath("//button[@name='action_create_tenancy']")
        self.assertEqual(len(button), 1)
        self.assertNotIn("c2p_unit_id", button[0].get("invisible"))

    def test_the_unit_sits_with_the_person_at_the_top_of_the_enquiry(self):
        """It was a group of its own below the notebook, under every tab."""
        form = self._enquiry_form()
        unit = form.xpath("//field[@name='c2p_unit_id']")
        self.assertEqual(len(unit), 1)
        self.assertTrue(unit[0].xpath("ancestor::group[@name='lead_partner']"))
        self.assertFalse(form.xpath("//notebook/following::field[@name='c2p_unit_id']"))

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

    def test_choosing_the_unit_values_the_enquiry_at_its_rent(self):
        """NS-033. A sale lead starts at an expected revenue of 0; a tenancy
        enquiry is worth the unit's rent, so the pipeline shows real money. The
        onchange sets it and Business Development can still type over it."""
        lead = self.env["crm.lead"].with_user(self.agent).new({"type": "opportunity"})
        self.assertEqual(lead.expected_revenue, 0.0)
        lead.c2p_unit_id = self.unit
        lead._onchange_c2p_unit_id_values_the_enquiry()
        self.assertEqual(lead.expected_revenue, 90000.0)

    def test_a_new_enquiry_opens_with_the_discovery_and_verification_questions(self):
        """NS-035. The Notes field is pre-filled with the first-call questions
        and the documents a tenant is verified against, so nothing is left to
        memory."""
        lead = self._lead()
        self.assertIn("Budget", lead.description)
        self.assertIn("Expected move-in date", lead.description)
        self.assertIn("Emirates ID", lead.description)
        self.assertIn("Bank statement", lead.description)

    def test_the_prefill_never_writes_over_a_note_the_lead_came_with(self):
        """An import or a merge that carries its own description keeps it; the
        prefill only fills a blank."""
        lead = self._lead(description="<p>Known tenant, no questions needed.</p>")
        self.assertIn("Known tenant", lead.description)
        self.assertNotIn("Budget", lead.description)
