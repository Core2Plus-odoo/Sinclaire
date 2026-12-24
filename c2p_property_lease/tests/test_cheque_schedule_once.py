"""BR-113: a cheque schedule is written once.

On 24 December 2026 both cheque wizards were run twice on the client's
database within the hour. Register PDCs, opened a second time on a tenancy of
four instalments, offered all four again dated a day later, and the tenancy
held eight cheques. Issue Landlord Cheques, opened a second time on a head
lease, offered the same four dates again, and the bills - which add up the
cheques falling on one date - would have been raised at twice the rent.

The tests that name that defect fail against the wizards as they were: the
second window offers the whole schedule, and nothing refuses it.

Each side has its own test of the other direction, because a refusal is only
worth having if the ordinary run still goes through: the first schedule, a
schedule brought in by halves, an instalment paid in two cheques, and the
second year of a longer head lease.
"""

from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.lease import CHEQUE_PLAN
from .common import building_vals
from .test_landlord_rent import LandlordRentCase

RENT = 120000.0
START = date(2027, 1, 1)
DRAWN_ON = "Schedule Bank"


@tagged("post_install", "-at_install")
class TestTenantScheduleIsWrittenOnce(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        owner = cls.env["res.partner"].create({"name": "Once Landlord"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "ONC", owner_id=owner.id))
        cls.tenant = cls.env["res.partner"].create({"name": "Once Tenant"})
        cls.journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.units = 0

    def setUp(self):
        super().setUp()
        if not self.journal or not self.journal.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method")

    def _tenancy(self, cheques=4):
        """A tenancy of one year on a unit of its own: a unit takes one at a time."""
        type(self).units += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"ONC-{100 + self.units}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": RENT,
                "dewa_no": f"81{self.units:05d}",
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

    def _window(self, lease, first=START, number="710001", lines=None):
        """Register PDCs as the form opens it, or with lines somebody typed."""
        wizard = self.env["c2p.pdc.register"].create(
            {
                "lease_id": lease.id,
                "journal_id": self.journal.id,
                "first_maturity": first,
                "first_cheque_no": number,
                "bank_name": DRAWN_ON,
                "line_ids": [
                    Command.create(
                        {"maturity_date": due, "amount": amount, "cheque_no": f"{number}-{i}", "bank_name": DRAWN_ON}
                    )
                    for i, (due, amount) in enumerate(lines or [])
                ],
            }
        )
        if lines is None:
            wizard._onchange_generate()
        return wizard

    def _dates(self, lease):
        return sorted(lease.payment_ids.mapped("maturity_date"))

    def _quarters(self, first=START):
        return [first + relativedelta(months=3 * i) for i in range(4)]

    # ------------------------------------------------------------ the defect
    def test_register_pdcs_opened_again_the_next_day_offers_nothing_and_registers_nothing(self):
        """What happened on the client's database, step for step."""
        lease = self._tenancy()
        self._window(lease).action_confirm()
        self.assertEqual(self._dates(lease), self._quarters())

        again = self._window(lease, first=START + relativedelta(days=1), number="720001")
        self.assertFalse(again.line_ids, "the window offered a schedule the tenancy already holds")
        self.assertIn("already has 4 cheque", again.standing_note)
        with self.assertRaisesRegex(UserError, "already has a cheque"):
            again.action_confirm()
        self.assertEqual(self._dates(lease), self._quarters())

    def test_lines_typed_for_a_schedule_already_in_are_refused(self):
        """The rule is on the write, not only on what the window proposes."""
        lease = self._tenancy()
        self._window(lease).action_confirm()
        shifted = [(due + relativedelta(days=1), RENT / 4) for due in self._quarters()]
        with self.assertRaisesRegex(UserError, "already has a cheque for the instalment"):
            self._window(lease, number="730001", lines=shifted).action_confirm()
        self.assertEqual(len(lease.payment_ids), 4)

    def test_a_fifth_date_is_not_on_a_four_cheque_schedule(self):
        """Far enough from every cheque to be another instalment, and the
        tenancy has no fifth."""
        lease = self._tenancy()
        self._window(lease).action_confirm()
        with self.assertRaisesRegex(UserError, r"paid in 4 instalment\(s\) a year, 4 over its term"):
            self._window(lease, number="735001", lines=[(START + relativedelta(years=1), RENT / 4)]).action_confirm()
        self.assertEqual(len(lease.payment_ids), 4)

    # ------------------------------------------- and what must still go through
    def test_every_schedule_on_offer_is_registered_whole_the_first_time_and_never_again(self):
        """Walks CHEQUE_PLAN, so a schedule added there is tried here."""
        for count, months in sorted(CHEQUE_PLAN.items()):
            with self.subTest(cheques=count):
                lease = self._tenancy(count)
                self._window(lease).action_confirm()
                self.assertEqual(self._dates(lease), [START + relativedelta(months=months * i) for i in range(count)])
                self.assertAlmostEqual(sum(lease.payment_ids.mapped("amount")), RENT, places=2)
                self.assertFalse(self._window(lease, first=START + relativedelta(days=2)).line_ids)

    def test_a_schedule_brought_in_by_halves_is_completed_by_the_other_half(self):
        lease = self._tenancy()
        first = self._window(lease)
        first.line_ids.sorted("maturity_date")[2:].unlink()
        first.action_confirm()
        self.assertEqual(self._dates(lease), self._quarters()[:2])

        rest = self._window(lease, number="740001")
        self.assertEqual(sorted(rest.line_ids.mapped("maturity_date")), self._quarters()[2:])
        rest.action_confirm()
        self.assertEqual(self._dates(lease), self._quarters())

    def test_a_cancelled_cheque_frees_its_instalment(self):
        lease = self._tenancy()
        self._window(lease).action_confirm()
        withdrawn = lease.payment_ids.sorted("maturity_date")[1]
        withdrawn.action_pdc_cancel(reason="Written on the wrong account")

        again = self._window(lease, number="750001")
        self.assertEqual(again.line_ids.mapped("maturity_date"), [withdrawn.maturity_date])
        again.action_confirm()
        self.assertEqual(len(lease._standing_cheques()), 4)

    def test_an_instalment_paid_in_two_cheques_is_registered_in_one_go(self):
        """Two cheques for one date are one instalment, not two."""
        lease = self._tenancy()
        quarter = RENT / 4
        lines = [(due, quarter) for due in self._quarters()[1:]]
        lines += [(START, quarter / 2), (START, quarter / 2)]
        self._window(lease, lines=lines).action_confirm()
        self.assertEqual(len(lease.payment_ids), 5)
        self.assertEqual(sorted(set(self._dates(lease))), self._quarters())


@tagged("post_install", "-at_install")
class TestLandlordScheduleIsWrittenOnce(LandlordRentCase):
    def _window(self, head, first=None, number="400121", lines=None):
        """Issue Landlord Cheques as the form opens it, or with lines somebody typed."""
        if not self.bank.outbound_payment_method_line_ids:
            self.skipTest("no bank journal with an outbound payment method")
        wizard = self.env["c2p.landlord.cheque.register"].create(
            {
                "head_lease_id": head.id,
                "journal_id": self.bank.id,
                "first_maturity": first or head.date_start,
                "first_cheque_no": number,
                "line_ids": [
                    Command.create({"maturity_date": due, "amount": amount, "cheque_no": f"{number}-{i}"})
                    for i, (due, amount) in enumerate(lines or [])
                ],
            }
        )
        if lines is None:
            wizard._onchange_schedule()
        return wizard

    def _instalments(self, head):
        return [amount for _due, amount, _cheques in head._landlord_instalments()]

    # ------------------------------------------------------------ the defect
    def test_issue_landlord_cheques_opened_again_issues_nothing_and_the_bills_stay_at_the_rent(self):
        """What happened on the client's database: the same four dates twice,
        and four instalments of twice the amount waiting to be billed."""
        head = self._head_lease()
        self._window(head).action_issue()
        self.assertEqual(self._instalments(head), [300000.0] * 4)

        again = self._window(head, number="400221")
        self.assertFalse(again.line_ids, "the window offered a schedule the head lease already holds")
        self.assertIn("already has 4 cheque", again.standing_note)
        with self.assertRaisesRegex(UserError, "already has a cheque"):
            again.action_issue()
        self.assertEqual(len(head.payment_ids), 4)
        self.assertEqual(self._instalments(head), [300000.0] * 4)

    def test_lines_typed_for_dates_already_issued_are_refused(self):
        """The rule is on the write, not only on what the window proposes."""
        head = self._head_lease()
        self._window(head).action_issue()
        with self.assertRaisesRegex(UserError, "already has a cheque for the instalment"):
            self._window(head, number="400321", lines=self._quarters(head)).action_issue()
        self.assertEqual(self._instalments(head), [300000.0] * 4)

    def test_a_one_year_head_lease_has_no_second_year_to_issue(self):
        head = self._head_lease()
        self._window(head).action_issue()
        next_year = head.date_start + relativedelta(years=1)
        self.assertFalse(self._window(head, first=next_year, number="400421").line_ids)
        with self.assertRaisesRegex(UserError, r"paid in 4 instalment\(s\) a year, 4 over its term"):
            self._window(head, number="400521", lines=[(next_year, 300000.0)]).action_issue()
        self.assertEqual(len(head.payment_ids), 4)

    # ------------------------------------------- and what must still go through
    def test_the_second_year_of_a_longer_head_lease_is_issued_by_a_second_run(self):
        """Dated a few days ahead of the anniversary, as a cheque book often
        is: those are next year's instalments and not this year's again."""
        head = self._head_lease(date_end=self.start + relativedelta(years=2, days=-1))
        self._window(head).action_issue()

        early = head.date_start + relativedelta(years=1, days=-4)
        second = self._window(head, first=early, number="400621")
        self.assertEqual(len(second.line_ids), 4)
        second.action_issue()
        self.assertEqual(len(head.payment_ids), 8)
        self.assertEqual(self._instalments(head), [300000.0] * 8)

        third = self._window(head, first=head.date_start + relativedelta(years=1), number="400721")
        self.assertFalse(third.line_ids, "both years are in, and a third run offered more")

    def test_a_cheque_given_for_one_that_bounced_does_not_use_up_an_instalment(self):
        """BR-117. The replacement pays the instalment of the cheque it
        replaces, so a head lease with one is still exactly full."""
        head, cheques = self._running()
        cheques[0].action_pdc_deposit()
        cheques[0].action_pdc_bounce()
        made_good = self._issue(head, [(self.today, 300000.0)], numbered_from=50)
        cheques[0].action_link_replacement(made_good)

        self.assertEqual(len(head._standing_cheques()), 4)
        self.assertFalse(self._window(head, number="400821").line_ids)
