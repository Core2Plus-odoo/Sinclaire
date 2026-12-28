"""A building's hand-offs: the to-do that asks for a step goes when the step is taken.

`_hand_to` leaves the next person a to-do at each move, and
`test_property_opportunity` holds that half. Until NS-028 nothing took one away
again. Each move added a to-do and left the last one open, so on 28 December
2026 the production database had eleven open on five buildings, ten of them
for a step already taken and four of those on a building already handed over.

What is under test:

- taking the step marks its to-do done for whoever took it, and takes it off
  the list of anybody else it was waiting on;
- after any move, the only hand-off open on a building is the one that move
  made - walked along the whole pipeline and along its side roads;
- a to-do somebody added to the building themselves is left alone, which is
  why the hand-off has an activity type of its own;
- the upgrade moves the hand-offs an earlier version left open to that type,
  keeps their words, logs every row with what puts it back, and touches
  nothing else.

The tests of the rule fail against main at 77dd86e, with only the activity
type and the name they import added so that they load. The ones that pass on
both say so, and say why they are here.

Runs in CI only.
"""

import importlib.util
import logging

from odoo import fields
from odoo.tests import tagged
from odoo.tools.misc import file_path

from ..models.property_opportunity import HANDOFF_ACTIVITY
from ..models.property_opportunity import STATE_MOVE_CONTEXT_KEY
from .common import collect_documents
from .common import verify_documents
from .test_bdm_workflow import BdmWorkflowCase

MODULE = "c2p_property_lease"
GENERAL_TODO = "mail.mail_activity_data_todo"
COST_IT = "Cost this property and recommend an annual figure"


@tagged("post_install", "-at_install")
class TestAcquisitionHandoffs(BdmWorkflowCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.handoff = cls.env.ref(HANDOFF_ACTIVITY)
        cls.general = cls.env.ref(GENERAL_TODO)

    def _handoffs(self, opp):
        """Every hand-off on the building, open or done. Read as the
        superuser: what exists, not what one user may see."""
        return (
            self.env["mail.activity"]
            .with_context(active_test=False)
            .search(
                [
                    ("res_model", "=", "c2p.property.opportunity"),
                    ("res_id", "=", opp.id),
                    ("activity_type_id", "=", self.handoff.id),
                ]
            )
        )

    def _waiting_on(self, opp):
        return self._handoffs(opp).filtered("active").user_id

    def _with_finance(self, **kw):
        opp = self._detailed(**kw)
        opp.action_send_to_finance()
        return opp

    def _move(self, opp, step, what):
        """Take one step and hold the rule to it: whatever was open before the
        step is no longer open after it. Returns who the step handed it to."""
        earlier = self._handoffs(opp)
        step()
        still_open = (self._handoffs(opp) & earlier).filtered("active")
        self.assertFalse(
            still_open,
            f"after {what}, still open from an earlier step: {still_open.mapped('summary')}",
        )
        made = (self._handoffs(opp) - earlier).filtered("active")
        self.assertLessEqual(len(made), 1, f"{what} handed the building to more than one person")
        return made.user_id

    # ------------------------------------------------------------- the rule
    def test_the_hand_off_is_its_own_kind_of_to_do_and_says_what_is_asked(self):
        """The type is new; the words are the step's own. A type with a
        default summary would have replaced them, so the pair is pinned."""
        opp = self._with_finance()
        todo = self._handoffs(opp).filtered(lambda a: a.user_id == self.finance)
        self.assertEqual(len(todo), 1)
        self.assertEqual(todo.summary, COST_IT)
        self.assertTrue(todo.active)
        self.assertTrue(todo.automated)
        self.assertEqual(todo.date_deadline, fields.Date.context_today(opp))

    def test_taking_the_step_marks_its_to_do_done_for_whoever_took_it(self):
        """The regression. Finance costed the building, sent it back, and
        was still asked to cost it."""
        opp = self._with_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        self.assertEqual(opp.state, "costed")
        todo = self._handoffs(opp).filtered(lambda a: a.user_id == self.finance)
        self.assertEqual(len(todo), 1)
        self.assertFalse(todo.active)
        self.assertTrue(todo.date_done)
        self.assertEqual(todo.summary, COST_IT)
        self.assertNotIn(self.finance, self._waiting_on(opp))

    def test_a_step_somebody_else_took_comes_off_the_first_persons_list(self):
        """Business Development lets the building go while Finance still has
        it. Finance did nothing, so nothing is marked done in Finance's name;
        the to-do is gone."""
        opp = self._with_finance()
        self.assertIn(self.finance, self._waiting_on(opp))
        opp.action_decline()
        self.assertEqual(opp.state, "declined")
        self.assertFalse(self._handoffs(opp).filtered(lambda a: a.user_id == self.finance))
        self.assertFalse(self._waiting_on(opp))

    def test_a_building_walked_to_handed_over_leaves_nobody_a_step_already_taken(self):
        """Every move from lead to handed over, by the person whose move it
        is. After each one the only hand-off open is the one it made, and at
        the end there is none.

        Who is handed the building is read from what each move does and is not
        typed here a second time. The four roles at the end are there so that
        a walk which handed it to nobody cannot pass."""
        opp = self._lead(inspected_by_id=self.bd.id)
        collect_documents(self.env, opp, self.bd, stage="sourcing")
        today = fields.Date.context_today(opp)
        handed_to = self.env["res.users"]

        handed_to |= self._move(opp, opp.action_start_inspection, "Start Site Inspection")
        opp.write({"inspection_date": today, "inspection_status": "suitable"})
        handed_to |= self._move(opp, opp.action_record_inspection, "Inspection Done")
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
        handed_to |= self._move(opp, opp.action_send_to_finance, "Send to Finance")
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        handed_to |= self._move(opp, opp.with_user(self.finance).action_return_costing, "Return Costing")
        handed_to |= self._move(opp, opp.action_send_to_management, "Send to Management")
        handed_to |= self._move(opp, opp.with_user(self.ceo).action_approve, "Approve Terms")
        handed_to |= self._move(opp, opp.action_record_offer_sent, "Offer Sent")
        handed_to |= self._move(opp, opp.action_record_acceptance, "Owner Accepted")
        collect_documents(self.env, opp, self.bd)
        handed_to |= self._move(opp, opp.action_hand_to_admin, "Hand to Admin")
        verify_documents(opp, self.admin)
        handed_to |= self._move(opp, opp.with_user(self.ceo).action_convert, "Verify & Create Records")
        opp.with_user(self.admin).write({"handover_date": today})
        opp.with_user(self.admin).action_confirm_unit_inventory()
        handed_to |= self._move(opp, opp.with_user(self.admin).action_complete_handover, "Complete Handover")

        self.assertEqual(opp.state, "handed_over")
        self.assertFalse(self._waiting_on(opp))
        self.assertEqual(handed_to, self.bd | self.finance | self.ceo | self.admin)

    def test_the_side_roads_leave_one_to_do_at_most(self):
        """Sent back, negotiated and resubmitted: the loops the flow chart
        draws, where a building passes through the same step twice."""
        opp = self._with_management()
        sent_back_to = self._move(opp, opp.with_user(self.ceo).action_request_revision, "Send Back")
        self.assertEqual(sent_back_to, self.finance)
        self.assertEqual(self._waiting_on(opp), self.finance)
        self._move(opp, opp.action_send_to_management, "Send to Management, again")
        self.assertEqual(self._waiting_on(opp), self.ceo)
        self._move(opp, opp.with_user(self.ceo).action_approve, "Approve Terms")
        self._move(opp, opp.action_record_offer_sent, "Offer Sent")
        self.assertEqual(self._move(opp, opp.action_negotiate, "Owner Wants Changes"), self.bd)
        self._move(opp, opp.action_resubmit_offer, "Resubmit Offer")
        self.assertFalse(self._waiting_on(opp))

    def test_a_rejection_is_left_with_whoever_sourced_the_building(self):
        """The last hand-off there will be: it tells them, and no later move
        closes it. Only the approver's own goes."""
        opp = self._with_management()
        opp.with_user(self.ceo).write({"decision_note": "The landlord's figure leaves no margin."})
        self._move(opp, opp.with_user(self.ceo).action_reject, "Reject")
        self.assertEqual(opp.state, "declined")
        self.assertEqual(self._waiting_on(opp), self.bd)

    def test_withdrawing_a_building_leaves_nobody_waiting(self):
        opp = self._with_management()
        self.assertEqual(self._waiting_on(opp), self.ceo)
        self._move(opp, opp.action_withdraw, "Withdraw")
        self.assertFalse(self._waiting_on(opp))
        self.assertFalse(self._handoffs(opp).filtered(lambda a: a.user_id == self.ceo))

    def test_a_reminder_somebody_added_to_the_building_survives_its_moves(self):
        """Why the hand-off has an activity type of its own. Closing by the
        general To-Do type would take a reminder that is nothing to do with
        the step. Passes on the old code, which closed nothing."""
        opp = self._detailed()
        reminder = opp.activity_schedule(
            GENERAL_TODO, summary="Ring the owner about the title deed", user_id=self.bd.id
        )
        opp.action_send_to_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        self.assertTrue(reminder.exists())
        self.assertTrue(reminder.active)

    def test_a_change_that_is_not_a_move_closes_nothing(self):
        """Finance entering the figure is not Finance returning it, and a
        step written over itself has gone nowhere. Here for the day the rule
        is hung on every write and not on the move: with it there, Finance's
        to-do went as Finance typed the figure."""
        opp = self._with_finance()
        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        self.assertEqual(self._waiting_on(opp), self.finance)
        opp.with_context(**{STATE_MOVE_CONTEXT_KEY: True}).write({"state": "with_finance"})
        self.assertEqual(self._waiting_on(opp), self.finance)

    # ---------------------------------------------------------- the upgrade
    def _upgrade_script(self):
        script = file_path(f"{MODULE}/migrations/20.0.1.54.0/post-migrate.py")
        spec = importlib.util.spec_from_file_location("_c2p_mig_20_0_1_54_0", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _upgrade(self, module, version="20.0.1.53.0"):
        """Odoo runs an upgrade script with nothing waiting to be written. A
        test has just written through the ORM, and the script reads the rows
        themselves, so what the test did is flushed first."""
        self.env.flush_all()
        module.migrate(self.env.cr, version)
        self.env.invalidate_all()

    def _left_by_an_earlier_version(self, opp, user, summary=COST_IT):
        """A hand-off as 20.0.1.53.0 scheduled it: Odoo's general To-Do."""
        return opp.activity_schedule(GENERAL_TODO, summary=summary, user_id=user.id)

    def test_the_upgrade_moves_an_open_hand_off_to_its_own_type_and_keeps_its_words(self):
        """20.0.1.54.0's script, run as Odoo runs it. The log names every row
        it moved with the statement that puts the old type back, and a second
        run moves nothing."""
        opp = self._detailed()
        old = self._left_by_an_earlier_version(opp, self.finance)
        deadline = old.date_deadline
        module = self._upgrade_script()

        with self.assertLogs(module._logger, level=logging.INFO) as captured:
            self._upgrade(module)
        self.assertEqual(old.activity_type_id, self.handoff)
        self.assertEqual(old.summary, COST_IT)
        self.assertEqual(old.user_id, self.finance)
        self.assertEqual(old.date_deadline, deadline)
        self.assertTrue(old.active)
        reversal = [line for line in captured.output if "to reverse" in line]
        self.assertEqual(len(reversal), 1, captured.output)
        self.assertIn(f"SET activity_type_id = {self.general.id} ", reversal[0])
        self.assertRegex(reversal[0].split("IN (")[1], rf"\b{old.id}\b")

        with self.assertLogs(module._logger, level=logging.INFO) as again:
            self._upgrade(module)
        self.assertFalse([line for line in again.output if "to reverse" in line])
        self.assertIn("nothing to migrate", "\n".join(again.output))

    def test_the_upgrade_moves_only_hand_offs_that_are_still_open(self):
        """A to-do somebody added by hand, a to-do on something that is not a
        building acquisition, and a hand-off already done: each is the general
        To-Do before and after, and none is named in the log."""
        opp = self._detailed()
        by_hand = self.env["mail.activity"].create(
            {
                "res_model_id": self.env["ir.model"]._get("c2p.property.opportunity").id,
                "res_id": opp.id,
                "activity_type_id": self.general.id,
                "summary": "Ring the owner about the title deed",
                "user_id": self.bd.id,
            }
        )
        self.assertFalse(by_hand.automated)
        elsewhere = self.landlord.activity_schedule(
            GENERAL_TODO, summary="Send the owner the draft agreement", user_id=self.bd.id
        )
        done = self._left_by_an_earlier_version(opp, self.bd, "Inspect the building and record what you find")
        done.action_feedback()
        moved = self._left_by_an_earlier_version(opp, self.finance)
        module = self._upgrade_script()

        with self.assertLogs(module._logger, level=logging.INFO) as captured:
            self._upgrade(module)
        self.assertEqual(moved.activity_type_id, self.handoff)
        reversal = next(line for line in captured.output if "to reverse" in line)
        for untouched in (by_hand, elsewhere, done):
            self.assertEqual(untouched.activity_type_id, self.general)
            self.assertNotRegex(reversal.split("IN (")[1], rf"\b{untouched.id}\b")

    def test_after_the_upgrade_the_next_move_closes_what_an_earlier_version_left(self):
        """What the script is for. A building with Finance carries the
        inspector's to-do from a step long taken, as the production database
        did; once moved to the new type it goes with the building's next
        move."""
        opp = self._with_finance()
        stale = self._left_by_an_earlier_version(opp, self.bd, "Inspect the building and record what you find")
        self._upgrade(self._upgrade_script())
        self.assertEqual(self._waiting_on(opp), self.bd | self.finance)

        opp.with_user(self.finance).write({"proposed_annual_cost": 250_000.0})
        opp.with_user(self.finance).action_return_costing()
        self.assertFalse(self._waiting_on(opp))
        self.assertFalse(stale.exists())

    def test_a_fresh_install_runs_no_upgrade(self):
        """`version` is empty on an install, where nothing predates the rule."""
        opp = self._detailed()
        old = self._left_by_an_earlier_version(opp, self.finance)
        self._upgrade(self._upgrade_script(), version=None)
        self.assertEqual(old.activity_type_id, self.general)
