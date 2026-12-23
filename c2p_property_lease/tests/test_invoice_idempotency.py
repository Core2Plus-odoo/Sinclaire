"""BR-112: one instalment, one live invoice, and the link back to the schedule.

BRD §6.1 asks for two things and they are easy to confuse. The second —
*schedule line linked to invoice and payment* — is a field. The first —
*duplicate invoice generation prevented* — is a refusal, and this module has
learned twice that a refusal written into a generation action is not a refusal
at all: the subscription path, a manual entry and the data loader all create
invoices, and only one of them goes through an action of ours.

So the control is a constraint on `account.move` and these tests go at it from
the directions that bypass any action: a second `create()`, and a `write()`
that re-stamps an existing invoice onto an instalment already billed.

`test_a_second_live_invoice_for_one_instalment_is_refused` is the regression.
It fails against the old behaviour, where the stamp fields did not exist and
nothing connected two invoices for the same instalment.

The cancelled case is tested as carefully as the duplicate one. Cancelling and
re-issuing is how a wrong instalment invoice gets fixed, so a rule that counted
cancelled invoices would make the correct repair the one thing refused — and it
would pass a test that only checked duplicates were blocked.

Runs in CI only.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestInstalmentInvoiceIdempotency(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Idempotency Tenant"})
        cls.landlord = cls.env["res.partner"].create({"name": "Idempotency Landlord"})
        plan = cls.env["account.analytic.plan"].create({"name": "Idempotency Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Idempotency Tower",
                "code": "IDM",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Idempotency Tower", "plan_id": plan.id})
                .id,
            }
        )

    _seq = 0

    def _lease(self):
        type(self)._seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"IDM-{self._seq:03d}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2200004",
            }
        )
        unit.sudo().action_release()
        today = fields.Date.context_today(self.env.user)
        return self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_rent": 120000.0,
                "cheque_count": "4",
            }
        )

    def _instrument(self, lease, maturity=None, amount=30000.0):
        """One schedule line, as action_generate_expected_cheques would make it."""
        journal = lease._cheque_journal()
        method_line = journal.inbound_payment_method_line_ids[:1]
        self.assertTrue(method_line, "the test database has no inbound payment method to register against")
        maturity = maturity or lease.date_start
        return self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": lease.tenant_id.id,
                "amount": amount,
                "date": maturity,
                "journal_id": journal.id,
                "payment_method_line_id": method_line.id,
                "company_id": lease.company_id.id,
                "lease_id": lease.id,
                "maturity_date": maturity,
                "pdc_state": "expected",
            }
        )

    def _stamped_invoice(self, lease, maturity, instrument=None):
        """A bare instalment invoice, created the way another path would."""
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": lease.tenant_id.id,
                "invoice_date": maturity,
                "c2p_lease_id": lease.id,
                "c2p_instalment_date": maturity,
                "c2p_instrument_id": instrument.id if instrument else False,
            }
        )

    # ------------------------------------------------------- the refusal itself
    def test_a_second_live_invoice_for_one_instalment_is_refused(self):
        """The regression. Before BR-112 nothing related two invoices for the
        same instalment, so the subscription running twice billed twice."""
        lease = self._lease()
        self._stamped_invoice(lease, lease.date_start)
        with self.assertRaises(ValidationError):
            self._stamped_invoice(lease, lease.date_start)

    def test_the_refusal_holds_on_a_write_as_well_as_a_create(self):
        """`state` fields and stamps are writable, so a rule that only fired on
        create would be walked round by re-stamping a later invoice. CLAUDE.md:
        put the rule on the transition, not the button."""
        lease = self._lease()
        first = lease.date_start
        second = first + timedelta(days=90)
        self._stamped_invoice(lease, first)
        later = self._stamped_invoice(lease, second)
        with self.assertRaises(ValidationError):
            later.c2p_instalment_date = first

    def test_two_instalments_of_the_same_lease_are_fine(self):
        """Guards against a rule that keyed on the lease alone, which would
        pass the duplicate test and refuse the second month's rent."""
        lease = self._lease()
        self._stamped_invoice(lease, lease.date_start)
        self._stamped_invoice(lease, lease.date_start + timedelta(days=90))
        self.assertEqual(
            self.env["account.move"].search_count([("c2p_lease_id", "=", lease.id)]),
            2,
        )

    def test_the_same_instalment_date_on_two_leases_is_fine(self):
        """Every tenancy in the building bills on the same dates."""
        one, two = self._lease(), self._lease()
        self._stamped_invoice(one, one.date_start)
        self._stamped_invoice(two, two.date_start)

    def test_an_invoice_with_no_instalment_stamp_is_not_subject_to_the_rule(self):
        """A deposit invoice, a maintenance recharge and a commission invoice
        all belong to the lease without billing an instalment of it."""
        lease = self._lease()
        self._stamped_invoice(lease, lease.date_start)
        for _ in range(2):
            self.env["account.move"].create(
                {
                    "move_type": "out_invoice",
                    "partner_id": lease.tenant_id.id,
                    "c2p_lease_id": lease.id,
                }
            )

    # ------------------------------------------------- the repair must still work
    def test_a_cancelled_invoice_frees_the_instalment(self):
        """Cancel and re-issue is the correct fix for a wrong instalment
        invoice. A rule that counted cancelled invoices would refuse the one
        repair the requirement exists to protect."""
        lease = self._lease()
        wrong = self._stamped_invoice(lease, lease.date_start)
        wrong.button_cancel()
        self.assertEqual(wrong.state, "cancel")
        right = self._stamped_invoice(lease, lease.date_start)
        self.assertNotEqual(right, wrong)

    def test_a_cancelled_invoice_cannot_be_reopened_onto_a_billed_instalment(self):
        """The other side of the same door: if cancelling frees the slot, then
        un-cancelling has to find it taken."""
        lease = self._lease()
        wrong = self._stamped_invoice(lease, lease.date_start)
        wrong.button_cancel()
        self._stamped_invoice(lease, lease.date_start)
        with self.assertRaises(ValidationError):
            wrong.button_draft()

    # -------------------------------------------------------- the idempotent path
    def test_generating_the_instalment_invoice_twice_returns_the_same_one(self):
        lease = self._lease()
        instrument = self._instrument(lease)
        first = lease._instalment_invoice(instrument)
        second = lease._instalment_invoice(instrument)
        self.assertEqual(first, second)
        self.assertEqual(first.c2p_instalment_date, instrument.maturity_date)

    def test_it_adopts_an_invoice_another_path_raised_unlinked(self):
        """The subscription stamps the lease and the date but knows nothing
        about cheques. Adopting is right and creating a second is not."""
        lease = self._lease()
        instrument = self._instrument(lease)
        orphan = self._stamped_invoice(lease, instrument.maturity_date)
        self.assertFalse(orphan.c2p_instrument_id)
        found = lease._instalment_invoice(instrument)
        self.assertEqual(found, orphan)
        self.assertEqual(found.c2p_instrument_id, instrument)

    def test_the_schedule_line_reads_its_invoice(self):
        """BR-112's second clause, from the register's side."""
        lease = self._lease()
        instrument = self._instrument(lease)
        invoice = lease._instalment_invoice(instrument)
        self.assertEqual(instrument.instalment_invoice_ids, invoice)

    def test_an_instrument_of_another_tenancy_is_refused(self):
        one, two = self._lease(), self._lease()
        with self.assertRaises(UserError):
            two._instalment_invoice(self._instrument(one))

    def test_an_instrument_with_no_maturity_bills_on_its_payment_date(self):
        """`maturity_date` is nullable — a cheque entered before anyone has
        read the date off it has none — while `account.payment.date` is NOT
        NULL. So the fallback is the real behaviour and there is no "no
        instalment date" case.

        The first version of this test asserted a UserError for that case. It
        failed in CI because the write it used to set up the case was refused
        by the not-null constraint before the code under test ran: it proved
        the column is required, which nobody doubted, and never reached the
        branch. The branch has gone with it.
        """
        lease = self._lease()
        instrument = self._instrument(lease)
        instrument.maturity_date = False
        invoice = lease._instalment_invoice(instrument)
        self.assertEqual(invoice.c2p_instalment_date, instrument.date)

    # ------------------------------------------------- the link cannot disagree
    def test_the_link_and_the_stamp_must_name_the_same_tenancy(self):
        one, two = self._lease(), self._lease()
        with self.assertRaises(ValidationError):
            self._stamped_invoice(two, two.date_start, instrument=self._instrument(one))

    def test_a_cheque_may_be_dated_differently_from_the_instalment_it_pays(self):
        """This was refused until the two dates were recognised as two facts: a
        hold (BR-187) moves the cheque and not the rent it is for."""
        lease = self._lease()
        instrument = self._instrument(lease, maturity=lease.date_start + timedelta(days=10))
        invoice = self._stamped_invoice(lease, lease.date_start, instrument=instrument)
        self.assertEqual(invoice.c2p_instrument_id, instrument)
