"""BR-015, BR-028, BR-117, BR-118: what the company owes its landlords.

Two questions, kept apart because the agreement keeps them apart. What is owed
follows the cheques: one bill for each date in the signed payment schedule.
What is a cost follows the calendar: the same money by day over the term,
"regardless of payment dates, free periods, deposits or PDCs" (BR-028).

Standard Odoo answers both. The bills are ordinary vendor bills on the Head
Lease Rent product, and the spreading is Odoo's own deferred expenses, driven
by the period each bill line carries. So what is tested here is what this
module adds: the schedule read off the cheques, the bills it raises, and the
cheques reaching the ledger. Odoo's deferral is Odoo's to test; the tests that
touch its fields run only where the Accounting app is installed.
"""

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import building_vals
from .common import confirm_by_bank
from .common import head_lease_rent_product
from .common import head_lease_vals
from .common import landlord_rent_cost_account

RENT = 1200000.0


class LandlordRentCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Rent Landlord"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "LRT", owner_id=cls.landlord.id))
        cls.product = head_lease_rent_product(cls.env)
        cls.cost = landlord_rent_cost_account(cls.env)
        cls.bank = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.today = fields.Date.context_today(cls.env.user)
        # A year that began on the first of this month. Its first month ends
        # today or later, so nothing these tests build is dated in the past
        # unless a test asks for that.
        cls.start = cls.today.replace(day=1)
        # has_group() is a real membership check even for the superuser, so
        # the finance-only actions need somebody who is in finance.
        cls.finance = new_test_user(
            cls.env,
            login="c2p_rent_finance",
            groups="c2p_property_lease.group_finance,account.group_account_invoice",
        )

    def _head_lease(self, start=None, building=None, **kw):
        start = start or self.start
        vals = head_lease_vals(
            self.env,
            building or self.building,
            self.landlord,
            date_start=start,
            date_end=start + relativedelta(years=1, days=-1),
            annual_amount=RENT,
        )
        return self.env["c2p.head.lease"].create({**vals, **kw})

    def _quarters(self, head, amounts=(300000.0, 300000.0, 300000.0, 300000.0)):
        return [(head.date_start + relativedelta(months=3 * i), amount) for i, amount in enumerate(amounts)]

    def _issue(self, head, schedule, numbered_from=0):
        """Hand the landlord a cheque for each (date, amount)."""
        if not self.bank.outbound_payment_method_line_ids:
            self.skipTest("no bank journal with an outbound payment method")
        cheques = self.env["account.payment"]
        for index, (due, amount) in enumerate(schedule, start=numbered_from):
            cheques |= cheques.create(
                {
                    "partner_id": head.landlord_id.id,
                    "partner_type": "supplier",
                    "payment_type": "outbound",
                    "amount": amount,
                    "date": due,
                    "journal_id": self.bank.id,
                    "payment_method_line_id": self.bank.outbound_payment_method_line_ids[0].id,
                    "head_lease_id": head.id,
                    "cheque_no": f"7{head.id:03d}{index:02d}",
                    "maturity_date": due,
                    "pdc_state": "held",
                }
            )
        return cheques

    def _running(self, schedule=None, **kw):
        """A head lease with its cheques handed over, activated by the button."""
        head = self._head_lease(**kw)
        cheques = self._issue(head, schedule or self._quarters(head))
        head.action_activate()
        return head, cheques

    def _bills(self, head):
        return head.move_ids.filtered(lambda m: m.move_type == "in_invoice").sorted("c2p_instalment_date")

    def _needs_odoo_deferrals(self):
        """Odoo's deferred expense fields come with the Accounting app
        (Enterprise), a soft dependency. Without it a landlord bill is an
        ordinary bill and there is nothing of ours to assert."""
        if "deferred_start_date" not in self.env["account.move.line"]._fields:
            self.skipTest("the Accounting app (deferred expenses) is not installed")

    def _owed_to_landlord(self):
        """The landlord's payable, straight from the ledger. Positive: owed."""
        return -sum(
            self.env["account.move.line"]
            .search(
                [
                    ("partner_id", "=", self.landlord.id),
                    ("parent_state", "=", "posted"),
                    ("account_id.account_type", "=", "liability_payable"),
                ]
            )
            .mapped("balance")
        )


@tagged("post_install", "-at_install")
class TestLandlordBills(LandlordRentCase):
    def test_activating_a_head_lease_raises_one_draft_bill_per_cheque_date(self):
        """The schedule is the cheques, and the real ones are not regular: a
        longer gap for a rent-free period, and a last cheque that takes the
        rounding."""
        head = self._head_lease()
        schedule = [
            (head.date_start, 466000.0),
            (head.date_start + relativedelta(months=5), 466000.0),
            (head.date_start + relativedelta(months=9), 268000.0),
        ]
        cheques = self._issue(head, schedule)
        head.action_activate()
        bills = self._bills(head)
        self.assertEqual(set(bills.mapped("state")), {"draft"}, "Finance posts; activation does not.")
        self.assertEqual(
            [(b.invoice_date, b.invoice_date_due, b.amount_total) for b in bills], [(d, d, a) for d, a in schedule]
        )
        self.assertEqual(bills.partner_id, self.landlord)
        self.assertEqual(bills.c2p_instrument_id, cheques)
        lines = bills.invoice_line_ids
        self.assertEqual(lines.product_id, self.product)
        self.assertEqual(lines.account_id, self.cost, "The account finance set on the product.")
        analytic = str(self.building.analytic_account_id.id)
        self.assertTrue(all(line.analytic_distribution == {analytic: 100.0} for line in lines))

    def test_no_vat_is_guessed_on_a_landlord_bill(self):
        """Which head leases carry VAT, and on what share, is the client's to
        say (OD-37). Left to Odoo a bill line takes the product's vendor
        taxes, or failing those the account's default ones, and Odoo gives a
        product the company's default purchase tax when it creates it. Either
        would put the same VAT on every head lease, residential or not."""
        tax = self.env.company.account_purchase_tax_id
        self.assertTrue(tax, "the condition this test exists for")
        self.product.supplier_taxes_id = tax
        self.cost.tax_ids = tax
        head, _cheques = self._running()
        self.assertFalse(self._bills(head).invoice_line_ids.tax_ids)

    def test_two_cheques_for_one_date_are_one_instalment(self):
        """Some landlords take every instalment as two cheques."""
        head = self._head_lease()
        self._issue(head, [(head.date_start, 200000.0), (head.date_start, 100000.0)])
        head.action_activate()
        bills = self._bills(head)
        self.assertEqual(len(bills), 1)
        self.assertEqual(bills.amount_total, 300000.0)

    def test_raising_the_bills_again_bills_nothing_twice(self):
        head, _cheques = self._running()
        self.assertFalse(head._raise_landlord_bills())
        self.assertEqual(len(self._bills(head)), 4)

    def test_a_second_live_bill_for_one_instalment_is_refused(self):
        """BR-112's rule, for money going the other way. On the write and not
        only in the action that raises them."""
        head, _cheques = self._running()
        first = self._bills(head)[0]
        with self.assertRaises(ValidationError):
            self.env["account.move"].create(
                {
                    "move_type": "in_invoice",
                    "partner_id": self.landlord.id,
                    "invoice_date": first.invoice_date,
                    "c2p_head_lease_id": head.id,
                    "c2p_instalment_date": first.c2p_instalment_date,
                }
            )

    def test_a_cancelled_cheque_is_not_billed(self):
        head = self._head_lease()
        cheques = self._issue(head, self._quarters(head))
        cheques[3].action_pdc_cancel(reason="Returned by the landlord")
        head.action_activate()
        self.assertEqual(len(self._bills(head)), 3)

    def test_a_cheque_that_makes_good_a_returned_one_is_not_a_second_instalment(self):
        """BR-117. Billed again, the landlord would be owed the instalment twice."""
        head, cheques = self._running()
        cheques[0].action_pdc_deposit()
        cheques[0].action_pdc_bounce()
        good = self._issue(head, [(self.today, 300000.0)], numbered_from=50)
        cheques[0].action_link_replacement(good)
        self.assertFalse(head._raise_landlord_bills())
        self.assertEqual(len(self._bills(head)), 4)

    def test_a_head_lease_loaded_already_running_is_not_billed(self):
        """It was billed in the system it came from."""
        head = self._head_lease(state="active")
        self._issue(head, self._quarters(head))
        self.assertFalse(head.move_ids)

    def test_cheques_presented_before_this_system_are_not_billed_again(self):
        """A loaded head lease arrives with cheques already cleared and no
        entry behind them. Their instalments were billed where they were paid."""
        head = self._head_lease(state="active")
        cheques = self._issue(head, self._quarters(head))
        for cheque in cheques[:2]:
            cheque.with_context(c2p_pdc_move_recorded=True).pdc_state = "cleared"
        head.with_user(self.finance).action_raise_landlord_bills()
        self.assertEqual(self._bills(head).mapped("c2p_instalment_date"), cheques[2:].mapped("maturity_date"))

    def test_cheques_issued_after_activation_are_billed_by_finance(self):
        head = self._head_lease()
        head.action_activate()
        self.assertFalse(head.move_ids)
        self.assertIn("waiting to be billed", " ".join(head.message_ids.mapped("body")))
        self._issue(head, self._quarters(head))
        # A leasing agent. Not a Leasing Manager: that role carries billing
        # rights of its own, and this is a check on billing rights.
        agent = new_test_user(self.env, login="c2p_rent_agent", groups="c2p_property_lease.group_property_user")
        with self.assertRaises(UserError):
            head.with_user(agent).action_raise_landlord_bills()
        head.with_user(self.finance).action_raise_landlord_bills()
        self.assertEqual(len(self._bills(head)), 4)

    def test_a_bill_that_no_longer_agrees_with_its_cheque_is_pointed_out(self):
        """Not corrected: the bill may be right and the cheque due for replacement."""
        head, cheques = self._running()
        cheques[1].amount = 250000.0
        head._raise_landlord_bills()
        self.assertEqual(self._bills(head)[1].amount_total, 300000.0)
        self.assertIn("no longer agree", " ".join(head.message_ids.mapped("body")))

    def test_a_credit_note_from_the_landlord_belongs_to_the_head_lease(self):
        """A discount is given by taking a cheque back and writing a smaller
        one. Unstamped, the credit would be missing from the head lease it
        reduces."""
        head, _cheques = self._running()
        bill = self._bills(head)[0]
        bill.action_post()
        credit = bill._reverse_moves([{"invoice_date": self.today}])
        self.assertEqual(credit.c2p_head_lease_id, head)
        self.assertEqual(head.bill_count, 5)

    def test_terminating_a_head_lease_leaves_its_bills_for_finance(self):
        """What the landlord gives back is a settlement, not a calculation."""
        head, _cheques = self._running()
        bills = self._bills(head)
        bills[0].action_post()
        head.action_terminate()
        self.assertEqual(bills.mapped("state"), ["posted", "draft", "draft", "draft"])
        self.assertIn("1 posted", " ".join(head.message_ids.mapped("body")))


@tagged("post_install", "-at_install")
class TestLandlordRentIsSpreadByOdoo(LandlordRentCase):
    def test_this_module_makes_no_entry_of_its_own_for_the_cost(self):
        """The first build of landlord rent charged it with monthly entries of
        its own, where Odoo's deferred expenses already do that. This fails if
        an entry of ours comes back."""
        head, _cheques = self._running()
        self._bills(head).action_post()
        ours = self.env["account.move"].search([("c2p_head_lease_id", "=", head.id)])
        self.assertEqual(set(ours.mapped("move_type")), {"in_invoice"})

    def test_the_charge_cannot_start_outside_the_term(self):
        head = self._head_lease()
        with self.assertRaises(ValidationError):
            head.recognition_start = head.date_end + relativedelta(days=1)

    def test_every_bill_line_carries_the_whole_lease_as_its_period(self):
        """BR-028, "regardless of payment dates": the period is the lease's on
        every bill, whenever its cheque falls. Odoo spreads each bill over it."""
        self._needs_odoo_deferrals()
        head, _cheques = self._running()
        lines = self._bills(head).invoice_line_ids
        self.assertEqual(set(lines.mapped("deferred_start_date")), {head.date_start})
        self.assertEqual(set(lines.mapped("deferred_end_date")), {head.date_end})

    def test_finance_can_start_the_charge_later_than_the_lease(self):
        """Whether a rent-free period delays the cost is not ours to decide
        (OD-36). The date is finance's, and a draft bill follows it."""
        self._needs_odoo_deferrals()
        head, _cheques = self._running()
        later = head.date_start + relativedelta(months=1)
        head.recognition_start = later
        lines = self._bills(head).invoice_line_ids
        self.assertEqual(set(lines.mapped("deferred_start_date")), {later})
        self.assertEqual(set(lines.mapped("deferred_end_date")), {head.date_end})

    def test_a_posted_bill_keeps_its_period_and_is_pointed_out(self):
        """Odoo has already spread it. Changing that means resetting the bill,
        which is finance's to do knowingly."""
        self._needs_odoo_deferrals()
        company = self.env.company
        company.deferred_expense_journal_id = self.env["account.journal"].search(
            [("type", "=", "general"), ("company_id", "=", company.id)], limit=1
        )
        company.deferred_expense_account_id = self.env["account.account"].create(
            {"name": "Rent Paid Ahead (test)", "code": "139901", "account_type": "asset_prepayments"}
        )
        head, _cheques = self._running()
        bills = self._bills(head)
        bills[0].action_post()
        head.recognition_start = head.date_start + relativedelta(months=1)
        self.assertEqual(bills[0].invoice_line_ids.deferred_start_date, head.date_start)
        self.assertEqual(set(bills[1:].invoice_line_ids.mapped("deferred_start_date")), {head.recognition_start})
        self.assertIn("still spread over the earlier", " ".join(head.message_ids.mapped("body")))


@tagged("post_install", "-at_install")
class TestLandlordChequesReachTheLedger(LandlordRentCase):
    def test_a_cheque_in_the_landlord_s_hands_is_not_in_the_accounts(self):
        _head, cheques = self._running()
        self.assertFalse(cheques.move_id)

    def test_presenting_a_cheque_posts_the_payment_and_settles_its_bill(self):
        head, cheques = self._running()
        bill = self._bills(head)[0]
        bill.action_post()
        self.assertEqual(self._owed_to_landlord(), 300000.0)
        cheques[0].action_pdc_deposit()
        self.assertEqual(cheques[0].move_id.state, "posted")
        self.assertEqual(bill.amount_residual, 0.0)
        self.assertEqual(self._owed_to_landlord(), 0.0)

    def test_a_cheque_presented_before_its_bill_is_posted_settles_it_on_posting(self):
        head, cheques = self._running()
        cheques[0].action_pdc_deposit()
        self.assertEqual(self._owed_to_landlord(), -300000.0, "Paid, with nothing yet billed against it.")
        bill = self._bills(head)[0]
        bill.action_post()
        self.assertEqual(bill.amount_residual, 0.0)

    def test_an_instalment_paid_in_two_cheques_is_settled_by_both(self):
        head = self._head_lease()
        cheques = self._issue(head, [(head.date_start, 200000.0), (head.date_start, 100000.0)])
        head.action_activate()
        bill = self._bills(head)
        bill.action_post()
        cheques[0].action_pdc_deposit()
        self.assertEqual(bill.amount_residual, 100000.0)
        cheques[1].action_pdc_deposit()
        self.assertEqual(bill.amount_residual, 0.0)

    def test_a_cheque_of_ours_does_not_clear_until_the_bank_says_so(self):
        """BR-118, for money going out."""
        _head, cheques = self._running()
        cheques[0].action_pdc_deposit()
        with self.assertRaisesRegex(UserError, "bank statement"):
            cheques[0].action_pdc_clear()
        confirm_by_bank(cheques[0])
        self.assertEqual(cheques[0].pdc_state, "cleared")

    def test_our_own_returned_cheque_leaves_the_landlord_unpaid(self):
        """BR-117. A reversal, so the day it was presented still shows it."""
        head, cheques = self._running()
        bill = self._bills(head)[0]
        bill.action_post()
        cheques[0].action_pdc_deposit()
        entry = cheques[0].move_id
        cheques[0].action_pdc_bounce()
        self.assertEqual(bill.amount_residual, 300000.0)
        self.assertEqual(self._owed_to_landlord(), 300000.0)
        self.assertEqual(entry.state, "posted")
        self.assertEqual(len(entry.reversal_move_ids), 1)
        self.assertTrue(cheques[0].has_bounced)

    def test_the_cheque_that_makes_it_good_pays_the_same_bill(self):
        head, cheques = self._running()
        bill = self._bills(head)[0]
        bill.action_post()
        cheques[0].action_pdc_deposit()
        cheques[0].action_pdc_bounce()
        good = self._issue(head, [(self.today, 300000.0)], numbered_from=50)
        cheques[0].action_link_replacement(good)
        good.action_pdc_deposit()
        self.assertEqual(bill.amount_residual, 0.0)

    def test_a_cheque_with_no_bill_of_its_own_pays_the_oldest_one_unpaid(self):
        """A cheque swapped for a smaller one, or re-dated, matches no bill.
        Left unapplied, the landlord would read as both owed and overpaid."""
        head, cheques = self._running()
        bills = self._bills(head)
        bills[:2].action_post()
        cheques[0].action_pdc_cancel(reason="Replaced at the agreed discount")
        swapped = self._issue(head, [(self.today + relativedelta(days=10), 250000.0)], numbered_from=60)
        swapped.action_pdc_deposit()
        self.assertEqual(bills[0].amount_residual, 50000.0)
        self.assertEqual(bills[1].amount_residual, 300000.0)

    def test_odoo_s_own_buttons_cannot_move_a_landlord_cheque(self):
        _head, cheques = self._running()
        for button in ("action_post", "action_cancel"):
            with self.assertRaisesRegex(UserError, "register"):
                getattr(cheques[0], button)()
        with self.assertRaises(UserError):
            cheques[0].unlink()
        cheques[0].action_pdc_deposit()
        with self.assertRaisesRegex(UserError, "register"):
            cheques[0].move_id.button_draft()

    def test_a_tenant_s_cheque_for_a_landlord_still_makes_no_entry(self):
        """BR-116 is untouched by any of this: that money was never ours."""
        managed = self.env["c2p.building"].create(
            building_vals(self.env, "LRM", owner_id=self.landlord.id, operating_model="owner_management")
        )
        unit = self.env["c2p.unit"].create(
            {
                "name": "LRM-101",
                "building_id": managed.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 800.0,
                "market_rent": 90000.0,
                "dewa_no": "2500001",
            }
        )
        unit.sudo().action_release()
        tenant = self.env["res.partner"].create({"name": "Rent Tenant"})
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": tenant.id,
                "unit_id": unit.id,
                "date_start": self.start,
                "date_end": self.start + relativedelta(years=1, days=-1),
                "annual_rent": 90000.0,
                "cheque_count": "1",
            }
        )
        cheque = self.env["account.payment"].create(
            {
                "partner_id": tenant.id,
                "partner_type": "customer",
                "payment_type": "inbound",
                "amount": 90000.0,
                "journal_id": self.bank.id,
                "lease_id": lease.id,
                "cheque_no": "790001",
                "maturity_date": self.start,
            }
        )
        self.assertTrue(cheque.is_owner_funds)
        cheque.action_pdc_deposit()
        self.assertFalse(cheque.move_id)
