"""NS-029: one rule for the journal a tenant's cheques go on.

Register PDCs looked for a journal coded PDCR and for nothing else. The
tenancy's own rule, which puts the schedule's expected cheques on a journal
(BR-114), falls back to a bank journal where the database has no PDC journal.
The client's database has none, so its expected cheques went on Bank and the
window opened with the box empty on every tenancy for somebody to choose Bank
by hand. Found on 28 December 2026, writing the handbook's page for that
window.

The tests that name that defect do not pass against the window as it was: the
box is empty, the session's company decides, and a window made without a form
cannot be made at all. Two pass on both and say so - a database that has a PDC
journal, and somebody choosing another journal - because the fix must cost
neither.
"""

from datetime import date

from dateutil.relativedelta import relativedelta

from odoo.tests import Form
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from .common import building_vals

RENT = 96000.0
START = date(2027, 2, 1)
DRAWN_ON = "Journal Bank"


@tagged("post_install", "-at_install")
class TestOneRuleForTheChequeJournal(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        owner = cls.env["res.partner"].create({"name": "Journal Landlord"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "JRN", owner_id=owner.id))
        cls.tenant = cls.env["res.partner"].create({"name": "Journal Tenant"})
        cls.units = 0

    def setUp(self):
        super().setUp()
        Journal = self.env["account.journal"]
        mine = [("company_id", "=", self.env.company.id)]
        # The client's database, in small: no journal coded PDCR. A test that
        # wants one makes it.
        Journal.search([("code", "=", "PDCR")]).active = False
        self.bank = Journal.search([*mine, ("type", "=", "bank")], limit=1)
        if not self.bank or not self.bank.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method")

    def _tenancy(self, cheques=4):
        type(self).units += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"JRN-{100 + self.units}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 850.0,
                "market_rent": RENT,
                "dewa_no": f"83{self.units:05d}",
            }
        )
        unit.sudo().action_release()
        return self.env["c2p.lease"].create(
            {
                "unit_id": unit.id,
                "tenant_id": self.tenant.id,
                "date_start": START,
                "date_end": START + relativedelta(years=1, days=-1),
                "annual_rent": RENT,
                "cheque_count": str(cheques),
            }
        )

    def _opened(self, lease):
        """Register PDCs as the tenancy's own button opens it."""
        action = lease.action_register_pdcs()
        return Form(lease.env[action["res_model"]].with_context(**action["context"]))

    def _pdc_journal(self, company=None):
        company = company or self.env.company
        return self.env["account.journal"].create(
            {"name": "Post-Dated Cheques", "code": "PDCR", "type": "bank", "company_id": company.id}
        )

    def test_the_window_opens_on_a_bank_journal_where_there_is_no_pdc_journal(self):
        """The defect. Fails against the window as it was: the box was empty."""
        lease = self._tenancy()
        window = self._opened(lease)
        self.assertTrue(window.journal_id, "Register PDCs opened with no journal")
        self.assertEqual(window.journal_id.type, "bank")
        self.assertEqual(window.journal_id, lease._cheque_journal())

    def test_the_window_opens_on_the_pdc_journal_where_there_is_one(self):
        """The direction the fix must not cost: this passed before it too. A
        database that does have a PDC journal still opens on it."""
        pdc = self._pdc_journal()
        lease = self._tenancy()
        self.assertEqual(self._opened(lease).journal_id, pdc)
        self.assertEqual(lease._cheque_journal(), pdc)

    def test_the_cheques_expected_and_the_cheques_handed_in_go_on_one_journal(self):
        """What the two rules were for. The schedule's expected cheques are made
        by the tenancy and the ones handed in by this window; with a rule each,
        one tenancy's cheques sat on a journal the window did not offer."""
        lease = self._tenancy()
        lease.action_generate_expected_cheques()
        expected = self.env["account.payment"].sudo().search([("lease_id", "=", lease.id)])
        self.assertTrue(expected, "the schedule made no expected cheques")
        self.assertEqual(expected.journal_id, self._opened(lease).journal_id)

    def test_a_window_made_without_a_form_gets_the_tenancys_journal_too(self):
        """A default on the form would not reach this: an import, a script or a
        test that names the tenancy and no journal. Against the window as it
        was this stops in error, the journal being required and not found."""
        lease = self._tenancy()
        window = self.env["c2p.pdc.register"].create(
            {"lease_id": lease.id, "first_maturity": START, "first_cheque_no": "720001", "bank_name": DRAWN_ON}
        )
        self.assertEqual(window.journal_id, lease._cheque_journal())

    def test_the_journal_is_of_the_tenancys_company_not_the_sessions(self):
        """The window read the company the user happened to be working in. With
        a PDC journal there and none in the tenancy's, it opened on the other
        company's journal. Fails against the window as it was."""
        other = self.env["res.company"].create({"name": "Journal Other Co"})
        theirs = self._pdc_journal(other)
        lease = self._tenancy()
        window = self._opened(lease.with_company(other))
        self.assertEqual(window.journal_id.company_id, lease.company_id)
        self.assertNotEqual(window.journal_id, theirs)

    def test_whoever_takes_the_cheques_in_may_choose_another_journal(self):
        """A proposal, not a derivation: this passed before the fix too. Here
        for the day the box is made read-only, or the rule is hung on more than
        the tenancy and overwrites what somebody chose."""
        second = self.env["account.journal"].create(
            {"name": "Counter Bank", "code": "CTRB", "type": "bank", "company_id": self.env.company.id}
        )
        lease = self._tenancy()
        window = self._opened(lease)
        # Whichever of the two the window did not propose.
        chosen = ((self.bank | second) - window.journal_id)[:1]
        self.assertTrue(chosen)
        window.journal_id = chosen
        window.first_maturity = START
        window.first_cheque_no = "730001"
        window.bank_name = DRAWN_ON
        wizard = window.save()
        self.assertEqual(wizard.journal_id, chosen)
        wizard.action_confirm()
        handed_in = self.env["account.payment"].sudo().search([("lease_id", "=", lease.id)])
        self.assertEqual(len(handed_in), 4)
        self.assertEqual(handed_in.journal_id, chosen)
