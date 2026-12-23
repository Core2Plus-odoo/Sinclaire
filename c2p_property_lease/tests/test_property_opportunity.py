"""Workstream 02: the acquisition pipeline, lane by lane.

The client's Building Finalization flow chart gives four lanes — Business
Development, Finance, Senior Management, then back to Business Development to
put the offer. Until now the system had none of it and began at the head
lease, with the deal already agreed.

What is under test is that the handoffs are real:

- a stage cannot be written directly, only moved by its button;
- Finance alone may return a costing, Senior Management alone may approve;
- the person who sourced it cannot be its only approver;
- each handoff leaves an activity on the receiving person, so work lands in a
  list rather than in a conversation somebody has to remember;
- conversion produces a **draft** head lease, so BR-027's activation gate is
  still in front of any commitment.

Runs in CI only.
"""

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import collect_documents
from .common import verify_documents
from .common import walk_to_details

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestAcquisitionPipeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Opportunity Owner"})
        cls.bd = new_test_user(
            cls.env, login="c2p_opp_bd", groups=f"{MODULE}.group_brokerage_manager", name="Opportunity BD"
        )
        cls.finance = new_test_user(
            cls.env, login="c2p_opp_fin", groups=f"{MODULE}.group_finance", name="Opportunity Finance"
        )
        cls.ceo = new_test_user(cls.env, login="c2p_opp_ceo", groups=f"{MODULE}.group_ceo", name="Opportunity CEO")
        cls.admin = new_test_user(
            cls.env,
            login="c2p_opp_admin",
            groups=f"{MODULE}.group_property_administrator",
            name="Opportunity Admin",
        )

    _seq = 0

    def _opportunity(self, user=None, collect=True, walk=True, **kw):
        type(self)._seq += 1
        values = {
            "name": f"Opportunity Tower {self._seq}",
            "landlord_id": self.landlord.id,
            "location": "Bur Dubai",
            "plot_no": f"OPP{self._seq:03d}",
            "apartment_count": 24,
            "shop_count": 4,
            "indicative_annual_rent": 1_200_000.0,
            "finance_user_id": self.finance.id,
            "approver_user_id": self.ceo.id,
            "admin_user_id": self.admin.id,
        }
        values.update(kw)
        model = self.env["c2p.property.opportunity"]
        if user:
            model = model.with_user(user)
        opp = model.create(values)
        if collect:
            # The ownership documents Finance needs, as Business Development
            # would collect them. The gate is exercised, not bypassed.
            collect_documents(self.env, opp, self.bd, stage="sourcing")
        if walk:
            # Lead, site inspection, unit list: the three BDM stages in front
            # of Finance. Most tests here are about what happens after them.
            walk_to_details(opp, self.bd)
        return opp

    def _to_costed(self):
        opp = self._opportunity(user=self.bd)
        opp.with_user(self.bd).action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 800_000.0})
        opp.with_user(self.finance).action_return_costing()
        return opp

    # ----------------------------------------------------------- the record
    def test_it_opens_sourced_and_records_who_found_it(self):
        opp = self._opportunity(user=self.bd, walk=False, state="approved")
        self.assertEqual(opp.state, "sourced")
        self.assertEqual(opp.sourced_by_id, self.bd)

    def test_the_stage_cannot_be_written_directly(self):
        opp = self._opportunity(user=self.bd)
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).write({"state": "approved"})

    # ------------------------------------------------- Business Development
    def test_finance_cannot_be_asked_to_cost_an_unverified_building(self):
        """Ownership and approvals are what the costing rests on."""
        opp = self._opportunity(user=self.bd, collect=False)
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_send_to_finance()

    def test_the_handoff_names_a_person(self):
        opp = self._opportunity(user=self.bd, finance_user_id=False)
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_send_to_finance()

    def test_sending_to_finance_leaves_them_an_activity(self):
        """The failure the flow chart is drawn to prevent: work sitting
        between two departments because each thinks the other has it."""
        opp = self._opportunity(user=self.bd)
        opp.with_user(self.bd).action_send_to_finance()
        self.assertEqual(opp.state, "with_finance")
        activities = self.env["mail.activity"].search(
            [("res_model", "=", "c2p.property.opportunity"), ("res_id", "=", opp.id)]
        )
        self.assertIn(self.finance, activities.mapped("user_id"))

    # -------------------------------------------------------------- Finance
    def test_only_finance_may_return_a_costing(self):
        opp = self._opportunity(user=self.bd)
        opp.with_user(self.bd).action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 800_000.0})
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_return_costing()

    def test_a_costing_needs_a_figure(self):
        opp = self._opportunity(user=self.bd)
        opp.with_user(self.bd).action_send_to_finance()
        with self.assertRaises(UserError):
            opp.with_user(self.finance).action_return_costing()

    def test_break_even_is_computed_from_the_two_figures(self):
        """800,000 against 1,200,000 of indicative rent: two thirds of the
        building must be let before it covers what we pay the owner."""
        opp = self._to_costed()
        self.assertAlmostEqual(opp.breakeven_occupancy, 66.6667, places=3)
        self.assertAlmostEqual(opp.indicative_margin, 400_000.0, places=2)

    # ----------------------------------------------------------- Management
    def test_only_senior_management_may_approve(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        with self.assertRaises(UserError):
            opp.with_user(self.finance).action_approve()

    def test_the_person_who_sourced_it_cannot_be_its_only_approver(self):
        opp = self._opportunity(user=self.ceo, approver_user_id=self.ceo.id)
        opp.with_user(self.ceo).action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 800_000.0})
        opp.with_user(self.finance).action_return_costing()
        opp.with_user(self.ceo).action_send_to_management()
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).action_approve()

    def test_sending_back_returns_it_to_finance_with_an_activity(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_request_revision()
        self.assertEqual(opp.state, "costed")
        activities = self.env["mail.activity"].search(
            [("res_model", "=", "c2p.property.opportunity"), ("res_id", "=", opp.id)]
        )
        self.assertIn(self.finance, activities.mapped("user_id"))

    def test_approval_hands_it_back_to_the_person_who_sourced_it(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        self.assertEqual(opp.state, "approved")
        self.assertEqual(opp.approved_by_id, self.ceo)
        activities = self.env["mail.activity"].search(
            [("res_model", "=", "c2p.property.opportunity"), ("res_id", "=", opp.id)]
        )
        self.assertIn(self.bd, activities.mapped("user_id"))

    # ---------------------------------------------------------- the handover
    def _to_accepted(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        opp.with_user(self.bd).action_record_offer_sent()
        opp.with_user(self.bd).action_record_acceptance()
        collect_documents(self.env, opp, self.bd)
        return opp

    def _to_with_admin(self):
        """Accepted, verified by Admin, ready for records to be created.

        The flow chart puts Admin / Property Management between acceptance
        and record creation; these tests used to convert straight out of
        Accepted, which skipped that lane.
        """
        opp = self._to_accepted()
        opp.with_user(self.bd).action_hand_to_admin()
        verify_documents(opp, self.admin)
        return opp

    def test_conversion_creates_the_building_and_the_head_lease(self):
        opp = self._to_with_admin()
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.state, "handover")
        self.assertTrue(opp.building_id)
        self.assertTrue(opp.head_lease_id)
        self.assertEqual(opp.building_id.owner_id, self.landlord)
        self.assertEqual(opp.building_id.declared_residential_units, 24)
        self.assertEqual(opp.head_lease_id.annual_amount, 800_000.0)
        # Head Lease Art. 18: the 5% returnable cheque. The head lease has had
        # a field for it since before anything filled it in.
        self.assertAlmostEqual(opp.head_lease_id.security_deposit, 40_000.0, places=2)

    def test_the_head_lease_it_creates_is_draft_and_still_gated(self):
        """BR-027 holds a head lease closed until the signed agreement, the
        landlord's bank account, the authority to contract and collect, the
        plot and municipality references and insurance are all present. An
        opportunity carries none of those, so converting straight to Active
        would walk round the gate."""
        opp = self._to_with_admin()
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.head_lease_id.state, "draft")
        self.assertFalse(opp.head_lease_id.is_activatable)
        self.assertTrue(opp.head_lease_id.activation_blockers)

    def test_it_cannot_be_converted_twice(self):
        opp = self._to_with_admin()
        opp.with_user(self.ceo).action_convert()
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).action_convert()

    def test_only_an_accepted_offer_converts(self):
        opp = self._to_costed()
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).action_convert()

    def test_a_declined_opportunity_goes_no_further(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_decline()
        self.assertEqual(opp.state, "declined")
        self.assertTrue(opp.owner_response_on)
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_send_to_management()

    # ------------------------------------------- the lanes the chart has
    def test_a_refused_offer_is_negotiated_rather_than_lost(self):
        """Flow chart: "Owner accepts offer? -> No -> Negotiate revised terms
        and resubmit", looping back into the offer.

        The regression. A refused offer could only be declined, so every
        owner who wanted a better number looked like a lost building.
        """
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        opp.with_user(self.bd).action_record_offer_sent()
        opp.with_user(self.bd).action_negotiate()
        self.assertEqual(opp.state, "negotiating")
        self.assertEqual(opp.negotiation_rounds, 1)

        opp.with_user(self.bd).action_resubmit_offer()
        self.assertEqual(opp.state, "approved")
        opp.with_user(self.bd).action_record_offer_sent()
        opp.with_user(self.bd).action_record_acceptance()
        self.assertEqual(opp.state, "accepted")

    def test_each_round_of_negotiation_is_counted(self):
        """A building agreed on the fourth round is a different deal from one
        agreed on the first, and nothing else records that."""
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        for _ in range(3):
            opp.with_user(self.bd).action_record_offer_sent()
            opp.with_user(self.bd).action_negotiate()
            opp.with_user(self.bd).action_resubmit_offer()
        self.assertEqual(opp.negotiation_rounds, 3)

    def test_negotiating_hands_it_back_to_the_person_who_sourced_it(self):
        opp = self._to_costed()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        opp.with_user(self.bd).action_record_offer_sent()
        opp.with_user(self.bd).action_negotiate()
        activities = self.env["mail.activity"].search(
            [("res_model", "=", "c2p.property.opportunity"), ("res_id", "=", opp.id)]
        )
        self.assertIn(self.bd, activities.mapped("user_id"))

    def test_admin_verifies_before_any_record_is_created(self):
        """The fifth lane. Records are created by Admin / Property Management
        after a second check of the documents, not by whoever recorded the
        owner's acceptance."""
        opp = self._to_accepted()
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).action_convert()
        opp.with_user(self.bd).action_hand_to_admin()
        self.assertEqual(opp.state, "with_admin")

    def test_the_handover_to_admin_names_a_person(self):
        """Same rule as Finance and Senior Management: work arrives in
        somebody's list, not in a department."""
        opp = self._to_accepted()
        opp.admin_user_id = False
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_hand_to_admin()

    def test_admin_gets_an_activity_for_the_verification(self):
        opp = self._to_accepted()
        opp.with_user(self.bd).action_hand_to_admin()
        activities = self.env["mail.activity"].search(
            [("res_model", "=", "c2p.property.opportunity"), ("res_id", "=", opp.id)]
        )
        self.assertIn(self.admin, activities.mapped("user_id"))

    def test_conversion_records_who_verified_the_documents(self):
        """The second check has a name against it or it is not a check.

        Who converted it. Who verified each document is on the checklist
        line, and is tested with the checklist.
        """
        opp = self._to_with_admin()
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.verified_by_id, self.ceo)
        self.assertTrue(opp.verified_on)

    def test_the_building_it_creates_is_head_leased(self):
        """BR-019: margin is only computed under Head Lease, and an
        acquisition of this shape is one by definition."""
        opp = self._to_with_admin()
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.building_id.operating_model, "head_lease")
