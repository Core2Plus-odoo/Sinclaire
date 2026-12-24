"""BR-187: a tenant's request to present a cheque later.

The client's accounts workflow §7.7 asks for cheque-hold requests "including
applicable penalties, where approved". The properties under test are the ones
that make it a control rather than a note:

- the cheque keeps its status and its original due date is still readable;
- only an instrument still in our hands can be postponed;
- the decision is a privileged act, refused on the write and not only in the
  action, and refused to the person who asked for it.

Cheques need a bank journal with an inbound payment method, which a database
with no accounting configured does not have. Those tests skip, following the
convention already set in test_lease.py and test_cheque_exception.py.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestChequeHold(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Hold Tenant"})
        cls.manager = new_test_user(
            cls.env,
            login="c2p_hold_manager",
            groups="c2p_property_lease.group_property_manager",
            name="Hold Manager",
        )
        cls.other_manager = new_test_user(
            cls.env,
            login="c2p_hold_manager_2",
            groups="c2p_property_lease.group_property_manager",
            name="Second Hold Manager",
        )
        cls.agent = new_test_user(
            cls.env,
            login="c2p_hold_agent",
            groups="c2p_property_lease.group_property_user",
            name="Hold Agent",
        )
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )

    def _cheque(self, pdc_state="held", date=None):
        if not self.journal:
            self.skipTest("no bank journal in this database")
        method = self.journal.inbound_payment_method_line_ids[:1]
        if not method:
            self.skipTest("bank journal has no inbound payment method")
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 30000.0,
                "date": date or fields.Date.context_today(self.env.user) + timedelta(days=30),
                "journal_id": self.journal.id,
                "payment_method_line_id": method.id,
                "cheque_no": "HOLD-0001",
            }
        )
        # Set the starting status through the loader path rather than a button,
        # so a test fixture does not have to walk the whole register to get a
        # cheque into the state it wants to examine.
        payment.with_context(**{payment.PDC_MOVE_CONTEXT_KEY: True}).write({"pdc_state": pdc_state})
        return payment

    def _request(self, payment, user=None, **kw):
        values = {
            "payment_id": payment.id,
            "new_date": payment.date + timedelta(days=30),
            "reason": "Tenant's salary is paid late this month.",
        }
        values.update(kw)
        model = self.env["c2p.cheque.hold.request"]
        if user:
            model = model.with_user(user)
        return model.create(values)

    # ------------------------------------------------------------- the record
    def test_the_request_captures_the_date_the_cheque_was_due(self):
        """The whole reason a hold is a record and not a status move."""
        cheque = self._cheque()
        due = cheque.date
        hold = self._request(cheque)
        self.assertEqual(hold.original_date, due)
        self.assertEqual(hold.days_postponed, 30)

    def test_the_original_date_is_taken_from_the_cheque_not_the_form(self):
        """It is evidence, so a request cannot overstate how long it has run."""
        cheque = self._cheque()
        hold = self._request(cheque, original_date=fields.Date.context_today(self.env.user))
        self.assertEqual(hold.original_date, cheque.date)

    def test_approval_moves_the_presentation_date_and_keeps_the_original(self):
        cheque = self._cheque()
        original = cheque.date
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).action_approve()
        self.assertEqual(cheque.date, hold.new_date)
        self.assertTrue(cheque.is_on_hold)
        self.assertEqual(
            cheque.original_due_date,
            original,
            "the date the cheque was first due is no longer readable",
        )

    def test_the_cheque_keeps_its_status_through_a_hold(self):
        """A hold is not a state move: the register must still show In Hand."""
        cheque = self._cheque(pdc_state="held")
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).action_approve()
        self.assertEqual(cheque.pdc_state, "held")

    def test_a_second_hold_still_reports_the_first_due_date(self):
        """Postponed twice, the cheque reports when it was ORIGINALLY due."""
        cheque = self._cheque()
        first_due = cheque.date
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).action_approve()
        again = self._request(cheque, user=self.agent)
        again.with_user(self.manager).action_approve()
        self.assertEqual(cheque.original_due_date, first_due)

    # ----------------------------------------------------------- the refusals
    def test_a_deposited_cheque_cannot_be_held(self):
        cheque = self._cheque(pdc_state="deposited")
        with self.assertRaises(ValidationError):
            self._request(cheque)

    def test_a_cleared_cheque_cannot_be_held(self):
        cheque = self._cheque(pdc_state="cleared")
        with self.assertRaises(ValidationError):
            self._request(cheque)

    def test_a_hold_must_move_the_cheque_later(self):
        cheque = self._cheque()
        with self.assertRaises(ValidationError):
            self._request(cheque, new_date=cheque.date - timedelta(days=1))

    def test_one_open_request_at_a_time(self):
        cheque = self._cheque()
        self._request(cheque)
        with self.assertRaises(ValidationError):
            self._request(cheque)

    def test_a_request_cannot_be_created_already_approved(self):
        """Regression guard, from the same fault found in cheque exceptions:
        create() once walked round the decision that write() guarded."""
        cheque = self._cheque()
        with self.assertRaises(UserError):
            self._request(cheque, state="approved")

    def test_the_status_cannot_be_written_directly(self):
        """The rule is on the transition. A status-bar widget writes the field."""
        cheque = self._cheque()
        hold = self._request(cheque)
        with self.assertRaises(UserError):
            hold.with_user(self.manager).write({"state": "approved"})

    def test_the_evidence_cannot_be_rewritten_afterwards(self):
        cheque = self._cheque()
        hold = self._request(cheque, user=self.agent)
        with self.assertRaises(UserError):
            hold.with_user(self.manager).write({"requested_by_id": self.manager.id})

    def test_a_user_who_is_not_a_manager_cannot_decide(self):
        cheque = self._cheque()
        hold = self._request(cheque)
        with self.assertRaises(UserError):
            hold.with_user(self.agent).action_approve()

    def test_a_manager_cannot_approve_their_own_request(self):
        """§8.4's principle, applied to a credit decision."""
        cheque = self._cheque()
        hold = self._request(cheque, user=self.manager)
        with self.assertRaises(UserError):
            hold.with_user(self.manager).action_approve()

    def test_another_manager_can(self):
        cheque = self._cheque()
        hold = self._request(cheque, user=self.manager)
        hold.with_user(self.other_manager).action_approve()
        self.assertEqual(hold.state, "approved")
        self.assertEqual(hold.decided_by_id, self.other_manager)

    def test_the_context_key_does_not_carry_a_manager_past_their_own_request(self):
        """Catches a past defect, closed in NS-025. The approver check ran only
        in the two actions, so the key their own write sets was the whole of
        the control: written with it, `state` moved for anybody holding write
        access. A manager is the subject because the role does hold that
        access - an agent refused here could have been refused by the access
        rows instead, and the test would have passed against the fault."""
        cheque = self._cheque()
        hold = self._request(cheque, user=self.manager)
        with self.assertRaises(UserError):
            hold.with_user(self.manager).with_context(c2p_hold_state_recorded=True).write({"state": "approved"})
        self.assertEqual(hold.state, "requested")

    def test_the_context_key_does_not_let_a_user_who_is_not_a_manager_decide(self):
        """The same defect from the other side: the role, not the requester."""
        cheque = self._cheque()
        hold = self._request(cheque, user=self.manager)
        with self.assertRaisesRegex(UserError, "Only a property manager"):
            hold.with_user(self.agent).with_context(c2p_hold_state_recorded=True).write({"state": "rejected"})
        self.assertEqual(hold.state, "requested")

    def test_a_decision_records_who_made_it_whatever_the_write_named(self):
        """With the key, the write could also name a colleague as the decider."""
        cheque = self._cheque()
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).with_context(c2p_hold_state_recorded=True).write(
            {"state": "approved", "decided_by_id": self.other_manager.id}
        )
        self.assertEqual(hold.decided_by_id, self.manager)

    def test_deciding_one_hold_does_not_re_sign_another(self):
        """A write across several holds stamps only the ones it decides."""
        first = self._request(self._cheque(), user=self.agent)
        first.with_user(self.other_manager).action_approve()
        second = self._request(self._cheque(), user=self.agent)
        (first | second).with_user(self.manager).with_context(c2p_hold_state_recorded=True).write({"state": "approved"})
        self.assertEqual(first.decided_by_id, self.other_manager)
        self.assertEqual(second.decided_by_id, self.manager)

    def test_a_rejected_hold_leaves_the_cheque_alone(self):
        cheque = self._cheque()
        original = cheque.date
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).action_reject()
        self.assertEqual(cheque.date, original)
        self.assertFalse(cheque.is_on_hold)

    def test_only_a_requested_hold_can_be_decided(self):
        cheque = self._cheque()
        hold = self._request(cheque, user=self.agent)
        hold.with_user(self.manager).action_reject()
        with self.assertRaises(UserError):
            hold.with_user(self.manager).action_approve()

    def test_a_penalty_is_recorded_where_one_was_agreed(self):
        cheque = self._cheque()
        hold = self._request(cheque, user=self.agent, penalty_amount=500.0)
        hold.with_user(self.manager).action_approve()
        self.assertEqual(hold.penalty_amount, 500.0)
