"""BR-045, BR-046: accepting somebody else's cheque for the tenant's rent.

BR-047 already recorded *that* a cheque was signed by a third party. These two
supply the entitlement to hold it: §4.2.3 wants a signed undertaking and
management approval **before** the cheque is accepted, and activation blocked
where either is missing.

The properties under test are the ones that make it a control rather than a
form:

- the approval is refused on the write, not only in the action, because a
  status-bar widget writes `state` directly;
- it is refused to the person who raised it;
- it is refused while the signature or the acceptance of responsibility is
  missing, which is the whole of what §4.2.3 asks for;
- activation refuses while any third-party cheque is uncovered, and the
  refusal is on the transition, so writing `state` directly hits it too;
- the data-load path is not subject to it, because a migrated tenancy is
  already running.

Cheques need a bank journal with an inbound payment method, which a database
with no accounting configured does not have. Those tests skip, following the
convention in test_lease.py, test_cheque_exception.py and test_cheque_hold.py.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestChequeUndertaking(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Undertaking Tenant"})
        cls.payer = cls.env["res.partner"].create({"name": "Undertaking Employer"})
        cls.other_payer = cls.env["res.partner"].create({"name": "Undertaking Uncle"})
        cls.manager = new_test_user(
            cls.env,
            login="c2p_und_manager",
            groups="c2p_property_lease.group_property_manager",
            name="Undertaking Manager",
        )
        cls.other_manager = new_test_user(
            cls.env,
            login="c2p_und_manager_2",
            groups="c2p_property_lease.group_property_manager",
            name="Second Undertaking Manager",
        )
        cls.agent = new_test_user(
            cls.env,
            login="c2p_und_agent",
            groups="c2p_property_lease.group_property_user",
            name="Undertaking Agent",
        )

    def _lease(self):
        """A tenancy with a tenant, enough to hang an undertaking on."""
        Lease = self.env["c2p.lease"]
        if "tenant_id" not in Lease._fields:
            self.skipTest("c2p.lease has no tenant_id in this build")
        today = fields.Date.context_today(self.env.user)
        return Lease.create(
            {
                "tenant_id": self.tenant.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
            }
        )

    def _undertaking(self, lease, user=None, payer=None, **kw):
        values = {
            "lease_id": lease.id,
            "drawer_partner_id": (payer or self.payer).id,
            "relationship": "employer",
            "undertaking_signed": True,
            "responsibility_accepted": True,
        }
        values.update(kw)
        model = self.env["c2p.cheque.undertaking"]
        if user:
            model = model.with_user(user)
        return model.create(values)

    # ------------------------------------------------------------ the record
    def test_an_undertaking_starts_in_draft_whatever_was_asked_for(self):
        """create() once walked round the decision that write() guarded, in
        the cheque-exception model and again in the hold-request model."""
        lease = self._lease()
        und = self._undertaking(lease, state="approved")
        self.assertEqual(und.state, "draft")
        self.assertFalse(und.approved_by_id)

    def test_it_records_who_raised_it(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.agent)
        self.assertEqual(und.submitted_by_id, self.agent)

    def test_the_tenant_cannot_undertake_for_themselves(self):
        """Otherwise the activation gate passes on an instrument it was never
        meant to cover."""
        lease = self._lease()
        with self.assertRaises(ValidationError):
            self._undertaking(lease, payer=self.tenant)

    def test_other_requires_an_explanation(self):
        lease = self._lease()
        with self.assertRaises(ValidationError):
            self._undertaking(lease, relationship="other", relationship_note="")

    def test_one_live_undertaking_per_payer(self):
        lease = self._lease()
        first = self._undertaking(lease)
        first.action_submit()
        with self.assertRaises(ValidationError):
            second = self._undertaking(lease)
            second.action_submit()

    def test_a_withdrawn_one_makes_room_for_another(self):
        lease = self._lease()
        first = self._undertaking(lease)
        first.action_submit()
        first.action_withdraw()
        self._undertaking(lease).action_submit()

    # ---------------------------------------------------------- the decision
    def test_the_status_cannot_be_written_directly(self):
        """The rule is on the transition. A status-bar widget writes state."""
        lease = self._lease()
        und = self._undertaking(lease)
        with self.assertRaises(UserError):
            und.with_user(self.manager).write({"state": "approved"})

    def test_a_user_who_is_not_a_manager_cannot_approve(self):
        lease = self._lease()
        und = self._undertaking(lease)
        und.action_submit()
        with self.assertRaises(UserError):
            und.with_user(self.agent).action_approve()

    def test_a_manager_cannot_approve_their_own(self):
        """§8.4's principle: accepting a third party's cheque is a credit
        decision, and the person who asked for it is not the person who grants
        it."""
        lease = self._lease()
        und = self._undertaking(lease, user=self.manager)
        und.action_submit()
        with self.assertRaises(UserError):
            und.with_user(self.manager).action_approve()

    def test_another_manager_can(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.manager)
        und.action_submit()
        und.with_user(self.other_manager).action_approve()
        self.assertEqual(und.state, "approved")
        self.assertEqual(und.approved_by_id, self.other_manager)

    def test_approval_refused_without_the_signed_undertaking(self):
        """§4.2.3 wants the signature before acceptance, not afterwards."""
        lease = self._lease()
        und = self._undertaking(lease, user=self.agent, undertaking_signed=False)
        und.action_submit()
        with self.assertRaises(UserError):
            und.with_user(self.manager).action_approve()

    def test_approval_refused_without_acceptance_of_responsibility(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.agent, responsibility_accepted=False)
        und.action_submit()
        with self.assertRaises(UserError):
            und.with_user(self.manager).action_approve()

    def test_only_a_submitted_undertaking_can_be_approved(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.agent)
        with self.assertRaises(UserError):
            und.with_user(self.manager).action_approve()

    def test_the_evidence_cannot_be_rewritten_after_approval(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.agent)
        und.action_submit()
        und.with_user(self.manager).action_approve()
        with self.assertRaises(UserError):
            und.write({"drawer_partner_id": self.other_payer.id})

    def test_the_decision_fields_are_not_writable_by_hand(self):
        lease = self._lease()
        und = self._undertaking(lease)
        with self.assertRaises(UserError):
            und.with_user(self.manager).write({"approved_by_id": self.manager.id})


@tagged("post_install", "-at_install")
class TestActivationNeedsAnUndertaking(TransactionCase):
    """BR-046, the half that costs something: a tenancy cannot start while a
    third-party cheque is uncovered."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Activation Tenant"})
        cls.payer = cls.env["res.partner"].create({"name": "Activation Payer"})
        cls.manager = new_test_user(
            cls.env,
            login="c2p_und_act_manager",
            groups="c2p_property_lease.group_property_manager",
            name="Activation Manager",
        )
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )

    def _lease_with_third_party_cheque(self):
        if not self.journal:
            self.skipTest("no bank journal in this database")
        method = self.journal.inbound_payment_method_line_ids[:1]
        if not method:
            self.skipTest("bank journal has no inbound payment method")
        Lease = self.env["c2p.lease"]
        if "tenant_id" not in Lease._fields:
            self.skipTest("c2p.lease has no tenant_id in this build")
        today = fields.Date.context_today(self.env.user)
        lease = Lease.create(
            {
                "tenant_id": self.tenant.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
            }
        )
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 25000.0,
                "date": today + timedelta(days=30),
                "journal_id": self.journal.id,
                "payment_method_line_id": method.id,
                "cheque_no": "UND-0001",
                "lease_id": lease.id,
                "drawer_partner_id": self.payer.id,
            }
        )
        return lease, payment

    def test_the_cheque_is_recognised_as_third_party(self):
        """Guards the fixture: if is_third_party were False the rest of this
        class would pass without exercising anything (BR-047)."""
        _lease, payment = self._lease_with_third_party_cheque()
        self.assertTrue(payment.is_third_party)

    def test_activation_refuses_while_the_cheque_is_uncovered(self):
        lease, _payment = self._lease_with_third_party_cheque()
        self.assertTrue(lease._uncovered_third_party_cheques())
        with self.assertRaises(UserError):
            lease.with_user(self.manager).action_activate()

    def test_writing_the_state_directly_hits_the_same_refusal(self):
        """The rule is on the transition, not the button. Without this the
        guard is decorative."""
        lease, _payment = self._lease_with_third_party_cheque()
        with self.assertRaises(UserError):
            lease.write({"state": "active"})

    def test_an_approved_undertaking_clears_it(self):
        lease, _payment = self._lease_with_third_party_cheque()
        und = self.env["c2p.cheque.undertaking"].create(
            {
                "lease_id": lease.id,
                "drawer_partner_id": self.payer.id,
                "relationship": "employer",
                "undertaking_signed": True,
                "responsibility_accepted": True,
            }
        )
        und.action_submit()
        und.with_user(self.manager).action_approve()
        self.assertFalse(lease._uncovered_third_party_cheques())

    def test_a_submitted_undertaking_does_not_clear_it(self):
        """Approval is the control. Raising the paperwork is not."""
        lease, _payment = self._lease_with_third_party_cheque()
        self.env["c2p.cheque.undertaking"].create(
            {
                "lease_id": lease.id,
                "drawer_partner_id": self.payer.id,
                "relationship": "employer",
                "undertaking_signed": True,
                "responsibility_accepted": True,
            }
        ).action_submit()
        self.assertTrue(lease._uncovered_third_party_cheques())

    def test_an_undertaking_for_a_different_payer_does_not_clear_it(self):
        lease, _payment = self._lease_with_third_party_cheque()
        someone_else = self.env["res.partner"].create({"name": "Not The Payer"})
        und = self.env["c2p.cheque.undertaking"].create(
            {
                "lease_id": lease.id,
                "drawer_partner_id": someone_else.id,
                "relationship": "family",
                "undertaking_signed": True,
                "responsibility_accepted": True,
            }
        )
        und.action_submit()
        und.with_user(self.manager).action_approve()
        self.assertTrue(lease._uncovered_third_party_cheques())

    def test_a_cancelled_cheque_is_not_the_gate_s_business(self):
        """Refusing on an instrument we gave back would make a tenancy
        impossible to activate for an arrangement that ended."""
        lease, payment = self._lease_with_third_party_cheque()
        payment.with_context(**{payment.PDC_MOVE_CONTEXT_KEY: True}).write({"pdc_state": "cancelled"})
        self.assertFalse(lease._uncovered_third_party_cheques())

    def test_the_data_load_path_is_not_subject_to_it(self):
        """A migrated tenancy is already running; the undertaking, if there
        ever was one, is on paper in a filing cabinet."""
        lease, _payment = self._lease_with_third_party_cheque()
        lease._activate_as_loaded()
        self.assertEqual(lease.state, "active")
