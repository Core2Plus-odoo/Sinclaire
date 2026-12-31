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

    def test_choosing_the_unit_seeds_the_quoted_rent(self):
        """NS-036. The offer starts from the unit's asking rent; the agent
        negotiates it from there."""
        lead = self.env["crm.lead"].with_user(self.agent).new({"type": "opportunity"})
        lead.c2p_unit_id = self.unit
        lead._onchange_c2p_unit_id_values_the_enquiry()
        self.assertEqual(lead.c2p_offer_rent, 90000.0)

    def test_the_deposit_and_cheque_follow_the_rent_and_the_plan(self):
        """NS-036. 5% of 90,000 is a 4,500 security cheque; 90,000 over 4 cheques
        is 22,500 each - derived, so the screen and the printed offer agree."""
        lead = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=90000.0, c2p_offer_cheques="4", c2p_deposit_pct=5.0)
        self.assertAlmostEqual(lead.c2p_offer_deposit, 4500.0, places=2)
        self.assertAlmostEqual(lead.c2p_offer_instalment, 22500.0, places=2)

    def test_the_whole_term_value_is_the_rent_over_the_agreed_term(self):
        """NS-036. The same whole-term view the acquisition costing has, on the
        offer: the annual rent for a one-year term, double for two years."""
        one_year = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=90000.0, c2p_offer_term_months=12)
        self.assertAlmostEqual(one_year.c2p_offer_term_total, 90000.0, places=2)
        two_year = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=90000.0, c2p_offer_term_months=24)
        self.assertAlmostEqual(two_year.c2p_offer_term_total, 180000.0, places=2)

    def test_the_offer_prints_the_rent_and_the_security_cheque(self):
        """The quotation shows values only the computation produces - the rent
        and the 4,500 security cheque - not just headings."""
        lead = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=90000.0, c2p_offer_cheques="4", c2p_deposit_pct=5.0)
        html = (
            self.env["ir.actions.report"]
            .with_user(self.agent)
            ._render_qweb_html("c2p_property_lease.report_tenancy_quotation", lead.ids)[0]
        )
        text = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn("90,000", text)
        self.assertIn("4,500", text)
        # NS-038: the offer is a complete letter - addressed to the tenant and
        # carrying an acceptance block to sign - not a bare table of figures.
        # Fails against the pre-NS-038 template, which had neither.
        self.assertIn("Dear Enquiring Person", text)
        self.assertIn("Accepted by the tenant", text)

    def test_the_cheque_schedule_splits_the_rent_into_the_chosen_cheques(self):
        """NS-041. The offer itemises the post-dated cheques. The schedule is
        derived on the record - the one source the printed page reads - so for
        every cheque count offered it has that many cheques and they sum to the
        annual rent to the cent, whatever rounding the division leaves. 100,000
        over 3 or 6 does not divide evenly, which is the case worth walking."""
        for plan, count in [("1", 1), ("2", 2), ("3", 3), ("4", 4), ("6", 6)]:
            lead = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=100000.0, c2p_offer_cheques=plan)
            schedule = lead._c2p_offer_cheque_schedule()
            self.assertEqual(len(schedule), count, f"{count} cheques expected")
            self.assertAlmostEqual(sum(row["amount"] for row in schedule), 100000.0, places=2)

    def test_the_offer_itemises_the_cheques_and_spells_the_rent(self):
        """NS-041. The restructured offer prints each cheque of the plan and the
        annual rent in words - values only the schedule and the currency produce,
        so the test fails against the pre-NS-041 template that had neither."""
        lead = self._lead(c2p_unit_id=self.unit.id, c2p_offer_rent=90000.0, c2p_offer_cheques="4")
        html = (
            self.env["ir.actions.report"]
            .with_user(self.agent)
            ._render_qweb_html("c2p_property_lease.report_tenancy_quotation", lead.ids)[0]
        )
        text = html.decode() if isinstance(html, bytes) else str(html)
        # 90,000 / 4 = 22,500 a cheque, itemised in the payment schedule.
        self.assertIn("22,500", text)
        self.assertIn("Payment schedule", text)
        # The annual rent spelled out, whatever the company currency names it.
        self.assertIn("thousand", text.lower())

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
