"""NS-025: three decisions are taken in Odoo's Approvals app, by the people named there.

A cheque exception (BR-075), a cheque hold (BR-187) and a third-party
undertaking (BR-045) each kept an approval step of their own. Who may approve
them is the client's to say (OD-11), and it is now said by naming approvers on
an approval type. The properties under test are the ones that keep that a
control rather than a routing convenience:

- nobody named leaves a record exactly where it was, on its own buttons;
- with somebody named, the record is decided by that person's decision in
  Approvals and by nothing else, and still passes its own gates;
- the requester is never one of their own approvers;
- a decision is recorded by the approver it belongs to, the approvers of a
  request are fixed when it is raised, and neither record moves without the
  other once the decision is made.

Several of the refusals are paired with a test of what Approvals does by
itself on a request raised by hand. Those pairs are deliberate: the first
half shows the bridge leaves an ordinary request alone, and it is also what
makes the second half mean something - a refusal proves nothing about a rule
if the app would have refused anyway.

**Where these run.** This module depends on an Enterprise app, so CI skips it
(tools/ci_addons.py). The suite runs on a database that has Approvals.
"""

from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import Command
from odoo import fields
from odoo.addons.c2p_property_lease.tests.common import complete_tenant_file
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user
from odoo.tools import mute_logger
from odoo.tools.binary import BinaryBytes

MIXIN = "c2p.approval.linked.mixin"

PAYER_IDS = {
    name: BinaryBytes(b"%PDF-1.4 test copy", filename="id.pdf")
    for name in ("payer_passport", "payer_visa", "payer_emirates_id")
}


class ApprovalBridgeCase(TransactionCase):
    """People, a building, and the three approval types with nobody named."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Bridge Tenant"})
        cls.payer = cls.env["res.partner"].create({"name": "Bridge Employer"})
        landlord = cls.env["res.partner"].create({"name": "Bridge Landlord"})
        plan = cls.env["account.analytic.plan"].create({"name": "Bridge Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Bridge Tower",
                "code": "BRG",
                "owner_id": landlord.id,
                # BR-018 refuses release without an analytic account.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Bridge Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.agent = new_test_user(
            cls.env, login="c2p_brg_agent", groups="c2p_property_lease.group_property_user", name="Bridge Agent"
        )
        cls.manager = new_test_user(
            cls.env, login="c2p_brg_manager", groups="c2p_property_lease.group_property_manager", name="Bridge Manager"
        )
        # Named on the approval types and holding NO property role: the point
        # of the change is that the approval type says who decides.
        cls.approver = new_test_user(
            cls.env, login="c2p_brg_approver", groups="base.group_user", name="Bridge Approver"
        )
        cls.second_approver = new_test_user(
            cls.env, login="c2p_brg_approver_2", groups="base.group_user", name="Second Bridge Approver"
        )
        # Named on a type AND able to raise the records it decides.
        cls.approving_agent = new_test_user(
            cls.env,
            login="c2p_brg_approving_agent",
            groups="c2p_property_lease.group_property_user",
            name="Bridge Approving Agent",
        )
        # Approvals' own senior roles, named on nothing.
        cls.officer = new_test_user(
            cls.env, login="c2p_brg_officer", groups="approvals.group_approval_user", name="Bridge Approvals Officer"
        )
        cls.exception_type = cls.env.ref("c2p_property_approvals.approval_category_cheque_exception")
        cls.hold_type = cls.env.ref("c2p_property_approvals.approval_category_cheque_hold")
        cls.undertaking_type = cls.env.ref("c2p_property_approvals.approval_category_cheque_undertaking")
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )

    _unit_seq = 0

    def _name(self, approval_type, *users, minimum=1):
        """Name approvers on a type, as its administrator would in Approvals."""
        approval_type.write(
            {
                "approver_ids": [Command.clear()] + [Command.create({"user_id": user.id}) for user in users],
                "approval_minimum": minimum,
            }
        )

    def _lease(self):
        type(self)._unit_seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"BRG-{self._unit_seq:03d}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2200001",
            }
        )
        unit.sudo().action_release()
        today = fields.Date.context_today(self.env.user)
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_rent": 120000.0,
                "cheque_count": "4",
            }
        )
        complete_tenant_file(lease)
        return lease

    def _exception(self, user=None):
        return (
            self.env["c2p.lease.cheque.exception"]
            .with_user(user or self.agent)
            .create(
                {
                    "lease_id": self._lease().id,
                    "reason": "Tenant relocating from abroad; two cheques follow on arrival.",
                    "conditions": "Remaining cheques before the second instalment falls due.",
                    "deadline": fields.Date.context_today(self.env.user) + timedelta(days=14),
                    "responsible_user_id": self.agent.id,
                }
            )
        )

    def _hold(self, user=None):
        if not self.journal or not self.journal.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method in this database")
        cheque = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 30000.0,
                "date": fields.Date.context_today(self.env.user) + timedelta(days=30),
                "journal_id": self.journal.id,
                "payment_method_line_id": self.journal.inbound_payment_method_line_ids[:1].id,
                "cheque_no": "BRG-0001",
            }
        )
        cheque.with_context(**{cheque.PDC_MOVE_CONTEXT_KEY: True}).write({"pdc_state": "held"})
        return (
            self.env["c2p.cheque.hold.request"]
            .with_user(user or self.agent)
            .create(
                {
                    "payment_id": cheque.id,
                    "new_date": cheque.date + timedelta(days=30),
                    "reason": "Tenant's salary is paid late this month.",
                }
            )
        )

    def _undertaking(self, user=None, **kw):
        values = {
            "lease_id": self._lease().id,
            "drawer_partner_id": self.payer.id,
            "relationship": "employer",
            "undertaking_signed": True,
            "responsibility_accepted": True,
            **PAYER_IDS,
        }
        values.update(kw)
        return self.env["c2p.cheque.undertaking"].with_user(user or self.agent).create(values)

    def _line(self, request, user):
        return request.sudo().approver_ids.filtered(lambda line: line.user_id == user)

    def _ordinary_request(self, *approvers, minimum=1):
        """A request raised by hand in Approvals, deciding nothing of ours."""
        approval_type = self.env["approval.category"].create(
            {
                "name": "Bridge test: an ordinary type",
                "approver_ids": [Command.create({"user_id": user.id}) for user in approvers],
                "approval_minimum": minimum,
            }
        )
        request = (
            self.env["approval.request"]
            .with_user(self.agent)
            .create({"name": "An ordinary request", "category_id": approval_type.id, "request_owner_id": self.agent.id})
        )
        request.action_confirm()
        return request


@tagged("post_install", "-at_install")
class TestChequeExceptionInApprovals(ApprovalBridgeCase):
    # ------------------------------------------------------- nobody is named
    def test_with_nobody_named_an_exception_stays_on_its_own_buttons(self):
        """Installing the module changes nothing until approvers are named."""
        exception = self._exception()
        self.assertFalse(exception.approval_request_id)
        exception.with_user(self.manager).action_approve()
        self.assertEqual(exception.state, "approved")
        self.assertEqual(exception.approved_by_id, self.manager)

    # ------------------------------------------------------- somebody is named
    def test_an_exception_is_sent_to_the_people_named_on_its_approval_type(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        self.assertTrue(request)
        self.assertEqual(request.category_id, self.exception_type)
        self.assertEqual(request.request_owner_id, self.agent)
        self.assertEqual(request.approver_ids.user_id, self.approver)
        self.assertEqual(request.request_status, "pending")
        self.assertEqual(exception.state, "draft")
        # What the approver is asked to judge travels with the request.
        self.assertIn("Tenant relocating from abroad", request.reason)
        self.assertEqual(request.partner_id, self.tenant)
        # Nought is a fact too. It was dropped from the first version of the
        # summary, which tested values against False - and 0 == False.
        self.assertIn("<strong>Cheques received:</strong> 0", request.reason)

    def test_the_named_approver_approving_in_approvals_approves_the_exception(self):
        """And is recorded as having decided it, holding no property role."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        self.assertFalse(self.approver.has_group("c2p_property_lease.group_property_manager"))
        request.with_user(self.approver).action_approve()
        self.assertEqual(request.request_status, "approved")
        self.assertEqual(exception.state, "approved")
        self.assertEqual(exception.approved_by_id, self.approver)
        # The effect is the lease module's own: the follow-up BR-075 asks for.
        self.assertTrue(exception.sudo().activity_ids.filtered(lambda a: a.user_id == self.agent))

    def test_a_refusal_in_approvals_rejects_the_exception(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        exception.sudo().approval_request_id.with_user(self.approver).action_refuse()
        self.assertEqual(exception.state, "rejected")
        self.assertEqual(exception.approved_by_id, self.approver)

    def test_a_property_manager_can_no_longer_decide_it_on_the_record(self):
        """Two ways to decide would be two records free to disagree."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            exception.with_user(self.manager).action_approve()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            exception.with_user(self.manager).action_reject()
        self.assertEqual(exception.state, "draft")

    def test_the_refusal_is_on_the_write_and_not_only_in_the_button(self):
        """`state` is a field. The exception's own context key excuses nothing here."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            exception.with_user(self.manager).with_context(c2p_exception_state_recorded=True).write(
                {"state": "approved"}
            )
        self.assertEqual(exception.state, "draft")

    def test_two_approvals_are_needed_where_the_type_asks_for_two(self):
        self._name(self.exception_type, self.approver, self.second_approver, minimum=2)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        request.with_user(self.approver).action_approve()
        self.assertEqual(exception.state, "draft")
        request.with_user(self.second_approver).action_approve()
        self.assertEqual(exception.state, "approved")
        self.assertEqual(exception.approved_by_id, self.second_approver)

    # ------------------------------------------------- never their own approver
    def test_the_requester_is_left_off_their_own_request(self):
        """BRD §8.4, whatever the approval type says."""
        self._name(self.exception_type, self.approving_agent, self.approver)
        exception = self._exception(user=self.approving_agent)
        request = exception.sudo().approval_request_id
        self.assertEqual(request.approver_ids.user_id, self.approver)
        self.assertEqual(request.request_status, "pending")

    def test_a_type_naming_only_the_requester_leaves_the_exception_on_its_buttons(self):
        """A request nobody may approve is worse than the rule it replaced."""
        self._name(self.exception_type, self.approving_agent)
        exception = self._exception(user=self.approving_agent)
        self.assertFalse(exception.approval_request_id)
        self.assertIn("No approval request was raised", exception.sudo().message_ids[:1].body)
        # ...where the old rule still refuses the requester and admits a manager.
        exception.with_user(self.manager).action_approve()
        self.assertEqual(exception.state, "approved")

    def test_a_type_asking_for_more_approvers_than_it_has_left_does_the_same(self):
        self._name(self.exception_type, self.approving_agent, self.approver, minimum=2)
        exception = self._exception(user=self.approving_agent)
        self.assertFalse(exception.approval_request_id)

    # --------------------------------------------- the decision is their own
    def test_an_approvals_officer_decides_any_line_of_an_ordinary_request(self):
        """What the app does by itself: the role is named for approving all
        requests. The next test is the same act on a request of ours."""
        request = self._ordinary_request(self.approver)
        self._line(request, self.approver).with_user(self.officer).action_approve()
        self.assertEqual(request.request_status, "approved")

    def test_nobody_records_a_decision_on_another_approvers_line(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        line = self._line(request, self.approver)
        with self.assertRaisesRegex(UserError, "Only Bridge Approver can record"):
            line.with_user(self.officer).action_approve()
        with self.assertRaisesRegex(UserError, "Only Bridge Approver can record"):
            line.with_user(self.officer).action_refuse()
        self.assertEqual(exception.state, "draft")

    def test_the_superuser_is_not_on_the_line_either(self):
        """`sudo()` lifts access rules. It does not make root the approver."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        line = self._line(exception.sudo().approval_request_id, self.approver)
        with self.assertRaisesRegex(UserError, "Only Bridge Approver can record"):
            line.sudo().write({"status": "approved"})
        self.assertEqual(exception.state, "draft")

    def test_the_status_of_a_request_of_ours_is_not_written_by_hand(self):
        """It is computed from the lines, and a computed field is still a field."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        with self.assertRaises(UserError):
            exception.sudo().approval_request_id.write({"request_status": "approved"})
        self.assertEqual(exception.state, "draft")

    # ------------------------------------------------- the approvers are fixed
    def test_an_ordinary_request_can_gain_an_approver(self):
        """What the app does by itself, so the refusal below is the bridge's."""
        request = self._ordinary_request(self.approver)
        request.sudo().write({"approver_ids": [Command.create({"user_id": self.second_approver.id})]})
        self.assertIn(self.second_approver, request.approver_ids.user_id)

    def test_approvers_cannot_be_added_to_a_request_of_ours(self):
        """Otherwise the requester's choice of approver is one edit away."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        with self.assertRaisesRegex(UserError, "cannot be added, removed or replaced"):
            request.write({"approver_ids": [Command.create({"user_id": self.second_approver.id})]})
        with self.assertRaisesRegex(UserError, "cannot be added, removed or replaced"):
            self.env["approval.approver"].create({"request_id": request.id, "user_id": self.second_approver.id})

    def test_approvers_cannot_be_removed_or_swapped_on_a_request_of_ours(self):
        """Approvals asks for the smaller of its minimum and the lines present,
        so a line removed is an approval no longer needed."""
        self._name(self.exception_type, self.approver, self.second_approver, minimum=2)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        with self.assertRaisesRegex(UserError, "cannot be added, removed or replaced"):
            self._line(request, self.second_approver).unlink()
        with self.assertRaisesRegex(UserError, "cannot be added, removed or replaced"):
            self._line(request, self.second_approver).write({"user_id": self.officer.id})
        self.assertEqual(len(request.approver_ids), 2)

    def test_the_request_keeps_its_type_and_its_requester(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        with self.assertRaises(UserError):
            request.write({"request_owner_id": self.manager.id})
        with self.assertRaises(UserError):
            request.write({"category_id": self.hold_type.id})

    # -------------------------------------------------- one story, two records
    def test_an_approval_of_an_ordinary_request_can_be_taken_back(self):
        """What the app does by itself, so the refusal below is the bridge's."""
        request = self._ordinary_request(self.approver)
        request.with_user(self.approver).action_approve()
        request.with_user(self.approver).action_withdraw()
        self.assertEqual(request.request_status, "pending")

    def test_an_approval_cannot_be_taken_back_once_the_exception_is_approved(self):
        """The tenancy may already have been activated on the strength of it."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        request.with_user(self.approver).action_approve()
        with self.assertRaisesRegex(UserError, "cannot change any more"):
            request.with_user(self.approver).action_withdraw()
        with self.assertRaisesRegex(UserError, "cannot change any more"):
            request.with_user(self.agent).action_cancel()
        with self.assertRaisesRegex(UserError, "cannot change any more"):
            request.action_draft()
        self.assertEqual(request.request_status, "approved")
        self.assertEqual(exception.state, "approved")

    def test_the_link_is_set_when_the_request_is_raised_and_by_nothing_else(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        # Cleared, the record would be back on its own buttons.
        with self.assertRaisesRegex(UserError, "cannot be set, changed or cleared by hand"):
            exception.sudo().write({"approval_request_id": False})
        # Created pointing at somebody else's approved request, it would be
        # one write from approved. The value is dropped and its own is raised.
        other = self.env["c2p.lease.cheque.exception"].create(
            {
                "lease_id": self._lease().id,
                "reason": "A second case.",
                "conditions": "As agreed.",
                "deadline": fields.Date.context_today(self.env.user) + timedelta(days=7),
                "responsible_user_id": self.agent.id,
                "approval_request_id": request.id,
            }
        )
        self.assertNotEqual(other.approval_request_id, request)

    def test_a_request_of_ours_cannot_be_deleted(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            request.unlink()

    def test_an_ordinary_request_can_be_cancelled_by_its_owner(self):
        """What the app does by itself, so the refusal below is the bridge's."""
        request = self._ordinary_request(self.approver)
        request.with_user(self.agent).action_cancel()
        self.assertEqual(request.request_status, "cancel")

    def test_the_request_behind_an_exception_cannot_be_cancelled(self):
        """An exception is rejected, never withdrawn, so a cancelled request
        would leave it Requested with nothing able to move it. Run on the
        Enterprise build, that is what happened: the owner could cancel the
        request and then held no right to take it back to draft."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        with self.assertRaisesRegex(UserError, "cannot be taken back once it has been raised"):
            request.with_user(self.agent).action_cancel()
        self.assertEqual(request.request_status, "pending")
        self.assertEqual(exception.state, "draft")
        # It is still the approver's to decide.
        request.with_user(self.approver).action_refuse()
        self.assertEqual(exception.state, "rejected")

    def test_a_request_of_ours_sent_back_to_draft_can_be_submitted_again(self):
        """Back to Draft is not a decision and unsays none. The lines return
        to New and the exception waits, as it was waiting before."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        request.action_draft()
        self.assertEqual(request.request_status, "new")
        self.assertEqual(exception.state, "draft")
        request.action_confirm()
        request.with_user(self.approver).action_approve()
        self.assertEqual(exception.state, "approved")

    def test_the_follow_up_still_closes_an_exception_approved_in_approvals(self):
        """Fulfilled and Deadline Missed come after an approval and beside it."""
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        exception.sudo().approval_request_id.with_user(self.approver).action_approve()
        # In SQL, as the lease module's own test does: `_check_deadline`
        # refuses a past date, which is the rule and not what is under test.
        exception.flush_recordset()
        self.env.cr.execute(
            "UPDATE c2p_lease_cheque_exception SET deadline = %s WHERE id = %s",
            (fields.Date.context_today(self.env.user) - timedelta(days=1), exception.id),
        )
        exception.invalidate_recordset()
        self.env["c2p.lease.cheque.exception"]._cron_cheque_exception_followup()
        self.assertEqual(exception.state, "breached")
        self.assertEqual(exception.sudo().approval_request_id.request_status, "approved")

    # ------------------------------------------------------------- the screen
    def test_the_records_own_buttons_give_way_to_the_request(self):
        """The condition is added to each button's own, not written over it."""
        # Read as a manager: the buttons carry `groups=`, and an arch is sent
        # with what the reader may not use already taken out of it.
        arch = self.env["c2p.lease.cheque.exception"].with_user(self.manager).get_view(view_type="form")["arch"]
        self.assertIn("(state != 'draft') or (approval_request_id)", arch)
        self.assertIn('name="approval_request_id"', arch)

    def test_the_request_says_what_it_was_raised_from(self):
        self._name(self.exception_type, self.approver)
        exception = self._exception()
        request = exception.sudo().approval_request_id
        self.assertIn(exception.sudo().lease_id.display_name, request.c2p_linked_label)
        action = request.action_c2p_open_linked()
        self.assertEqual((action["res_model"], action["res_id"]), (exception._name, exception.id))
        self.assertFalse(self._ordinary_request(self.approver).c2p_linked_label)


@tagged("post_install", "-at_install")
class TestChequeHoldInApprovals(ApprovalBridgeCase):
    def test_a_hold_approved_in_approvals_moves_the_cheque(self):
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        cheque = hold.sudo().payment_id
        request = hold.sudo().approval_request_id
        self.assertEqual(request.request_status, "pending")
        request.with_user(self.approver).action_approve()
        self.assertEqual(hold.state, "approved")
        self.assertEqual(hold.decided_by_id, self.approver)
        self.assertEqual(cheque.date, hold.new_date)

    def test_a_hold_refused_in_approvals_leaves_the_cheque_alone(self):
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        due = hold.sudo().payment_id.date
        hold.sudo().approval_request_id.with_user(self.approver).action_refuse()
        self.assertEqual(hold.state, "rejected")
        self.assertEqual(hold.sudo().payment_id.date, due)

    def test_a_property_manager_can_no_longer_decide_a_hold_on_the_record(self):
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            hold.with_user(self.manager).action_approve()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            hold.with_user(self.manager).with_context(c2p_hold_state_recorded=True).write({"state": "approved"})
        self.assertEqual(hold.state, "requested")

    def test_withdrawing_a_hold_cancels_its_approval_request(self):
        """Otherwise an approver is left deciding something no longer asked."""
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        hold.with_user(self.agent).action_withdraw()
        self.assertEqual(hold.state, "withdrawn")
        self.assertEqual(hold.sudo().approval_request_id.request_status, "cancel")

    def test_cancelling_the_request_in_approvals_withdraws_the_hold(self):
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        hold.sudo().approval_request_id.with_user(self.agent).action_cancel()
        self.assertEqual(hold.state, "withdrawn")

    def test_a_withdrawn_hold_is_not_revived_by_reopening_its_request(self):
        """A tenant who needs time again raises a new request (OD-12)."""
        self._name(self.hold_type, self.approver)
        hold = self._hold()
        request = hold.sudo().approval_request_id
        hold.with_user(self.agent).action_withdraw()
        with self.assertRaisesRegex(UserError, "cannot change any more"):
            request.action_draft()
        self.assertEqual(hold.state, "withdrawn")
        self.assertEqual(request.request_status, "cancel")


@tagged("post_install", "-at_install")
class TestChequeUndertakingInApprovals(ApprovalBridgeCase):
    def test_nothing_is_asked_of_anybody_until_the_undertaking_is_submitted(self):
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        self.assertFalse(undertaking.approval_request_id)
        undertaking.action_submit()
        request = undertaking.sudo().approval_request_id
        self.assertEqual(request.request_status, "pending")
        self.assertEqual(request.request_owner_id, self.agent)
        self.assertEqual(request.partner_id, self.payer)

    def test_approval_in_approvals_approves_the_undertaking(self):
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        undertaking.action_submit()
        undertaking.sudo().approval_request_id.with_user(self.approver).action_approve()
        self.assertEqual(undertaking.state, "approved")
        self.assertEqual(undertaking.approved_by_id, self.approver)

    def test_an_approval_without_the_signed_undertaking_is_refused_in_approvals(self):
        """The gate is still the record's own. §4.2.3 wants the signature
        before the cheque is accepted, whoever is approving and wherever."""
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking(undertaking_signed=False)
        undertaking.action_submit()
        request = undertaking.sudo().approval_request_id
        with self.assertRaisesRegex(UserError, "signed undertaking"):
            request.with_user(self.approver).action_approve()
        self.assertEqual(undertaking.state, "submitted")

    def test_a_refusal_in_approvals_rejects_the_undertaking(self):
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        undertaking.action_submit()
        undertaking.sudo().approval_request_id.with_user(self.approver).action_refuse()
        self.assertEqual(undertaking.state, "rejected")

    def test_a_property_manager_can_no_longer_decide_an_undertaking_on_the_record(self):
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        undertaking.action_submit()
        with self.assertRaisesRegex(UserError, "decided in Approvals"):
            undertaking.with_user(self.manager).action_approve()
        self.assertEqual(undertaking.state, "submitted")

    def test_an_undertaking_withdrawn_before_a_decision_cancels_its_request(self):
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        undertaking.action_submit()
        undertaking.action_withdraw()
        self.assertEqual(undertaking.sudo().approval_request_id.request_status, "cancel")

    def test_an_approved_undertaking_can_still_be_withdrawn_and_keeps_its_approval(self):
        """Withdrawing ends the entitlement; it does not unsay the approval."""
        self._name(self.undertaking_type, self.approver)
        undertaking = self._undertaking()
        undertaking.action_submit()
        request = undertaking.sudo().approval_request_id
        request.with_user(self.approver).action_approve()
        undertaking.action_withdraw()
        self.assertEqual(undertaking.state, "withdrawn")
        self.assertEqual(request.request_status, "approved")


@tagged("post_install", "-at_install")
class TestEveryLinkedModelIsDeclaredWhole(TransactionCase):
    def test_every_linked_model_is_declared_whole(self):
        """Walks every model that carries the link, including ones not yet written.

        Each declares how its states correspond to an approval request's
        statuses, and every rule in the bridge reads that one map. The defect
        this repository keeps meeting is a map that drifts from the selection
        it describes; this is the assertion that it has not.
        """
        statuses = {key for key, _label in self.env["approval.request"]._fields["request_status"].selection}
        linked = [
            self.env[name]
            for name in self.env.registry.descendants([MIXIN], "_inherit")
            if not self.env[name]._abstract
        ]
        self.assertTrue(linked, "no model carries the link")
        for model in linked:
            with self.subTest(model=model._name):
                self.assertEqual(self.env.ref(model._c2p_approval_category)._name, "approval.category")
                self.assertEqual(model._fields[model._c2p_approval_requester].comodel_name, "res.users")
                states = {key for key, _label in model._fields["state"].selection}
                self.assertLessEqual(set(model._c2p_approval_statuses), states)
                open_states = [s for s, beside in model._c2p_approval_statuses.items() if "pending" in beside]
                self.assertTrue(open_states, "no state in which a request can be pending")
                for state, beside in model._c2p_approval_statuses.items():
                    self.assertLessEqual(set(beside), statuses, state)
                # A record can always be decided both ways. Any other status
                # it has no outcome for is one its request is refused.
                self.assertLessEqual({"approved", "refused"}, set(model._c2p_approval_outcomes))
                self.assertLessEqual(set(model._c2p_approval_outcomes), statuses)
                for state in open_states:
                    # An outcome for a status that already stands beside the
                    # state would never run: one of the two is a mistake.
                    beside = set(model._c2p_approval_statuses[state])
                    self.assertFalse(beside & set(model._c2p_approval_outcomes), state)
                for method in model._c2p_approval_outcomes.values():
                    self.assertTrue(callable(getattr(model, method, None)), method)
