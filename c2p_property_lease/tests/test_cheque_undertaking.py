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
from odoo.tools.binary import BinaryBytes

from .common import complete_tenant_file

PAYER_IDS = {
    name: BinaryBytes(b"%PDF-1.4 test copy", filename="id.pdf")
    for name in ("payer_passport", "payer_visa", "payer_emirates_id")
}


@tagged("post_install", "-at_install")
class TestChequeUndertaking(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Undertaking Tenant"})
        cls.landlord = cls.env["res.partner"].create({"name": "Undertaking Landlord"})
        cls.payer = cls.env["res.partner"].create({"name": "Undertaking Employer"})
        cls.other_payer = cls.env["res.partner"].create({"name": "Undertaking Uncle"})
        plan = cls.env["account.analytic.plan"].create({"name": "Undertaking Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Undertaking Tower",
                "code": "UND",
                "owner_id": cls.landlord.id,
                # BR-018 refuses release without an analytic account.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Undertaking Tower", "plan_id": plan.id})
                .id,
            }
        )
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

    _unit_seq = 0

    def _unit(self):
        """A released, lettable unit. `unit_id` is NOT NULL on c2p.lease, and
        the first version of this fixture left it out - 23 errors, every one
        of them a NotNullViolation, and none of them about the feature."""
        type(self)._unit_seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"UND-{self._unit_seq:03d}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2200001",
            }
        )
        unit.sudo().action_release()
        return unit

    def _lease(self):
        """A tenancy to hang an undertaking on."""
        today = fields.Date.context_today(self.env.user)
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": self._unit().id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_rent": 120000.0,
                "cheque_count": "4",
            }
        )
        complete_tenant_file(lease)
        return lease

    def _undertaking(self, lease, user=None, payer=None, **kw):
        values = {
            "lease_id": lease.id,
            "drawer_partner_id": (payer or self.payer).id,
            "relationship": "employer",
            "undertaking_signed": True,
            "responsibility_accepted": True,
            **PAYER_IDS,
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

    def test_approval_waits_for_the_payers_identity_documents(self):
        und = self._undertaking(self._lease(), payer_emirates_id=False)
        und.action_submit()
        with self.assertRaisesRegex(UserError, "Emirates ID"):
            und.with_user(self.manager).action_approve()

    def test_the_payers_documents_cannot_be_removed_after_approval(self):
        und = self._undertaking(self._lease())
        und.action_submit()
        und.with_user(self.manager).action_approve()
        with self.assertRaises(UserError):
            und.with_user(self.manager).write({"payer_passport": False})

    def test_a_company_payer_has_no_personal_identity_documents(self):
        company = self.env["res.partner"].create({"name": "Paying Employer LLC", "vat": "100000000000003"})
        und = self._undertaking(
            self._lease(), payer=company, payer_passport=False, payer_visa=False, payer_emirates_id=False
        )
        und.action_submit()
        und.with_user(self.manager).action_approve()
        self.assertEqual(und.state, "approved")

    def test_another_manager_can(self):
        lease = self._lease()
        und = self._undertaking(lease, user=self.manager)
        und.action_submit()
        und.with_user(self.other_manager).action_approve()
        self.assertEqual(und.state, "approved")
        self.assertEqual(und.approved_by_id, self.other_manager)

    def test_the_context_key_does_not_carry_a_manager_past_their_own_undertaking(self):
        """Catches a past defect, closed in NS-025. `_check_approver` ran only
        in Approve and Reject, so the key those actions set was the whole of
        the control: written with it, `state` moved for anybody holding write
        access, the person who raised the undertaking included."""
        und = self._undertaking(self._lease(), user=self.manager)
        und.action_submit()
        with self.assertRaises(UserError):
            und.with_user(self.manager).with_context(c2p_undertaking_state_recorded=True).write({"state": "approved"})
        self.assertEqual(und.state, "submitted")

    def test_the_context_key_does_not_let_a_user_who_is_not_a_manager_decide(self):
        """The same defect from the other side: the role, not the requester."""
        und = self._undertaking(self._lease(), user=self.manager)
        und.action_submit()
        with self.assertRaisesRegex(UserError, "Only a property manager"):
            und.with_user(self.agent).with_context(c2p_undertaking_state_recorded=True).write({"state": "rejected"})
        self.assertEqual(und.state, "submitted")

    def test_a_decision_records_who_made_it_whatever_the_write_named(self):
        """With the key, the write could also name a colleague as the decider."""
        und = self._undertaking(self._lease(), user=self.agent)
        und.action_submit()
        und.with_user(self.manager).with_context(c2p_undertaking_state_recorded=True).write(
            {"state": "rejected", "approved_by_id": self.other_manager.id}
        )
        self.assertEqual(und.approved_by_id, self.manager)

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
        cls.landlord = cls.env["res.partner"].create({"name": "Activation Landlord"})
        cls.payer = cls.env["res.partner"].create({"name": "Activation Payer"})
        plan = cls.env["account.analytic.plan"].create({"name": "Activation Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Activation Tower",
                "code": "ACT",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Activation Tower", "plan_id": plan.id})
                .id,
            }
        )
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
        today = fields.Date.context_today(self.env.user)
        unit = self.env["c2p.unit"].create(
            {
                "name": "ACT-001",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2200002",
            }
        )
        unit.sudo().action_release()
        # One cheque for the whole year, and it is present. BR-075's shortfall
        # refusal would otherwise fire first and every assertion below would
        # pass for the wrong reason - a test green against the behaviour it was
        # not written for, which CLAUDE.md names as how a bug becomes
        # permanent here.
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_rent": 120000.0,
                "cheque_count": "1",
            }
        )
        complete_tenant_file(lease)
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 120000.0,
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

    def test_the_cheques_are_complete_so_br_075_is_not_what_refuses(self):
        """Guards every assertion below: if the schedule were short, BR-075
        would refuse first and the BR-046 tests would pass without BR-046
        existing at all."""
        lease, _payment = self._lease_with_third_party_cheque()
        self.assertTrue(lease.cheques_complete)

    def test_activation_refuses_while_the_cheque_is_uncovered(self):
        lease, _payment = self._lease_with_third_party_cheque()
        self.assertTrue(lease._uncovered_third_party_cheques())
        with self.assertRaises(UserError) as caught:
            lease.with_user(self.manager).action_activate()
        message = str(caught.exception)
        self.assertIn("undertaking", message)
        self.assertIn(self.payer.name, message)

    def test_the_check_does_not_depend_on_who_is_asking(self):
        """Written against the Odoo 20 port, 2026-12-20.

        From 20 a relation into a model the user has no permission on reads as
        empty. A leasing user has no accounting group - on purpose - so read
        as them `lease.payment_ids` is nothing, the uncovered cheque was not
        found, and the gate had no objection. On 19 the same read returned the
        record. The control has to see what exists, not what the caller may
        open; this fails if the `sudo()` in the helper is taken out.
        """
        lease, payment = self._lease_with_third_party_cheque()
        clerk = new_test_user(
            self.env,
            login="c2p_und_act_clerk",
            groups="c2p_property_lease.group_property_user",
            name="Activation Clerk",
        )
        self.assertFalse(
            lease.with_user(clerk).payment_ids,
            "the fixture must be a user who cannot read the cheque, or this proves nothing",
        )
        self.assertEqual(lease.with_user(clerk)._uncovered_third_party_cheques().ids, payment.ids)
        self.assertEqual(lease.with_user(clerk).pdc_count, 1, "and the form must not tell them there are no cheques")

    def test_a_schedule_is_not_generated_twice_by_someone_who_cannot_see_the_first(self):
        """The same fault on a different guard: `action_generate_expected_cheques`
        refuses when instruments exist, and read as a user without accounting
        rights there were never any."""
        lease, _payment = self._lease_with_third_party_cheque()
        clerk = new_test_user(
            self.env,
            login="c2p_und_act_clerk_2",
            groups="c2p_property_lease.group_property_user",
            name="Second Activation Clerk",
        )
        with self.assertRaises(UserError) as caught:
            lease.with_user(clerk).action_generate_expected_cheques()
        self.assertIn("already has instruments", str(caught.exception))

    def test_a_direct_state_write_is_refused_before_br_046_is_reached(self):
        """Not BR-046's doing, and worth pinning so the next reader knows.

        `c2p.lease` refuses *any* direct write to `state` outside its own
        transitions, so a status-bar widget cannot reach the activation checks
        at all. The first version of this test asserted BR-046's message here
        and failed against that older, broader guard - the message it got back
        was "cannot be set directly".
        """
        lease, _payment = self._lease_with_third_party_cheque()
        with self.assertRaises(UserError) as caught:
            lease.write({"state": "active"})
        self.assertIn("cannot be set directly", str(caught.exception))

    def test_the_refusal_is_on_the_transition_not_only_in_the_button(self):
        """`_set_state` is the one door every transition uses, and it is not
        `action_activate`. A guard that sat only in the action would let any
        other path - a future button, a renewal, a loader that forgot its
        context key - put a tenant in a unit on an uncovered cheque.
        """
        lease, _payment = self._lease_with_third_party_cheque()
        with self.assertRaises(UserError) as caught:
            lease._set_state("active")
        self.assertIn("undertaking", str(caught.exception))

    def test_an_approved_undertaking_clears_it(self):
        lease, _payment = self._lease_with_third_party_cheque()
        und = self.env["c2p.cheque.undertaking"].create(
            {
                "lease_id": lease.id,
                "drawer_partner_id": self.payer.id,
                "relationship": "employer",
                "undertaking_signed": True,
                "responsibility_accepted": True,
                **PAYER_IDS,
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
                **PAYER_IDS,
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
