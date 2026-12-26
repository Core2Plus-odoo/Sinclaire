"""BR-077 / BR-038: the tenant's file, on the owner's checklist model.

The client's Tenant Onboarding swimlane, stage 1: an individual gives passport,
visa and Emirates ID; a company its trade licence and its owner's passport,
visa and Emirates ID; every tenant the financials, the Tenant Information Form
and the signed quotation. The BRD's rule is that contracting is blocked while a
mandatory item is incomplete, so signing - not activation - is the gate.

The document controls themselves (copy before receipt, collector is not
verifier, waiver by Senior Management) belong to the checklist model and are
tested for owners in test_document_checklist; here they are tested once more
on a tenant's line, because a control that holds on one parent and not the
other is the gap a shared model can open.
"""

from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

INDIVIDUAL_ONLY = {"T_PASSPORT", "T_VISA", "T_EID"}
COMPANY_ONLY = {"T_TRADE_LICENCE", "T_SIGNATORY_PASSPORT", "T_SIGNATORY_VISA", "T_SIGNATORY_EID"}
EVERY_TENANT_AT_APPLICATION = {"T_FINANCIALS", "T_TIF", "T_QUOTATION"}


@tagged("post_install", "-at_install")
class TestTenantFile(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "File Landlord"})
        cls.person = cls.env["res.partner"].create({"name": "File Person"})
        # A Tax ID is what makes a contact a company from Odoo 20 on;
        # `is_company` is computed from it and can no longer be set.
        cls.firm = cls.env["res.partner"].create({"name": "File Trading LLC", "vat": "100000000000003"})
        cls.unregistered_firm = cls.env["res.partner"].create({"name": "File Small Trading LLC"})
        plan = cls.env["account.analytic.plan"].create({"name": "File Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "File Tower",
                "code": "FIL",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "File Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.agent = new_test_user(
            cls.env, login="c2p_file_agent", groups="c2p_property_lease.group_property_user", name="File Agent"
        )
        cls.admin = new_test_user(
            cls.env,
            login="c2p_file_admin",
            groups="c2p_property_lease.group_property_user,c2p_property_lease.group_property_administrator",
            name="File Admin",
        )

    def _lease(self, name, tenant):
        unit = self.env["c2p.unit"].create(
            {
                "name": name,
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2300009",
            }
        )
        unit.sudo().action_release()
        return self.env["c2p.lease"].create(
            {
                "tenant_id": tenant.id,
                "unit_id": unit.id,
                "date_start": "2027-01-01",
                "date_end": "2027-12-31",
                "annual_rent": 100000.0,
                "cheque_count": "4",
            }
        )

    def _codes(self, lease):
        return set(lease.document_check_ids.mapped("requirement_id.code"))

    def _line(self, lease, code):
        return lease.document_check_ids.filtered(lambda c: c.requirement_id.code == code)

    def _attach(self, line):
        attachment = self.env["ir.attachment"].create(
            {"name": "copy.pdf", "raw": b"%PDF-1.4 copy", "mimetype": "application/pdf"}
        )
        line.sudo().attachment_ids = [(4, attachment.id)]

    def _to_awaiting_signature(self, lease):
        lease.action_submit_for_approval()
        lease.action_approve()
        lease.action_send_for_signature()
        return lease

    # ------------------------------------------------------------ the list
    def test_an_individual_is_asked_for_passport_visa_and_emirates_id(self):
        codes = self._codes(self._lease("FIL-101", self.person))
        self.assertLessEqual(INDIVIDUAL_ONLY | EVERY_TENANT_AT_APPLICATION, codes)
        self.assertFalse(codes & COMPANY_ONLY)

    def test_a_company_is_asked_for_its_licence_and_its_owners_documents(self):
        codes = self._codes(self._lease("FIL-102", self.firm))
        self.assertLessEqual(COMPANY_ONLY | EVERY_TENANT_AT_APPLICATION, codes)
        self.assertFalse(codes & INDIVIDUAL_ONLY)

    def test_a_company_with_no_tax_number_is_still_filed_as_a_company(self):
        """Odoo 20 computes `is_company` from the Tax ID, so a company below
        the VAT threshold reads as a person and - when the file followed the
        contact - was asked for a passport instead of a trade licence. The
        tenancy says what the tenant is; the contact only proposes it."""
        self.assertFalse(self.unregistered_firm.is_company, "the fixture must be the case Odoo 20 gets wrong")
        lease = self._lease("FIL-110", self.unregistered_firm)
        self.assertEqual(lease.tenant_kind, "individual", "proposed from the contact")
        lease.tenant_kind = "company"
        codes = self._codes(lease)
        self.assertLessEqual(COMPANY_ONLY | EVERY_TENANT_AT_APPLICATION, codes)
        self.assertFalse(codes & INDIVIDUAL_ONLY)

    def test_a_tax_number_added_later_does_not_rewrite_the_tenancy(self):
        """The kind is a default taken when the tenant is chosen. If it
        followed the contact, registering an individual landlord-tenant for
        VAT would silently swap a file somebody had already corrected."""
        lease = self._lease("FIL-111", self.unregistered_firm)
        lease.tenant_kind = "company"
        self.person.vat = "100000000000011"
        other = self._lease("FIL-112", self.env["res.partner"].create({"name": "File Later"}))
        other.tenant_id.vat = "100000000000029"
        self.env.flush_all()
        self.assertEqual(other.tenant_kind, "individual")
        self.assertEqual(lease.tenant_kind, "company")

    def test_a_property_checklist_carries_no_tenant_documents(self):
        """The owner's checklist builds from every shared requirement it can
        find. Once tenant requirements existed, an acquisition would have
        been asked for a Tenant Information Form without the subject filter."""
        owner_codes = set(self.env["c2p.document.requirement"].search([("subject", "=", "owner")]).mapped("code"))
        self.assertFalse(owner_codes & (INDIVIDUAL_ONLY | COMPANY_ONLY | EVERY_TENANT_AT_APPLICATION))
        self.assertTrue(owner_codes)

    def test_correcting_the_tenant_to_a_company_swaps_the_untouched_lines(self):
        """A received passport stays: it is evidence, whatever the file needs
        now. The lines nobody acted on follow the tenant."""
        lease = self._lease("FIL-103", self.person)
        passport = self._line(lease, "T_PASSPORT")
        self._attach(passport)
        passport.with_user(self.agent).action_receive()
        lease.tenant_id = self.firm
        codes = self._codes(lease)
        self.assertIn("T_TRADE_LICENCE", codes)
        self.assertIn("T_PASSPORT", codes)
        self.assertNotIn("T_VISA", codes)

    def test_a_renewal_collects_its_own_file(self):
        """IDs and visas expire between terms, so a verified file does not
        carry over."""
        lease = self._lease("FIL-104", self.person)
        lease.document_check_ids.sudo().write({"state": "not_applicable"})
        renewal = lease.copy(
            {"name": "New", "date_start": "2028-01-01", "date_end": "2028-12-31", "renewed_from_id": lease.id}
        )
        self.assertTrue(renewal.document_check_ids)
        self.assertEqual(set(renewal.document_check_ids.mapped("state")), {"required"})

    # ------------------------------------------------------------- the gate
    def test_signing_waits_for_the_application_documents(self):
        lease = self._to_awaiting_signature(self._lease("FIL-105", self.person))
        with self.assertRaises(UserError) as caught:
            lease.action_mark_signed()
        message = str(caught.exception)
        self.assertIn("Passport", message)
        self.assertIn("Tenant Information Form", message)
        self.assertEqual(lease.state, "awaiting_signature")

    def test_the_gate_is_on_the_transition_not_the_button(self):
        """`_set_state` is what every button calls and what a script would
        call; the gate has to be in the write beneath it (CLAUDE.md)."""
        lease = self._to_awaiting_signature(self._lease("FIL-106", self.person))
        with self.assertRaises(UserError):
            lease._set_state("signed")

    def test_received_is_not_enough_to_sign(self):
        """Contracting waits for *verified*. A copy in the drawer nobody has
        checked is what the second pair of eyes is for."""
        lease = self._to_awaiting_signature(self._lease("FIL-107", self.person))
        application = lease.document_check_ids.filtered(lambda c: c.stage == "tenant_application")
        for line in application:
            self._attach(line)
        application.with_user(self.agent).action_receive()
        with self.assertRaises(UserError):
            lease.action_mark_signed()

    def test_verified_documents_let_the_contract_be_signed(self):
        lease = self._to_awaiting_signature(self._lease("FIL-108", self.person))
        application = lease.document_check_ids.filtered(lambda c: c.stage == "tenant_application")
        for line in application:
            self._attach(line)
        application.with_user(self.agent).action_receive()
        application.with_user(self.admin).action_verify()
        lease.action_mark_signed()
        self.assertEqual(lease.state, "signed")

    def test_later_stage_documents_do_not_hold_up_signing(self):
        """The Ejari certificate is issued after signing; asking for it first
        would make the contract impossible to sign."""
        lease = self._to_awaiting_signature(self._lease("FIL-109", self.person))
        lease.document_check_ids.filtered(lambda c: c.stage == "tenant_application").sudo().write(
            {"state": "not_applicable"}
        )
        lease.action_mark_signed()
        self.assertEqual(self._line(lease, "T_EJARI").state, "required")

    def test_a_loaded_tenancy_is_not_held_up(self):
        """The opening load records tenancies already signed on paper."""
        lease = self._lease("FIL-110", self.person)
        lease._activate_as_loaded()
        self.assertEqual(lease.state, "active")

    def test_with_the_hold_off_the_contract_is_signed_and_the_gap_recorded(self):
        """NS-021, on the tenant's side of the shared checklist."""
        lease = self._to_awaiting_signature(self._lease("FIL-140", self.person))
        self.env.company.c2p_documents_hold_steps = False
        lease.action_mark_signed()
        self.assertEqual(lease.state, "signed")
        note = " ".join(lease.message_ids.mapped("body"))
        self.assertIn("Tenant Information Form", note)
        self.assertIn("switched off", note)
        self.assertEqual(self._line(lease, "T_TIF").state, "required")

    # ----------------------------------------------- controls, on a tenant
    def test_with_the_second_person_rule_off_the_receiver_may_verify_a_tenant_document(self):
        lease = self._lease("FIL-141", self.person)
        self.env.company.c2p_documents_second_person = False
        line = self._line(lease, "T_EID")
        self._attach(line)
        line.with_user(self.admin).action_receive()
        line.with_user(self.admin).action_verify()
        self.assertEqual(line.state, "verified")
        self.assertEqual(line.received_by_id, line.verified_by_id)

    def test_whoever_received_a_tenant_document_cannot_verify_it(self):
        lease = self._lease("FIL-111", self.person)
        line = self._line(lease, "T_EID")
        self._attach(line)
        line.with_user(self.admin).action_receive()
        with self.assertRaises(UserError):
            line.with_user(self.admin).action_verify()

    def test_a_tenant_document_needs_its_copy_before_receipt(self):
        line = self._line(self._lease("FIL-112", self.person), "T_TIF")
        with self.assertRaises(UserError):
            line.with_user(self.agent).action_receive()

    def test_with_the_copy_switched_off_a_tenant_document_is_received_and_says_so(self):
        """NS-027, on the tenant's side of the shared checklist. Failed
        against main at ad71ec5, where the refusal had no switch."""
        line = self._line(self._lease("FIL-142", self.person), "T_TIF")
        self.env.company.c2p_documents_need_copy = False
        line.with_user(self.agent).action_receive()
        self.assertEqual(line.state, "received")
        self.assertIn("no copy attached", " ".join(line.message_ids.mapped("body")))

    def test_a_leasing_agent_cannot_verify(self):
        line = self._line(self._lease("FIL-113", self.person), "T_QUOTATION")
        self._attach(line)
        line.with_user(self.admin).action_receive()
        with self.assertRaises(UserError):
            line.with_user(self.agent).action_verify()

    # -------------------------------------------------------- shape rules
    def test_an_owners_document_cannot_go_on_a_tenancy(self):
        lease = self._lease("FIL-114", self.person)
        owner_requirement = self.env["c2p.document.requirement"].search([("subject", "=", "owner")], limit=1)
        with self.assertRaises(ValidationError):
            self.env["c2p.document.check"].sudo().create({"requirement_id": owner_requirement.id, "lease_id": lease.id})

    def test_a_line_belongs_to_exactly_one_record(self):
        requirement = self.env["c2p.document.requirement"].search([("subject", "=", "tenant")], limit=1)
        with self.assertRaises(ValidationError):
            self.env["c2p.document.check"].sudo().create({"requirement_id": requirement.id})

    def test_every_stage_belongs_to_a_known_subject(self):
        """Whose document it is comes from the stage table. A stage added
        without a subject would build onto neither checklist."""
        from odoo.addons.c2p_property_lease.models.document_requirement import STAGE_TABLE
        from odoo.addons.c2p_property_lease.models.document_requirement import SUBJECTS

        known = {key for key, _label in SUBJECTS}
        for stage, _label, subject in STAGE_TABLE:
            self.assertIn(subject, known, stage)
