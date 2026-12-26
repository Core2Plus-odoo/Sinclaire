"""BR-038: the owner's document checklist and the three gates it feeds.

The list is the client's own, received 15 December 2026, which closed OD-13.
What is under test:

- the seeded list is the client's seventeen, in their order, with only the
  "(if any)" items and the catch-all optional;
- Business Development collects, Admin verifies, and the same person cannot
  do both to one document;
- each hand-off asks for the level its lane provides - collected before
  Finance and before Admin, verified before records are created;
- the rules sit on the write, so the status bar and an RPC call meet them
  too. Each guard has a negative test, because only a negative test notices
  a control that has gone (CLAUDE.md);
- a company can switch off the hold and the second-person rule (NS-021), each
  switch does only what it says, and a step that passes with documents
  outstanding says so on the record;
- a company can switch off the copy as well (NS-027): a document is then
  marked with nothing attached, its own history says so, and the other two
  rules are where they were.

Runs in CI only.
"""

from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from ..models.document_requirement import COLLECTED
from ..models.document_requirement import DOCUMENT_STATES
from ..models.document_requirement import SATISFIED
from ..models.document_requirement import STATE_LEVEL
from ..models.document_requirement import states_at_least
from ..models.res_company import DOCUMENT_CONTROLS
from .common import attach_copy
from .common import collect_documents
from .common import verify_documents
from .common import walk_to_details

MODULE = "c2p_property_lease"

# The client's list, verbatim in substance and in their order. Typed here on
# purpose: this is the one place the seed is checked against the source
# document rather than against itself.
CLIENT_LIST = [
    "LOI – Head Lease Offer",
    "Title Deed",
    "Owner's Documents",
    "Building Completion Certificate",
    "Floor Affection Plan",
    "Civil Defense Certificate",
    "Comprehensive Insurance Certificate (if any)",
    "Approved Architectural Drawing",
    "List of Units with Sizes and DEWA Premise Numbers",
    "AutoCAD File of Drawing (if any)",
    "Head Lease Agreement (signed by both parties)",
    "Management Contract Letter",
    "Payment Schedule",
    "Cheque Copies",
    "NOC for Advertisement",
    "NOC for Ejari",
    "Other Documents",
]


@tagged("post_install", "-at_install")
class TestOwnerDocumentChecklist(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Checklist Owner"})
        cls.bd = new_test_user(cls.env, login="c2p_doc_bd", groups=f"{MODULE}.group_brokerage_manager")
        cls.finance = new_test_user(cls.env, login="c2p_doc_fin", groups=f"{MODULE}.group_finance")
        cls.ceo = new_test_user(cls.env, login="c2p_doc_ceo", groups=f"{MODULE}.group_ceo")
        cls.admin = new_test_user(cls.env, login="c2p_doc_admin", groups=f"{MODULE}.group_property_administrator")

    _seq = 0

    def _opportunity(self):
        type(self)._seq += 1
        opp = (
            self.env["c2p.property.opportunity"]
            .with_user(self.bd)
            .create(
                {
                    "name": f"Checklist Tower {self._seq}",
                    "landlord_id": self.landlord.id,
                    "plot_no": f"DOC{self._seq:03d}",
                    "apartment_count": 12,
                    "indicative_annual_rent": 1_000_000.0,
                    "finance_user_id": self.finance.id,
                    "approver_user_id": self.ceo.id,
                    "admin_user_id": self.admin.id,
                }
            )
        )
        # Inspected and listed, so the next thing in its way is the checklist
        # these tests are about and not the two stages in front of it.
        return walk_to_details(opp, self.bd)

    def _line(self, opp, code):
        return opp.document_check_ids.filtered(lambda c: c.requirement_id.code == code)

    def _to_accepted(self, opp):
        opp.with_user(self.bd).action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 700_000.0})
        opp.with_user(self.finance).action_return_costing()
        opp.with_user(self.bd).action_send_to_management()
        opp.with_user(self.ceo).action_approve()
        opp.with_user(self.bd).action_record_offer_sent()
        opp.with_user(self.bd).action_record_acceptance()
        return opp

    # ------------------------------------------------------------- the list
    def test_the_seeded_list_is_the_clients_seventeen_in_their_order(self):
        requirements = self.env["c2p.document.requirement"].search(
            [("company_id", "=", False), ("subject", "=", "owner")]
        )
        self.assertEqual(requirements.mapped("name"), CLIENT_LIST)
        self.assertEqual(requirements.mapped("sequence"), list(range(1, 18)))

    def test_only_the_if_any_items_and_the_catch_all_are_optional(self):
        optional = self.env["c2p.document.requirement"].search([("mandatory", "=", False), ("subject", "=", "owner")])
        self.assertEqual(sorted(optional.mapped("code")), ["AUTOCAD", "INSURANCE", "OTHER"])

    def test_every_document_state_has_a_level_and_satisfied_implies_collected(self):
        """The defect this repository keeps having: a subset of states typed
        apart from the selection. Here both come from one table."""
        self.assertEqual({key for key, _label in DOCUMENT_STATES}, set(STATE_LEVEL))
        self.assertTrue(set(states_at_least(SATISFIED)) < set(states_at_least(COLLECTED)))
        self.assertNotIn("received", states_at_least(SATISFIED))

    def test_a_new_opportunity_gets_the_whole_checklist(self):
        opp = self._opportunity()
        self.assertEqual(len(opp.document_check_ids), len(CLIENT_LIST))
        self.assertEqual(set(opp.document_check_ids.mapped("state")), {"required"})
        self.assertFalse(opp.documents_complete)

    # ------------------------------------------- Business Development's lane
    def test_finance_refuses_until_the_ownership_documents_are_collected(self):
        opp = self._opportunity()
        with self.assertRaisesRegex(UserError, "Title Deed"):
            opp.with_user(self.bd).action_send_to_finance()

    def test_collected_is_enough_for_finance_verification_comes_later(self):
        """Verifying is Admin's lane. Asking for it here would make Business
        Development verify its own collection."""
        opp = self._opportunity()
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        opp.with_user(self.bd).action_send_to_finance()
        self.assertEqual(opp.state, "with_finance")

    def test_a_document_cannot_be_received_without_its_copy(self):
        opp = self._opportunity()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.bd).action_receive()

    def test_receiving_records_who_received_it(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.bd)
        line.with_user(self.bd).action_receive()
        self.assertEqual(line.received_by_id, self.bd)
        self.assertEqual(line.level, COLLECTED)

    def test_documentation_opens_without_the_documents_and_holds_the_records(self):
        """The BDM workflow collects these during Documentation, so entering it
        cannot ask for them (NS-016). Creating the records still does."""
        opp = self._to_accepted(self._opportunity_with_sourcing())
        opp.with_user(self.bd).action_hand_to_admin()
        self.assertEqual(opp.state, "with_admin")
        with self.assertRaisesRegex(UserError, "Head Lease Agreement"):
            opp.with_user(self.ceo).action_convert()
        collect_documents(self.env, opp, self.bd)
        verify_documents(opp, self.admin)
        # Insurance, AutoCAD and "other" are still Required and do not block.
        self.assertEqual(self._line(opp, "INSURANCE").state, "required")
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.state, "handover")

    def _opportunity_with_sourcing(self):
        opp = self._opportunity()
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        return opp

    def _to_with_admin(self):
        opp = self._to_accepted(self._opportunity_with_sourcing())
        collect_documents(self.env, opp, self.bd)
        opp.with_user(self.bd).action_hand_to_admin()
        return opp

    # ------------------------------------------------------------ Admin's lane
    def test_received_is_not_verified_so_conversion_refuses(self):
        opp = self._to_with_admin()
        with self.assertRaises(UserError):
            opp.with_user(self.ceo).action_convert()
        verify_documents(opp, self.admin)
        self.assertTrue(opp.documents_complete)
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.state, "handover")

    def test_verification_records_who_verified_it(self):
        opp = self._to_with_admin()
        verify_documents(opp, self.admin)
        self.assertEqual(set(opp.document_check_ids.filtered("mandatory").mapped("verified_by_id")), {self.admin})

    def test_business_development_cannot_verify(self):
        opp = self._opportunity_with_sourcing()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.bd).action_verify()

    def test_whoever_received_a_document_cannot_verify_it(self):
        """The second pair of eyes is a different pair."""
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.admin)
        line.with_user(self.admin).action_receive()
        with self.assertRaises(UserError):
            line.with_user(self.admin).action_verify()

    def test_a_document_with_no_copy_cannot_be_verified(self):
        opp = self._opportunity()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.admin).action_verify()

    def test_uploading_the_copy_marks_it_received_by_the_uploader(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.bd)
        self.assertEqual(line.state, "received")
        self.assertEqual(line.received_by_id, self.bd)

    def test_removing_a_copy_from_a_rejected_document_does_not_receive_it(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.bd)
        attach_copy(self.env, line, self.bd)
        line.with_user(self.admin).action_reject()
        line.with_user(self.bd).write({"attachment_ids": [(3, line.sudo().attachment_ids[:1].id)]})
        self.assertEqual(line.state, "rejected")
        attach_copy(self.env, line, self.bd)
        self.assertEqual(line.state, "received")

    def test_a_rejected_document_holds_the_handover_again(self):
        opp = self._to_with_admin()
        verify_documents(opp, self.admin)
        self._line(opp, "TITLE_DEED").with_user(self.admin).action_reject()
        self.assertFalse(opp.documents_complete)
        with self.assertRaisesRegex(UserError, "Title Deed"):
            opp.with_user(self.ceo).action_convert()

    # ------------------------------------------------------ the transition
    def test_the_status_cannot_be_written_straight_to_verified(self):
        """The guard is on the write, not the button, so the status bar and an
        RPC call meet it too."""
        opp = self._opportunity_with_sourcing()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.bd).write({"state": "verified"})

    def test_a_line_cannot_be_created_already_verified(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        line.sudo().unlink()
        created = (
            self.env["c2p.document.check"]
            .with_user(self.ceo)
            .create(
                {
                    "requirement_id": self.env.ref(f"{MODULE}.doc_req_title_deed").id,
                    "opportunity_id": opp.id,
                    "state": "verified",
                    "verified_by_id": self.ceo.id,
                }
            )
        )
        self.assertEqual(created.state, "required")
        self.assertFalse(created.verified_by_id)

    def test_the_verifier_cannot_be_typed_in(self):
        opp = self._opportunity_with_sourcing()
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.bd).write({"verified_by_id": self.ceo.id, "note": "looks fine"})
        self.assertFalse(line.verified_by_id)

    def test_writing_the_complete_flag_does_not_open_the_gate(self):
        """The gates read the lines. The flag is for the list view."""
        opp = self._opportunity()
        opp.with_user(self.bd).write({"documents_complete": True})
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_send_to_finance()

    # -------------------------------------------------------------- waivers
    def test_a_waiver_needs_senior_management(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.admin).write({"waiver_reason": "Held by the bank; copy to follow."})
        with self.assertRaises(UserError):
            line.with_user(self.admin).action_waive()

    def test_a_waiver_needs_a_reason(self):
        opp = self._opportunity()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.ceo).action_waive()

    def test_a_reasoned_waiver_clears_the_document_and_names_who_approved_it(self):
        opp = self._opportunity()
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.ceo).write({"waiver_reason": "Held by the bank; copy to follow."})
        line.with_user(self.ceo).action_waive()
        self.assertEqual(line.level, SATISFIED)
        self.assertEqual(line.waiver_approved_by_id, self.ceo)

    # ------------------------------------------------------------ rebuilding
    def test_rebuilding_adds_a_new_requirement_and_keeps_what_was_verified(self):
        opp = self._to_with_admin()
        verify_documents(opp, self.admin)
        new = self.env["c2p.document.requirement"].create(
            {"name": "Added Later", "code": "ADDED_LATER", "sequence": 18, "stage": "takeover"}
        )
        opp.action_build_checklist()
        self.assertIn(new, opp.document_check_ids.requirement_id)
        self.assertEqual(self._line(opp, "TITLE_DEED").state, "verified")
        self.assertFalse(opp.documents_complete)

    def test_two_shared_requirements_cannot_share_a_code(self):
        """A SQL UNIQUE over a NULL company accepts the duplicate."""
        with self.assertRaises(ValidationError):
            self.env["c2p.document.requirement"].create({"name": "Second LOI", "code": "LOI"})

    # --------------------------------- the three switches (NS-021, NS-027)
    def test_every_document_control_is_on_until_a_company_switches_it_off(self):
        """BR-038 is the contract; the relaxed setting is a company's choice,
        so a company nobody has configured must hold every rule."""
        company = self.env["res.company"].create({"name": "Unconfigured Property Co"})
        for control in DOCUMENT_CONTROLS:
            self.assertTrue(company[control], control)

    def test_with_the_hold_off_finance_takes_the_building_and_the_gap_is_recorded(self):
        """The step goes through, and what was outstanding is on the record:
        relaxed on purpose has to read differently from quietly gone."""
        opp = self._opportunity()
        self.env.company.c2p_documents_hold_steps = False
        opp.with_user(self.bd).action_send_to_finance()
        self.assertEqual(opp.state, "with_finance")
        note = " ".join(opp.message_ids.mapped("body"))
        self.assertIn("Title Deed", note)
        self.assertIn("switched off", note)
        # Passing the step received nothing: the checklist still says what it lacks.
        self.assertEqual(set(opp.document_check_ids.mapped("state")), {"required"})
        self.assertFalse(opp.documents_complete)

    def test_with_the_hold_off_a_file_that_is_in_leaves_no_note(self):
        opp = self._opportunity_with_sourcing()
        self.env.company.c2p_documents_hold_steps = False
        opp.with_user(self.bd).action_send_to_finance()
        self.assertNotIn("switched off", " ".join(opp.message_ids.mapped("body")))

    def test_with_the_hold_off_the_records_are_created_from_an_unverified_file(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_hold_steps = False
        self._to_accepted(opp)
        opp.with_user(self.bd).action_hand_to_admin()
        opp.with_user(self.ceo).action_convert()
        self.assertEqual(opp.state, "handover")
        self.assertTrue(opp.building_id)
        self.assertIn("Head Lease Agreement", " ".join(opp.message_ids.mapped("body")))

    def test_the_hold_comes_back_when_it_is_switched_back_on(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_hold_steps = False
        self.env.company.c2p_documents_hold_steps = True
        with self.assertRaisesRegex(UserError, "Title Deed"):
            opp.with_user(self.bd).action_send_to_finance()

    def test_with_the_second_person_rule_off_the_receiver_may_verify(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_second_person = False
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.admin)
        line.with_user(self.admin).action_receive()
        line.with_user(self.admin).action_verify()
        self.assertEqual(line.state, "verified")
        # Both halves carry the one person who did them, so the record says so.
        self.assertEqual(line.received_by_id, self.admin)
        self.assertEqual(line.verified_by_id, self.admin)

    def test_the_second_person_switch_does_not_let_business_development_verify(self):
        """Only the same-person refusal is switched. Whose lane verifying is
        stays where it was."""
        opp = self._opportunity_with_sourcing()
        self.env.company.c2p_documents_second_person = False
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.bd).action_verify()

    def test_each_switch_leaves_the_other_rule_in_force(self):
        """Two controls, two switches. One that also relaxed the other would
        be a third setting nobody chose."""
        opp = self._opportunity()
        self.env.company.c2p_documents_hold_steps = False
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.admin)
        with self.assertRaises(UserError):
            line.with_user(self.admin).action_verify()
        self.env.company.write({"c2p_documents_hold_steps": True, "c2p_documents_second_person": False})
        with self.assertRaisesRegex(UserError, "Owner's Documents"):
            opp.with_user(self.bd).action_send_to_finance()

    def test_neither_of_the_other_switches_lets_a_document_be_received_without_its_copy(self):
        """A document marked Received with no copy is a false record, and the
        hold and the second-person rule are not about that. The copy has a
        switch of its own (NS-027) and this is every other control off."""
        opp = self._opportunity()
        others = [control for control in DOCUMENT_CONTROLS if control != "c2p_documents_need_copy"]
        self.assertEqual(len(others), len(DOCUMENT_CONTROLS) - 1)
        self.env.company.write(dict.fromkeys(others, False))
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.bd).action_receive()
        with self.assertRaises(UserError):
            self._line(opp, "TITLE_DEED").with_user(self.admin).action_verify()

    # ------------------------------------------------ the copy (NS-027)
    # The client's first reviewer ticked a document on 25 December 2026 with
    # no file to hand, was refused, and went no further with the checklist.
    # The first two tests failed against main at ad71ec5, where the refusal
    # had no switch.

    def _history(self, line):
        return " ".join(line.message_ids.mapped("body"))

    def test_with_the_copy_switched_off_a_document_is_received_with_nothing_attached(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.bd).action_receive()
        self.assertEqual(line.state, "received")
        self.assertEqual(line.received_by_id, self.bd)
        self.assertFalse(line.sudo().attachment_ids)

    def test_a_document_marked_with_no_copy_says_so_in_its_own_history(self):
        """Received with nothing attached must not read the same as Received.
        Relaxed on purpose leaves a record; quietly gone leaves none."""
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.bd).action_receive()
        self.assertIn("Marked Received with no copy attached", self._history(line))
        self.assertIn("switched off", self._history(line))
        line.with_user(self.admin).action_verify()
        self.assertEqual(line.state, "verified")
        self.assertIn("Marked Verified with no copy attached", self._history(line))

    def test_with_the_copy_switched_off_a_document_that_has_its_copy_leaves_no_note(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        line = self._line(opp, "TITLE_DEED")
        attach_copy(self.env, line, self.bd)
        line.with_user(self.admin).action_verify()
        self.assertEqual(line.state, "verified")
        self.assertNotIn("no copy attached", self._history(line))

    def test_the_copy_switch_does_not_let_the_receiver_verify(self):
        """One control, one switch: the second pair of eyes is still asked
        for, on a document that has no copy as on one that has."""
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.admin).action_receive()
        with self.assertRaisesRegex(UserError, "someone else must judge it"):
            line.with_user(self.admin).action_verify()

    def test_the_copy_switch_does_not_let_business_development_verify(self):
        """Received by Admin, so that the only rule left to refuse Business
        Development is whose lane verifying is. With Business Development as
        the receiver as well, the second-person rule refused first and this
        passed with the lane check taken out."""
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        line = self._line(opp, "TITLE_DEED")
        line.with_user(self.admin).action_receive()
        with self.assertRaisesRegex(UserError, "Property Management's check"):
            line.with_user(self.bd).action_verify()

    def test_the_copy_switch_does_not_let_a_step_through_with_documents_outstanding(self):
        """Ticking is still asked for. Only what a tick needs has changed."""
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        with self.assertRaisesRegex(UserError, "Title Deed"):
            opp.with_user(self.bd).action_send_to_finance()

    def test_the_copy_switch_does_not_verify_a_document_nobody_received(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        with self.assertRaisesRegex(UserError, "not on file yet"):
            self._line(opp, "TITLE_DEED").with_user(self.admin).action_verify()

    def test_a_waiver_still_needs_its_reason_with_the_copy_switched_off(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        with self.assertRaisesRegex(UserError, "Record why"):
            self._line(opp, "TITLE_DEED").with_user(self.ceo).action_waive()

    def test_the_copy_is_asked_for_again_when_it_is_switched_back_on(self):
        opp = self._opportunity()
        self.env.company.c2p_documents_need_copy = False
        self.env.company.c2p_documents_need_copy = True
        with self.assertRaisesRegex(UserError, "Attach the copy"):
            self._line(opp, "TITLE_DEED").with_user(self.bd).action_receive()

    def test_switching_a_control_is_recorded_against_the_company(self):
        """Walks DOCUMENT_CONTROLS, so a control added to the company cannot
        be switched without a record of who switched it and which way."""
        company = self.env.company
        for control in DOCUMENT_CONTROLS:
            label = company._fields[control]._description_string(self.env)
            company.write({control: False})
            company.write({control: True})
            notes = company.partner_id.message_ids.filtered(lambda m, label=label: label in (m.body or ""))
            self.assertEqual(len(notes), 2, control)
            self.assertEqual(sum("OFF" in note.body for note in notes), 1, control)

    def test_writing_a_control_to_the_value_it_has_records_nothing(self):
        company = self.env.company
        before = len(company.partner_id.message_ids)
        company.write(dict.fromkeys(DOCUMENT_CONTROLS, True))
        self.assertEqual(len(company.partner_id.message_ids), before)
