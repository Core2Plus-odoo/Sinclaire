"""The Business Development Manager's workflow, box by box.

The client's second description of an acquisition, received 22 December 2026:
New Building Lead, Site Inspection, Building Details & Inventory, Building
Calculation, Building Finalization, Documentation, Building Handover, and
Building Handed Over - with "Also add snag list" written beside the handover.

`test_property_opportunity.py` covers the flow chart's lanes, which this did
not replace. What is under test here is what the workflow added:

- every step sits in exactly one of the workflow's boxes, from one table;
- a lead cannot be inspected until somebody can be rung about it;
- an inspection that has not happened, or that ruled the building out, does
  not move on;
- the unit list reconciles with the stated counts before Finance costs it,
  and becomes the building's units at conversion;
- conversion is no longer the end: the building is handed over, its units
  counted and its snags listed;
- none of those is reachable by writing a field.

Runs in CI only.
"""

from datetime import timedelta

from lxml import etree

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from ..models.property_opportunity import INSPECTION_NEEDS
from ..models.property_opportunity import OPPORTUNITY_STAGES
from ..models.property_opportunity import OPPORTUNITY_STATES
from ..models.property_opportunity import STAGE_OF_STATE
from .common import collect_documents
from .common import verify_documents
from .common import walk_to_details

MODULE = "c2p_property_lease"

# The workflow document's own order and words. Typed here once, on purpose:
# this is the one place the code is checked against the page rather than
# against itself.
WORKFLOW_AS_DRAWN = [
    "New Building Lead",
    "Site Inspection",
    "Building Details & Inventory",
    "Building Calculation",
    "Building Finalization",
    "Documentation",
    "Building Handover",
    "Building Handed Over",
]


class BdmWorkflowCase(TransactionCase):
    """The four people and the walk through the stages, with no tests of its
    own - so another file can use them without running this one's tests twice."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Workflow Owner"})
        cls.bd = new_test_user(
            cls.env, login="c2p_bdm_bd", groups=f"{MODULE}.group_brokerage_manager", name="Workflow BD"
        )
        cls.finance = new_test_user(
            cls.env, login="c2p_bdm_fin", groups=f"{MODULE}.group_finance", name="Workflow Finance"
        )
        cls.ceo = new_test_user(cls.env, login="c2p_bdm_ceo", groups=f"{MODULE}.group_ceo", name="Workflow CEO")
        cls.admin = new_test_user(
            cls.env,
            login="c2p_bdm_admin",
            groups=f"{MODULE}.group_property_administrator",
            name="Workflow Admin",
        )

    _seq = 0

    def _lead(self, **kw):
        type(self)._seq += 1
        values = {
            "name": f"Workflow Tower {self._seq}",
            "landlord_id": self.landlord.id,
            "location": "Al Karama",
            "plot_no": f"BDM{self._seq:03d}",
            "apartment_count": 3,
            "shop_count": 1,
            "indicative_annual_rent": 400_000.0,
            "contact_name": "Mr Agent",
            "contact_phone": "+971 50 000 0000",
            "finance_user_id": self.finance.id,
            "approver_user_id": self.ceo.id,
            "admin_user_id": self.admin.id,
        }
        values.update(kw)
        return self.env["c2p.property.opportunity"].with_user(self.bd).create(values)

    def _inspected(self, **kw):
        opp = self._lead(**kw)
        opp.action_start_inspection()
        opp.write(
            {
                "inspection_date": fields.Date.context_today(opp),
                "inspected_by_id": self.bd.id,
                "inspection_status": "suitable",
            }
        )
        opp.action_record_inspection()
        return opp

    def _detailed(self, **kw):
        opp = self._lead(**kw)
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        walk_to_details(opp, self.bd)
        return opp

    def _with_management(self, **kw):
        opp = self._detailed(**kw)
        opp.action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        opp.action_send_to_management()
        return opp

    def _in_handover(self, **kw):
        return self._carry_to_handover(self._with_management(**kw))

    def _carry_to_handover(self, opp):
        opp.with_user(self.ceo).action_approve()
        opp.action_record_offer_sent()
        opp.action_record_acceptance()
        collect_documents(self.env, opp, self.bd)
        opp.action_hand_to_admin()
        verify_documents(opp, self.admin)
        # Converted by Senior Management, as test_property_opportunity does.
        # The flow chart gives "create property and unit records" to Admin,
        # and the Property Administrator role cannot create a building - true
        # before this file existed, and a role question (OD-06), not one a
        # fixture should settle by reaching for sudo.
        opp.with_user(self.ceo).action_convert()
        return opp


@tagged("post_install", "-at_install")
class TestBdmWorkflow(BdmWorkflowCase):
    # ------------------------------------------------------------ the table
    def test_the_stages_are_the_workflows_boxes_in_its_order(self):
        labels = [label for key, label in OPPORTUNITY_STAGES if key != "closed"]
        self.assertEqual(labels, WORKFLOW_AS_DRAWN)

    def test_every_step_sits_in_a_stage_the_workflow_draws(self):
        """The defect this repository keeps having: two structures that must
        agree about a set of values. Both selections and the mapping come
        from one table; this walks them in both directions anyway, because
        the first version of a gate here has been wrong before."""
        stages = {key for key, _label in OPPORTUNITY_STAGES}
        self.assertEqual(set(STAGE_OF_STATE), {key for key, _label in OPPORTUNITY_STATES})
        self.assertLessEqual(set(STAGE_OF_STATE.values()), stages)
        self.assertEqual(set(STAGE_OF_STATE.values()), stages, "a box with no step in it can never be reached")

    def test_the_stage_follows_the_step_from_lead_to_handed_over(self):
        opp = self._lead()
        seen = [opp.stage]
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        opp.action_start_inspection()
        seen.append(opp.stage)
        opp.write(
            {
                "inspection_date": fields.Date.context_today(opp),
                "inspected_by_id": self.bd.id,
                "inspection_status": "suitable",
            }
        )
        opp.action_record_inspection()
        seen.append(opp.stage)
        opp.write(
            {
                "furnishing": "furnished",
                "unit_line_ids": [
                    (0, 0, {"name": "101", "unit_type": "1br", "area_sqft": 700}),
                    (0, 0, {"name": "102", "unit_type": "2br", "area_sqft": 1100}),
                    (0, 0, {"name": "103", "unit_type": "studio", "area_sqft": 450}),
                    (0, 0, {"name": "G01", "unit_type": "shop", "area_sqft": 380}),
                ],
            }
        )
        opp.action_send_to_finance()
        seen.append(opp.stage)
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        opp.action_send_to_management()
        seen.append(opp.stage)
        opp.with_user(self.ceo).action_approve()
        opp.action_record_offer_sent()
        opp.action_record_acceptance()
        self.assertEqual(opp.stage, "finalization", "the offer and its answer happen inside Building Finalization")
        collect_documents(self.env, opp, self.bd)
        opp.action_hand_to_admin()
        seen.append(opp.stage)
        verify_documents(opp, self.admin)
        opp.with_user(self.ceo).action_convert()
        seen.append(opp.stage)
        opp.with_user(self.admin).write({"handover_date": fields.Date.context_today(opp)})
        opp.with_user(self.admin).action_confirm_unit_inventory()
        opp.with_user(self.admin).action_complete_handover()
        seen.append(opp.stage)
        self.assertEqual(seen, [key for key, _label in OPPORTUNITY_STAGES if key != "closed"])

    def test_the_stage_cannot_be_written(self):
        opp = self._lead()
        with self.assertRaises(UserError):
            opp.write({"stage": "handover"})

    # ---------------------------------------------------- 1. new building lead
    def test_a_lead_nobody_can_be_rung_about_is_not_inspected(self):
        opp = self._lead(contact_phone=False)
        with self.assertRaisesRegex(UserError, "Phone or Email"):
            opp.action_start_inspection()
        opp.contact_email = "agent@example.com"
        opp.action_start_inspection()
        self.assertEqual(opp.state, "inspection")

    def test_a_lead_needs_a_name_and_an_area(self):
        with self.assertRaisesRegex(UserError, "Agent / Owner Name"):
            self._lead(contact_name=False).action_start_inspection()
        with self.assertRaisesRegex(UserError, "Area / Location"):
            self._lead(location=False).action_start_inspection()

    def test_the_refusal_names_each_missing_box_by_the_label_on_the_form(self):
        """The regression (NS-027). It said "who we are speaking to", and the
        client's first reviewer looked at the box labelled Speaking To, which
        was filled; the empty one was Agent / Owner Name. The words are now the
        fields' own labels, and this reads the form to see that it shows each
        box under that label and not one of its own."""
        opp = self._lead(contact_name=False, contact_phone=False, location=False)
        with self.assertRaises(UserError) as refused:
            opp.action_start_inspection()
        message = str(refused.exception)
        self.assertNotIn("speaking to", message.lower())

        form = etree.fromstring(opp.get_view(view_type="form")["arch"])
        labels = opp.fields_get(attributes=["string"])
        for names in INSPECTION_NEEDS:
            for name in names:
                nodes = form.xpath(f"//field[@name='{name}']")
                self.assertTrue(nodes, f"{name} is asked for and is not on the form")
                for node in nodes:
                    self.assertFalse(node.get("string"), f"the form relabels {name}")
            if not any(opp[name] for name in names):
                self.assertIn(" or ".join(labels[name]["string"] for name in names), message)

    def test_the_refusal_asks_only_for_what_is_missing(self):
        opp = self._lead(location=False)
        with self.assertRaises(UserError) as refused:
            opp.action_start_inspection()
        self.assertIn("Area / Location", str(refused.exception))
        self.assertNotIn("Agent / Owner Name", str(refused.exception))
        self.assertNotIn("Phone", str(refused.exception))

    # ------------------------------------------------------- 2. site inspection
    def test_an_inspection_with_nobody_named_does_not_move_on(self):
        opp = self._lead()
        opp.action_start_inspection()
        opp.write({"inspection_date": fields.Date.context_today(opp), "inspection_status": "suitable"})
        with self.assertRaises(UserError):
            opp.action_record_inspection()

    def test_an_inspection_still_pending_does_not_move_on(self):
        opp = self._lead()
        opp.action_start_inspection()
        opp.write({"inspection_date": fields.Date.context_today(opp), "inspected_by_id": self.bd.id})
        with self.assertRaisesRegex(UserError, "Pending"):
            opp.action_record_inspection()

    def test_an_inspection_dated_tomorrow_has_not_happened(self):
        opp = self._lead()
        opp.action_start_inspection()
        opp.write(
            {
                "inspection_date": fields.Date.context_today(opp) + timedelta(days=1),
                "inspected_by_id": self.bd.id,
                "inspection_status": "suitable",
            }
        )
        with self.assertRaisesRegex(UserError, "future"):
            opp.action_record_inspection()

    def test_a_building_found_unsuitable_goes_no_further(self):
        opp = self._lead()
        opp.action_start_inspection()
        opp.write(
            {
                "inspection_date": fields.Date.context_today(opp),
                "inspected_by_id": self.bd.id,
                "inspection_status": "unsuitable",
            }
        )
        with self.assertRaisesRegex(UserError, "not suitable"):
            opp.action_record_inspection()
        opp.action_decline()
        self.assertEqual(opp.stage, "closed")

    def test_photographs_are_counted_whoever_is_looking(self):
        opp = self._inspected()
        photo = (
            self.env["ir.attachment"]
            .with_user(self.bd)
            .create({"name": "lobby.jpg", "raw": b"\xff\xd8\xff", "res_model": opp._name, "res_id": opp.id})
        )
        opp.write({"inspection_media_ids": [(4, photo.id)]})
        self.assertEqual(opp.with_user(self.finance).inspection_media_count, 1)

    # -------------------------------------------- 3. building details & inventory
    def test_finance_is_not_asked_to_cost_a_building_with_no_unit_list(self):
        opp = self._inspected()
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        opp.furnishing = "unfurnished"
        with self.assertRaisesRegex(UserError, "List the units"):
            opp.action_send_to_finance()

    def test_the_list_has_to_agree_with_what_the_owner_stated(self):
        """Three apartments and a shop are stated. Two apartments are listed."""
        opp = self._inspected()
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        opp.write(
            {
                "furnishing": "unfurnished",
                "unit_line_ids": [
                    (0, 0, {"name": "101", "unit_type": "1br", "area_sqft": 700}),
                    (0, 0, {"name": "102", "unit_type": "1br", "area_sqft": 700}),
                    (0, 0, {"name": "G01", "unit_type": "shop", "area_sqft": 380}),
                ],
            }
        )
        with self.assertRaisesRegex(UserError, "stated as 3 apartments and 1 shops"):
            opp.action_send_to_finance()
        opp.write({"unit_line_ids": [(0, 0, {"name": "103", "unit_type": "1br", "area_sqft": 700})]})
        opp.action_send_to_finance()
        self.assertEqual(opp.state, "with_finance")

    def test_a_unit_with_no_size_is_named(self):
        opp = self._inspected(apartment_count=1, shop_count=0)
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        opp.write({"furnishing": "unfurnished", "unit_line_ids": [(0, 0, {"name": "101", "unit_type": "1br"})]})
        with self.assertRaisesRegex(UserError, "no size yet: 101"):
            opp.action_send_to_finance()

    def test_furnished_or_unfurnished_has_to_be_said(self):
        opp = self._detailed()
        opp.furnishing = False
        with self.assertRaisesRegex(UserError, "furnished or unfurnished"):
            opp.action_send_to_finance()

    def test_two_units_that_differ_only_in_case_are_one_unit(self):
        """`c2p.unit` refuses this (BR-016). Caught here it is a message on
        the list; caught there it is a failure halfway through conversion."""
        opp = self._inspected()
        with self.assertRaises(ValidationError):
            opp.write(
                {
                    "unit_line_ids": [
                        (0, 0, {"name": "a101", "unit_type": "1br", "area_sqft": 700}),
                        (0, 0, {"name": "A101 ", "unit_type": "1br", "area_sqft": 700}),
                    ]
                }
            )

    # ------------------------------------------------- 5. building finalization
    def test_the_management_decision_is_one_of_the_workflows_three_words(self):
        opp = self._with_management()
        self.assertEqual(opp.approval_status, "pending")
        opp.with_user(self.ceo).action_approve()
        self.assertEqual(opp.approval_status, "approved")

    def test_a_rejection_needs_its_reason(self):
        opp = self._with_management()
        with self.assertRaisesRegex(UserError, "Management Remarks"):
            opp.with_user(self.ceo).action_reject()
        opp.with_user(self.ceo).write({"decision_note": "Break-even too high for the area."})
        opp.with_user(self.ceo).action_reject()
        self.assertEqual(opp.state, "declined")
        self.assertEqual(opp.approval_status, "rejected")
        self.assertEqual(opp.rejected_by_id, self.ceo)

    def test_only_senior_management_may_reject(self):
        opp = self._with_management()
        opp.decision_note = "Not for us."
        with self.assertRaises(UserError):
            opp.action_reject()

    # -------------------------------------------------------- conversion
    def test_conversion_creates_the_units_that_were_listed(self):
        """The flow chart says "create property and unit records". Only the
        property was created; the units were typed in afterwards from the
        same floor plan."""
        opp = self._in_handover()
        units = opp.building_id.unit_ids
        self.assertEqual(sorted(units.mapped("name")), sorted(opp.unit_line_ids.mapped("name")))
        self.assertEqual(len(units.filtered(lambda u: u.unit_type == "shop")), 1)
        self.assertEqual(set(units.filtered(lambda u: u.unit_type == "1br").mapped("area_sqft")), {750.0})
        self.assertEqual(opp.state, "handover")

    def test_the_building_carries_what_stage_three_recorded(self):
        opp = self._detailed()
        opp.write({"furnishing": "furnished", "has_gym": True, "has_parking": True})
        opp.action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        opp.action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        opp.action_record_offer_sent()
        opp.action_record_acceptance()
        collect_documents(self.env, opp, self.bd)
        opp.action_hand_to_admin()
        verify_documents(opp, self.admin)
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.building_id.amenities, "Gym, Parking")
        self.assertEqual(opp.building_id.handover_condition, "furnished")

    def test_the_list_is_closed_once_the_units_exist(self):
        """Left open it would be a second unit register, right on the day of
        conversion and on no day after."""
        opp = self._in_handover()
        with self.assertRaises(UserError):
            opp.unit_line_ids[0].area_sqft = 999
        with self.assertRaises(UserError):
            opp.unit_line_ids[0].unlink()
        with self.assertRaises(UserError):
            opp.write({"unit_line_ids": [(0, 0, {"name": "999", "unit_type": "1br", "area_sqft": 1})]})

    # ------------------------------------------------------ 7. building handover
    def test_a_building_that_exists_cannot_be_withdrawn_or_declined(self):
        opp = self._in_handover()
        with self.assertRaises(UserError):
            opp.action_withdraw()
        with self.assertRaises(UserError):
            opp.action_decline()

    def test_a_handover_short_of_two_things_is_told_both_at_once(self):
        """NS-049. Client point, Business Development 9: the refusal names
        everything missing, and the Handover tab shows the same list."""
        opp = self._in_handover().with_user(self.admin)
        with self.assertRaisesRegex(UserError, "(?s)handover date.*unit inventory"):
            opp.action_complete_handover()
        self.assertIn("handover date", opp.handover_next_steps)
        self.assertIn("unit inventory", opp.handover_next_steps)
        opp.handover_date = fields.Date.context_today(opp)
        opp.action_confirm_unit_inventory()
        self.assertEqual(opp._handover_outstanding(), [])

    def test_the_handover_tab_names_what_the_head_lease_still_needs(self):
        opp = self._in_handover().with_user(self.admin)
        blockers = opp.head_lease_id.sudo().activation_blockers
        self.assertTrue(blockers)
        self.assertIn(blockers, opp.handover_next_steps)

    def test_a_handover_needs_its_date_and_the_inventory_confirmed(self):
        opp = self._in_handover().with_user(self.admin)
        with self.assertRaisesRegex(UserError, "date"):
            opp.action_complete_handover()
        opp.handover_date = fields.Date.context_today(opp)
        with self.assertRaisesRegex(UserError, "unit inventory"):
            opp.action_complete_handover()
        opp.action_confirm_unit_inventory()
        self.assertEqual(opp.unit_inventory_confirmed_by_id, self.admin)
        opp.action_complete_handover()
        self.assertEqual(opp.state, "handed_over")
        self.assertEqual(opp.stage, "handed_over")
        self.assertEqual(opp.handed_over_by_id, self.admin)

    def test_the_building_gets_the_handover_date(self):
        opp = self._in_handover().with_user(self.admin)
        day = fields.Date.context_today(opp) - timedelta(days=2)
        opp.handover_date = day
        opp.action_confirm_unit_inventory()
        opp.action_complete_handover()
        self.assertEqual(opp.building_id.handover_date, day)

    def test_the_inventory_is_not_confirmed_over_different_units(self):
        """A unit deleted between conversion and handover is what the
        confirmation is for. A tick that could still be given would notice
        nothing."""
        opp = self._in_handover()
        opp.building_id.unit_ids[0].sudo().unlink()
        with self.assertRaisesRegex(UserError, "no longer the units listed"):
            opp.with_user(self.admin).action_confirm_unit_inventory()

    def test_a_handover_dated_tomorrow_has_not_happened(self):
        opp = self._in_handover().with_user(self.admin)
        opp.handover_date = fields.Date.context_today(opp) + timedelta(days=1)
        opp.action_confirm_unit_inventory()
        with self.assertRaisesRegex(UserError, "future"):
            opp.action_complete_handover()

    # ------------------------------------------------------------ the snag list
    def test_a_snag_is_about_a_building_we_have_been_handed(self):
        opp = self._detailed()
        with self.assertRaises(UserError):
            self.env["c2p.handover.snag"].with_user(self.bd).create({"opportunity_id": opp.id, "name": "Too early"})

    def test_a_snag_records_who_raised_it_and_who_resolved_it(self):
        opp = self._in_handover()
        snag = (
            self.env["c2p.handover.snag"]
            .with_user(self.admin)
            .create({"opportunity_id": opp.id, "name": "Lift out of service", "location": "Lobby"})
        )
        self.assertEqual(snag.state, "open")
        self.assertEqual(snag.raised_by_id, self.admin)
        self.assertEqual(snag.building_id, opp.building_id)
        self.assertEqual(opp.open_snag_count, 1)
        with self.assertRaises(UserError):
            snag.write({"state": "resolved"})
        snag.with_user(self.bd).action_resolve()
        self.assertEqual(snag.resolved_by_id, self.bd)
        self.assertEqual(opp.open_snag_count, 0)
        snag.action_reopen()
        self.assertFalse(snag.resolved_on)
        self.assertEqual(opp.open_snag_count, 1)

    def test_a_snag_cannot_name_a_unit_in_another_building(self):
        first = self._in_handover()
        second = self._in_handover()
        with self.assertRaises(ValidationError):
            self.env["c2p.handover.snag"].with_user(self.admin).create(
                {"opportunity_id": first.id, "name": "Wrong building", "unit_id": second.building_id.unit_ids[0].id}
            )

    def test_open_snags_are_named_at_handover_and_do_not_stop_it(self):
        """OD-25. Whether an open snag should hold a handover up is the
        client's to say. Until they do it does not - and this test is here
        so that changing that is a decision and not an accident."""
        opp = self._in_handover().with_user(self.admin)
        self.env["c2p.handover.snag"].with_user(self.admin).create(
            {"opportunity_id": opp.id, "name": "Cracked tile in 101"}
        )
        opp.write({"handover_date": fields.Date.context_today(opp), "keys_received": 8, "access_cards_received": 4})
        opp.action_confirm_unit_inventory()
        opp.action_complete_handover()
        self.assertEqual(opp.state, "handed_over")
        self.assertEqual(opp.open_snag_count, 1)
        log = " ".join(opp.message_ids.mapped("body"))
        self.assertIn("Cracked tile in 101", log)
        self.assertIn("Keys: 8", log)


@tagged("post_install", "-at_install")
class TestAcquisitionApplication(TransactionCase):
    """Property Acquisition is on the home screen, and a new building knows
    who it goes to.

    Both were asked for by the client in so many words, on the trial, and both
    were missing from the modules: the pipeline sat two levels down under
    Property > Operations, and the Finance reviewer and approver were blank on
    every new record until somebody remembered to fill them in.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bd = new_test_user(cls.env, login="c2p_app_bd", groups=f"{MODULE}.group_brokerage_manager", name="App BD")
        cls.finance = new_test_user(cls.env, login="c2p_app_fin", groups=f"{MODULE}.group_finance", name="App Finance")
        cls.ceo = new_test_user(cls.env, login="c2p_app_ceo", groups=f"{MODULE}.group_ceo", name="App CEO")
        cls.admin = new_test_user(
            cls.env, login="c2p_app_admin", groups=f"{MODULE}.group_property_administrator", name="App Admin"
        )
        cls.landlord = cls.env["res.partner"].create({"name": "App Owner"})
        cls.root = cls.env.ref(f"{MODULE}.menu_acquisition_root")

    def _roots(self, user):
        # get_user_roots, not search: see TestMenuVisibility in test_security.
        return self.env["ir.ui.menu"].with_user(user).get_user_roots()

    def test_acquisition_is_an_application_business_development_can_see(self):
        self.assertFalse(self.root.parent_id, "an application is a menu with no parent")
        self.assertTrue(self.root.web_icon, "without an icon it is a blank tile on the home screen")
        self.assertIn(self.root, self._roots(self.bd))
        self.assertIn(self.root, self._roots(self.env.ref("base.user_admin")))

    def test_a_plain_employee_does_not_see_it(self):
        plain = self.env["res.users"].create(
            {
                "name": "Plain Acquisition Employee",
                "login": "plain_acquisition_employee",
                "group_ids": [(4, self.env.ref("base.group_user").id)],
            }
        )
        self.assertNotIn(self.root, self._roots(plain))

    def test_the_pipeline_was_moved_and_not_copied(self):
        """Two menus onto one screen is how the second one goes stale. The
        pipeline's menu keeps its id and has exactly one home."""
        pipeline = self.env.ref(f"{MODULE}.menu_property_opportunity")
        self.assertEqual(pipeline.parent_id, self.root)
        action = self.env.ref(f"{MODULE}.action_property_opportunity")
        menus = self.env["ir.ui.menu"].search([("action", "=", f"ir.actions.act_window,{action.id}")])
        self.assertEqual(menus, pipeline)

    def _create(self, **kw):
        values = {"name": "Default Tower", "landlord_id": self.landlord.id}
        values.update(kw)
        return self.env["c2p.property.opportunity"].with_user(self.bd).create(values)

    def test_a_new_building_is_given_the_companys_reviewers(self):
        self.env.company.write(
            {
                "c2p_acquisition_finance_user_id": self.finance.id,
                "c2p_acquisition_approver_user_id": self.ceo.id,
                "c2p_acquisition_admin_user_id": self.admin.id,
            }
        )
        opp = self._create()
        self.assertEqual(opp.finance_user_id, self.finance)
        self.assertEqual(opp.approver_user_id, self.ceo)
        self.assertEqual(opp.admin_user_id, self.admin)

    def test_a_reviewer_named_on_the_record_is_not_overridden(self):
        self.env.company.c2p_acquisition_finance_user_id = self.finance
        other = new_test_user(self.env, login="c2p_app_fin2", groups=f"{MODULE}.group_finance", name="Other Finance")
        opp = self._create(finance_user_id=other.id)
        self.assertEqual(opp.finance_user_id, other)

    def test_with_no_default_the_field_is_left_for_somebody_to_fill(self):
        self.env.company.write(
            {
                "c2p_acquisition_finance_user_id": False,
                "c2p_acquisition_approver_user_id": False,
                "c2p_acquisition_admin_user_id": False,
            }
        )
        opp = self._create()
        self.assertFalse(opp.finance_user_id)
        self.assertFalse(opp.approver_user_id)

    def test_the_form_shows_the_default_before_it_is_saved(self):
        """`default_get`, not `create`: whoever opens the form sees who the
        building will go to and can change it. Applied after saving, nobody
        would know there was anything to correct."""
        self.env.company.c2p_acquisition_approver_user_id = self.ceo
        defaults = self.env["c2p.property.opportunity"].with_user(self.bd).default_get(["approver_user_id"])
        self.assertEqual(defaults.get("approver_user_id"), self.ceo.id)
