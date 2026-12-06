"""BR-115: the custody trail behind `pdc_state`.

`pdc_state` says whether an instrument is in our custody. §6.2 also wants who
took it, when, and who acknowledged the handover. The properties under test:

- a crossing of the custody boundary is recorded, in either direction, and is
  recorded by `_pdc_move` rather than by any button, so no transition can
  change custody without logging it;
- a move *inside* custody is not a handover and is not logged;
- the trail is immutable apart from the acknowledgement, which is often
  signed later than the handover;
- the trail is never deleted, which is why Cancelled exists as a state;
- `custody_user_id` reports the current holder and goes empty on release.

Cheques need a bank journal with an inbound payment method, which a database
with no accounting configured does not have. Those tests skip, following the
convention in test_cheque_hold.py and test_cheque_undertaking.py.
"""

from datetime import timedelta

from odoo import fields
from odoo.addons.c2p_property_lease.models.account_payment import CUSTODY_STATES
from odoo.addons.c2p_property_lease.models.account_payment import PDC_STATES
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestChequeCustodyTrail(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Custody Tenant"})
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )

    def _cheque(self, pdc_state="expected"):
        if not self.journal:
            self.skipTest("no bank journal in this database")
        method = self.journal.inbound_payment_method_line_ids[:1]
        if not method:
            self.skipTest("bank journal has no inbound payment method")
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 30000.0,
                "date": fields.Date.context_today(self.env.user) + timedelta(days=30),
                "journal_id": self.journal.id,
                "payment_method_line_id": method.id,
                "cheque_no": "CUS-0001",
            }
        )
        # Straight to the starting state through the loader path, so a fixture
        # does not have to walk the register to examine one transition. This
        # write does not pass through _pdc_move, so it logs nothing - which is
        # what the first test relies on.
        payment.with_context(**{payment.PDC_MOVE_CONTEXT_KEY: True}).write({"pdc_state": pdc_state})
        return payment

    # ------------------------------------------------------- what is recorded
    def test_a_fixture_write_does_not_forge_a_custody_event(self):
        """Guards every count below: if the loader path logged, the numbers in
        the rest of this class would be measuring the fixture."""
        cheque = self._cheque("held")
        self.assertFalse(cheque.custody_event_ids)

    def test_receiving_a_cheque_records_who_took_it_and_when(self):
        cheque = self._cheque("expected")
        before = fields.Datetime.now()
        cheque.action_pdc_receive()
        self.assertEqual(len(cheque.custody_event_ids), 1)
        event = cheque.custody_event_ids
        self.assertEqual(event.event, "received")
        self.assertEqual(event.user_id, self.env.user)
        self.assertEqual(event.from_state, "expected")
        self.assertEqual(event.to_state, "held")
        self.assertGreaterEqual(event.occurred_on, before)

    def test_the_counterparty_is_recorded(self):
        """§6.2 wants the handover, which has two sides."""
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        self.assertEqual(cheque.custody_event_ids.counterparty_id, self.tenant)

    def test_the_holder_is_reported_on_the_cheque(self):
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        self.assertEqual(cheque.custody_user_id, self.env.user)
        self.assertTrue(cheque.custody_since)

    def test_cancelling_from_hand_releases_custody(self):
        cheque = self._cheque("held")
        cheque.action_pdc_cancel()
        self.assertEqual(len(cheque.custody_event_ids), 1)
        self.assertEqual(cheque.custody_event_ids.event, "released")
        self.assertFalse(cheque.custody_user_id)

    def test_a_move_inside_custody_is_not_a_handover(self):
        """In Hand to Deposited: the instrument never left us, it went to the
        bank on our behalf. Logging it would fill the trail with events nobody
        handed anything over for."""
        cheque = self._cheque("held")
        cheque.action_pdc_deposit()
        self.assertFalse(cheque.custody_event_ids)
        self.assertEqual(cheque.pdc_state, "deposited")

    def test_the_trail_keeps_every_crossing_in_order(self):
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        cheque.action_pdc_cancel()
        events = cheque.custody_event_ids.sorted("id")
        self.assertEqual([e.event for e in events], ["received", "released"])

    def test_both_custody_states_agree_with_the_register(self):
        """Derivation guard. `CUSTODY_STATES` decides what this trail logs, so
        a state added to PDC_STATES and left out of that tuple would silently
        stop being logged."""
        states = {key for key, _label in PDC_STATES}
        for state in CUSTODY_STATES:
            self.assertIn(state, states, f"{state} is not a cheque state")

    # ------------------------------------------------------------- immutable
    def test_the_recorded_facts_cannot_be_rewritten(self):
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        with self.assertRaises(UserError):
            cheque.custody_event_ids.write({"user_id": self.env.ref("base.user_admin").id})

    def test_the_moment_cannot_be_rewritten(self):
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        with self.assertRaises(UserError):
            cheque.custody_event_ids.write({"occurred_on": fields.Datetime.now()})

    def test_the_acknowledgement_can_be_added_afterwards(self):
        """A counterparty often signs later than the handover, so that one
        field has to stay open."""
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        cheque.custody_event_ids.write({"acknowledged": True, "acknowledgement_note": "Signed at the office."})
        self.assertTrue(cheque.custody_event_ids.acknowledged)

    def test_the_trail_is_not_deleted(self):
        """Cancelled exists so cheques are not deleted and the trail lost."""
        cheque = self._cheque("expected")
        cheque.action_pdc_receive()
        with self.assertRaises(UserError):
            cheque.custody_event_ids.unlink()
