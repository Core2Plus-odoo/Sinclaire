"""NS-016: each set of documents is asked for at its own stage.

Before it, the owner's documents blocked the door of the stage that collects
them, the tenant's contract and move-in documents were never asked for, and the
move-out papers were tick boxes with no upload.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from ..models.res_company import DOCUMENT_CONTROLS
from .common import building_vals
from .common import complete_tenant_file
from .common import document_clerks


@tagged("post_install", "-at_install")
class TestTenantDocumentStages(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Stage Tenant"})
        owner = cls.env["res.partner"].create({"name": "Stage Landlord"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "STG", owner_id=owner.id))
        cls.unit = cls.env["c2p.unit"].create(
            {
                "name": "101",
                "building_id": cls.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2400001",
            }
        )
        cls.unit.sudo().action_release()
        cls.manager = new_test_user(
            cls.env,
            login="stage_manager",
            groups="c2p_property_lease.group_property_manager",
            name="Stage Manager",
        )

    def _lease(self, cheque_exception=True):
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": self.unit.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 100000.0,
                "cheque_count": "4",
            }
        )
        if not cheque_exception:
            return lease
        self.env["c2p.lease.cheque.exception"].create(
            {
                "lease_id": lease.id,
                "reason": "Test fixture",
                "conditions": "Cheques to follow",
                "deadline": fields.Date.context_today(self.env.user) + timedelta(days=7),
                "responsible_user_id": self.env.uid,
            }
        ).with_user(self.manager).action_approve()
        return lease

    def test_activation_asks_for_the_application_documents(self):
        lease = self._lease()
        complete_tenant_file(lease, "tenant_contract")
        with self.assertRaisesRegex(UserError, "Passport"):
            lease.action_activate()

    def test_activation_asks_for_the_contract_documents(self):
        lease = self._lease()
        complete_tenant_file(lease, "tenant_application")
        with self.assertRaisesRegex(UserError, "Signed Tenancy Contract"):
            lease.action_activate()
        complete_tenant_file(lease, "tenant_contract")
        lease.action_activate()
        self.assertEqual(lease.state, "active")

    def test_signing_does_not_ask_for_the_contract_documents(self):
        """The signed agreement is what signing produces."""
        lease = self._lease()
        complete_tenant_file(lease, "tenant_application")
        lease.action_submit_for_approval()
        lease.action_approve()
        lease.action_send_for_signature()
        lease.action_mark_signed()
        self.assertEqual(lease.state, "signed")

    def test_keys_wait_for_the_move_in_documents(self):
        lease = self._lease()
        complete_tenant_file(lease)
        lease.action_activate()
        with self.assertRaisesRegex(UserError, "handed over"):
            lease.action_hand_over_keys()
        complete_tenant_file(lease, "tenant_move_in")
        lease.action_hand_over_keys()
        self.assertEqual(lease.keys_handed_over_on, fields.Date.context_today(lease))
        with self.assertRaises(UserError):
            lease.action_hand_over_keys()

    def test_with_the_hold_off_a_tenancy_starts_and_its_keys_go_out(self):
        """NS-021. Each step that passed says what it passed without."""
        lease = self._lease()
        self.env.company.c2p_documents_hold_steps = False
        lease.action_activate()
        self.assertEqual(lease.state, "active")
        lease.action_hand_over_keys()
        self.assertTrue(lease.keys_handed_over_on)
        note = " ".join(lease.message_ids.mapped("body"))
        self.assertIn("be made Active", note)
        self.assertIn("have its keys handed over", note)

    def test_the_document_switches_do_not_open_the_cheque_gate(self):
        """BR-075 is about cheques in hand, not papers on a checklist. A
        switch named for documents that also let a tenancy start without its
        cheques would be a second, unannounced relaxation."""
        lease = self._lease(cheque_exception=False)
        self.env.company.write(dict.fromkeys(DOCUMENT_CONTROLS, False))
        with self.assertRaisesRegex(UserError, "cheque"):
            lease.action_activate()
        # And on the transition beneath the button, which is where a status
        # bar or a script arrives (CLAUDE.md).
        with self.assertRaisesRegex(UserError, "cheque"):
            lease._set_state("active")
        self.assertNotEqual(lease.state, "active")

    def test_the_key_handover_cannot_be_written_round_the_check(self):
        lease = self._lease()
        with self.assertRaises(UserError):
            lease.write({"keys_handed_over_on": "2026-01-01"})

    def test_a_tenancy_cannot_be_created_with_its_keys_out(self):
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": self.unit.id,
                "date_start": "2028-01-01",
                "date_end": "2028-12-31",
                "annual_rent": 100000.0,
                "keys_handed_over_on": "2028-01-01",
            }
        )
        self.assertFalse(lease.keys_handed_over_on)

    def test_keys_are_not_handed_over_before_the_tenancy_is_active(self):
        lease = self._lease()
        complete_tenant_file(lease, "tenant_move_in")
        with self.assertRaises(UserError):
            lease.action_hand_over_keys()

    def test_a_renewal_keeps_the_verified_application_papers_only(self):
        lease = self._lease()
        complete_tenant_file(lease)
        lease.action_activate()
        wizard = self.env["c2p.lease.renew"].create(
            {
                "lease_id": lease.id,
                "new_rent": 105000.0,
                "date_start": "2027-01-01",
                "date_end": "2027-12-31",
            }
        )
        wizard.action_renew()
        new = self.env["c2p.lease"].search([("renewed_from_id", "=", lease.id)])
        self.assertEqual(new.state, "draft")
        missing = new._tenant_documents_short_of("tenant_application")
        self.assertFalse(missing)
        self.assertTrue(new._tenant_documents_short_of("tenant_contract"))
        collector, verifier = document_clerks(self.env)
        passport = new.document_check_ids.filtered(lambda c: c.requirement_id.code == "T_PASSPORT")
        self.assertEqual(passport.verified_by_id, verifier)
        self.assertEqual(passport.received_by_id, collector)
        self.assertTrue(passport.sudo().attachment_ids)
