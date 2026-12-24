"""BR-076, BR-107, BR-110, BR-117, BR-118: the tenant's money, end to end.

Before this, a tenancy could be activated, its cheques deposited and cleared,
and the tenant moved out, without one journal entry being made. Every status
was right and the accounts were empty. So most of these tests assert on the
ledger - balances, residuals, accounts - and not on a status or a button.
"""

from datetime import timedelta
from itertools import pairwise
from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from ..models.lease_billing import DEPOSIT_ACCOUNT_TYPES
from .common import complete_tenant_file
from .common import confirm_by_bank
from .common import deposit_account
from .common import deposit_product
from .common import pay_invoice
from .common import receive_deposit


class TenantMoneyCase(TransactionCase):
    _seq = 0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Money Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Money Tenant"})
        cls.plan = cls.env["account.analytic.plan"].create({"name": "Money Properties"})
        cls.building = cls._make_building("MNY")
        cls.today = fields.Date.context_today(cls.env.user)
        # Residential rent is exempt. The test company's default tax is not
        # the UAE's, and the module ships the product without one on purpose.
        exempt = cls.env["account.tax"].create({"name": "Exempt (test)", "amount": 0.0, "type_tax_use": "sale"})
        cls.env.ref("c2p_property_lease.product_residential_rent").taxes_id = exempt

    @classmethod
    def _make_building(cls, code, **kw):
        vals = {
            "name": f"{code} Tower",
            "code": code,
            "owner_id": cls.landlord.id,
            "analytic_account_id": cls.env["account.analytic.account"]
            .create({"name": f"{code} Tower", "plan_id": cls.plan.id})
            .id,
        }
        return cls.env["c2p.building"].create({**vals, **kw})

    def _lease(self, building=None, unit_type="1br", **kw):
        type(self)._seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"MNY-{self._seq:03d}",
                "building_id": (building or self.building).id,
                "unit_type": unit_type,
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": f"24{self._seq:05d}",
            }
        )
        unit.sudo().action_release()
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": unit.id,
            "date_start": self.today,
            # A calendar year, not 364 days: across a 29 February the two
            # differ, and the full-year tests would fail on the calendar.
            "date_end": self.today + relativedelta(years=1, days=-1),
            "annual_rent": 100000.0,
            "cheque_count": "4",
        }
        return self.env["c2p.lease"].create({**vals, **kw})

    def _give_cheques(self, lease, amounts=None, shift=0):
        """Generate the agreed schedule and have the tenant hand it over."""
        lease.action_generate_expected_cheques()
        cheques = lease.payment_ids.sorted("maturity_date")
        for index, cheque in enumerate(cheques):
            cheque.cheque_no = f"{lease.id}{index:03d}"
            if amounts:
                cheque.amount = amounts[index]
            if shift:
                cheque.maturity_date += timedelta(days=shift)
        cheques.action_pdc_receive()
        lease.invalidate_recordset()
        return cheques

    def _running(self, amounts=None, shift=0, **kw):
        """A tenancy activated through the button, with its cheques in hand."""
        lease = self._lease(**kw)
        cheques = self._give_cheques(lease, amounts, shift)
        complete_tenant_file(lease)
        lease.action_activate()
        return lease, cheques

    def _rent_invoices(self, lease):
        return lease.invoice_ids.filtered("c2p_instalment_date").sorted("c2p_instalment_date")

    def _ledger(self, lease_or_partner):
        """The tenant's receivable, straight from the ledger."""
        return sum(
            self.env["account.move.line"]
            .search(
                [
                    ("partner_id", "=", self.tenant.id),
                    ("parent_state", "=", "posted"),
                    ("account_id.account_type", "=", "asset_receivable"),
                ]
            )
            .mapped("balance")
        )


@tagged("post_install", "-at_install")
class TestActivationBills(TenantMoneyCase):
    def test_activating_a_tenancy_raises_one_draft_invoice_per_instalment(self):
        """The defect: activation used to set two statuses and bill nothing."""
        lease, cheques = self._running()
        invoices = self._rent_invoices(lease)
        self.assertEqual(len(invoices), 4)
        self.assertEqual(set(invoices.mapped("state")), {"draft"}, "Finance posts; activation does not.")
        self.assertEqual(invoices.mapped("c2p_instalment_date"), [slot[0] for slot in lease._cheque_schedule()])
        self.assertEqual(invoices.c2p_instrument_id, cheques)
        self.assertEqual(invoices.partner_id, self.tenant)

    def test_the_invoices_add_up_to_the_annual_rent_whatever_the_rounding(self):
        lease, _cheques = self._running(annual_rent=100000.0, cheque_count="3")
        self.assertAlmostEqual(sum(self._rent_invoices(lease).mapped("amount_untaxed")), 100000.0, places=2)

    def test_unequal_cheques_that_cover_the_rent_are_billed_as_agreed(self):
        lease, _cheques = self._running(amounts=[40000.0, 20000.0, 20000.0, 20000.0])
        self.assertEqual(self._rent_invoices(lease).mapped("amount_untaxed"), [40000.0, 20000.0, 20000.0, 20000.0])

    def test_a_cheque_dated_after_its_instalment_does_not_move_the_instalment(self):
        lease, cheques = self._running(shift=5)
        invoices = self._rent_invoices(lease)
        self.assertEqual(invoices[0].c2p_instalment_date, lease.date_start)
        self.assertEqual(invoices[0].c2p_instrument_id, cheques[0])

    def test_raising_the_invoices_again_bills_nothing_twice(self):
        lease, _cheques = self._running()
        self.assertFalse(lease._raise_invoices())
        self.assertEqual(len(self._rent_invoices(lease)), 4)

    def test_a_postponed_cheque_does_not_bill_its_instalment_again(self):
        """BR-187 moves the cheque's date. Looked up by that date, the
        instalment read as never billed."""
        lease, cheques = self._running()
        cheques[0].maturity_date += timedelta(days=20)
        invoice = lease._instalment_invoice(cheques[0])
        self.assertEqual(invoice, self._rent_invoices(lease)[0])
        self.assertEqual(len(self._rent_invoices(lease)), 4)

    def test_a_leasing_agent_can_activate_without_accounting_rights(self):
        agent = new_test_user(self.env, login="c2p_money_agent", groups="c2p_property_lease.group_property_user")
        lease = self._lease()
        self._give_cheques(lease)
        complete_tenant_file(lease)
        lease.with_user(agent).action_activate()
        self.assertEqual(len(self._rent_invoices(lease)), 4)
        with self.assertRaises(UserError):
            lease.with_user(agent).action_raise_invoices()

    def test_rent_on_an_owner_managed_building_is_never_our_income(self):
        """BRD §6.1. Billing used to ignore the operating model."""
        managed = self._make_building("MNO", operating_model="owner_management")
        lease, _cheques = self._running(building=managed)
        self.assertEqual(lease.state, "active")
        self.assertFalse(lease.invoice_ids)

    def test_a_tenancy_loaded_from_another_system_is_not_billed(self):
        lease = self._lease()
        lease._activate_as_loaded()
        self.assertFalse(lease.invoice_ids)

    def test_a_commercial_tenancy_is_billed_with_the_commercial_product(self):
        lease, _cheques = self._running(unit_type="shop")
        product = self.env.ref("c2p_property_lease.product_commercial_rent").product_variant_id
        self.assertEqual(self._rent_invoices(lease).invoice_line_ids.product_id, product)

    def test_each_invoice_is_due_on_its_instalment_whatever_the_contact_s_terms(self):
        """Due on the day it was created, a whole year's rent would read as
        overdue the moment finance posted it."""
        self.tenant.property_payment_term_id = self.env.ref("account.account_payment_term_30days")
        lease, _cheques = self._running()
        for invoice in self._rent_invoices(lease):
            self.assertEqual(invoice.invoice_date, invoice.c2p_instalment_date)
            self.assertEqual(invoice.invoice_date_due, invoice.c2p_instalment_date)

    def test_no_rent_is_billed_for_after_a_short_tenancy_ends(self):
        lease, _cheques = self._running(date_end=self.today + timedelta(days=150))
        invoices = self._rent_invoices(lease)
        self.assertEqual(len(invoices), 2)
        self.assertLessEqual(max(invoices.mapped("c2p_instalment_date")), lease.date_end)
        self.assertIn("Check the invoices", " ".join(lease.message_ids.mapped("body")))

    def test_a_full_year_raises_no_such_warning(self):
        lease, _cheques = self._running()
        self.assertNotIn("Check the invoices", " ".join(lease.message_ids.mapped("body")))

    def test_the_periods_follow_on_with_no_gap_and_no_overlap(self):
        for count in ("1", "2", "3", "4", "6", "12"):
            lease = self._lease(cheque_count=count)
            schedule = lease._billing_schedule()
            self.assertEqual(len(schedule), int(count))
            self.assertEqual(schedule[0][0], lease.date_start)
            self.assertEqual(schedule[-1][1], lease.date_end)
            for (_s, end, _a, _c), (start, _e, _b, _d) in pairwise(schedule):
                self.assertEqual(start - end, timedelta(days=1))

    def test_a_tenancy_billed_by_instalment_refuses_a_subscription_as_well(self):
        """Both would bill the same rent."""
        lease, _cheques = self._running()
        with self.assertRaisesRegex(UserError, "twice"):
            lease.action_create_subscription()

    def test_ending_early_withdraws_drafts_for_rent_after_the_end(self):
        lease, _cheques = self._running()
        first, *later = self._rent_invoices(lease)
        first.action_post()
        lease._set_state("terminated", date_end=lease.date_start + timedelta(days=30))
        self.assertEqual(first.state, "posted")
        self.assertEqual({m.state for m in later}, {"cancel"})


@tagged("post_install", "-at_install")
class TestChequesReachTheLedger(TenantMoneyCase):
    def test_a_cheque_in_the_drawer_is_not_in_the_accounts(self):
        _lease, cheques = self._running()
        self.assertFalse(cheques.move_id)

    def test_depositing_posts_the_receipt_and_settles_its_instalment(self):
        lease, cheques = self._running()
        invoice = self._rent_invoices(lease)[0]
        invoice.action_post()
        self.assertEqual(self._ledger(lease), 25000.0)
        cheques[0].action_pdc_deposit()
        self.assertEqual(cheques[0].move_id.state, "posted")
        self.assertEqual(cheques[0].deposited_on, self.today)
        self.assertEqual(invoice.amount_residual, 0.0)
        self.assertEqual(self._ledger(lease), 0.0)

    def test_a_cheque_is_posted_where_the_accounting_app_is_installed_too(self):
        """Production runs Enterprise, and CI cannot. With its Accounting app a
        payment gets no outstanding account, and Odoo then posts it with no
        entry at all - which is how every cheque there came to have none."""
        with patch.object(type(self.env["account.move"]), "_get_invoice_in_payment_state", lambda self: "in_payment"):
            lease, cheques = self._running()
            self.assertFalse(cheques.outstanding_account_id, "the condition this test exists for")
            invoice = self._rent_invoices(lease)[0]
            invoice.action_post()
            cheques[0].action_pdc_deposit()
            self.assertEqual(cheques[0].move_id.state, "posted")
            self.assertEqual(invoice.amount_residual, 0.0)
            confirm_by_bank(cheques[0])
            self.assertEqual(cheques[0].pdc_state, "cleared")
            invoice = self._rent_invoices(lease)[1]
            invoice.action_post()
            cheques[1].action_pdc_deposit()
            cheques[1].action_pdc_bounce()
            self.assertEqual(invoice.amount_residual, 25000.0)

    def test_a_cheque_banked_before_the_invoice_is_posted_settles_it_on_posting(self):
        lease, cheques = self._running()
        cheques[0].action_pdc_deposit()
        invoice = self._rent_invoices(lease)[0]
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 0.0)

    def test_a_deposited_cheque_does_not_clear_until_the_bank_says_so(self):
        """BR-118. "Cleared" was a button and nothing else."""
        lease, cheques = self._running()
        self._rent_invoices(lease)[0].action_post()
        cheques[0].action_pdc_deposit()
        with self.assertRaisesRegex(UserError, "bank statement"):
            cheques[0].action_pdc_clear()
        self.assertEqual(cheques[0].pdc_state, "deposited")

    def test_matching_the_bank_statement_clears_the_cheque(self):
        _lease, cheques = self._running()
        cheques[0].action_pdc_deposit()
        confirm_by_bank(cheques[0])
        self.assertEqual(cheques[0].pdc_state, "cleared")

    def test_a_returned_cheque_reopens_the_debt_and_keeps_the_deposit_on_record(self):
        """BR-117. A reversal, so the day it was banked still shows it."""
        lease, cheques = self._running()
        invoice = self._rent_invoices(lease)[0]
        invoice.action_post()
        cheques[0].action_pdc_deposit()
        entry = cheques[0].move_id
        cheques[0].action_pdc_bounce()
        self.assertEqual(cheques[0].pdc_state, "bounced")
        self.assertEqual(invoice.amount_residual, 25000.0)
        self.assertEqual(self._ledger(lease), 25000.0)
        self.assertEqual(entry.state, "posted")
        self.assertEqual(len(entry.reversal_move_ids), 1)
        self.assertEqual(sum((entry | entry.reversal_move_ids).line_ids.mapped("balance")), 0.0)
        self.assertNotIn(cheques[0].state, ("paid", "reconciled"))

    def test_a_replacement_cheque_settles_the_instalment_the_first_one_missed(self):
        lease, cheques = self._running()
        invoice = self._rent_invoices(lease)[0]
        invoice.action_post()
        cheques[0].action_pdc_deposit()
        cheques[0].action_pdc_bounce()
        good = cheques[0].copy(
            {"cheque_no": "777001", "lease_id": lease.id, "maturity_date": self.today, "pdc_state": "held"}
        )
        cheques[0].action_link_replacement(good)
        good.action_pdc_deposit()
        self.assertEqual(invoice.amount_residual, 0.0)
        self.assertEqual(self._ledger(lease), 0.0)

    def test_a_cheque_that_arrives_after_the_invoices_still_finds_its_own(self):
        """A tenancy can start short of cheques under an approved exception."""
        lease = self._lease()
        lease._activate_as_loaded()
        lease._raise_invoices()
        second = self._rent_invoices(lease)[1]
        second.action_post()
        self.assertFalse(second.c2p_instrument_id)
        journal = lease._cheque_journal()
        cheque = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.tenant.id,
                "amount": 25000.0,
                "journal_id": journal.id,
                "lease_id": lease.id,
                "cheque_no": "778001",
                "maturity_date": second.c2p_instalment_date + timedelta(days=3),
                "pdc_state": "held",
            }
        )
        cheque.action_pdc_deposit()
        self.assertEqual(second.c2p_instrument_id, cheque)
        self.assertEqual(second.amount_residual, 0.0)

    def test_a_cheque_loaded_already_deposited_can_be_confirmed_by_hand(self):
        """Its receipt is in the opening balances. Held to a statement match it
        could never have, it would have stayed Deposited for good."""
        lease = self._lease()
        cheque = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.tenant.id,
                "amount": 25000.0,
                "journal_id": lease._cheque_journal().id,
                "lease_id": lease.id,
                "cheque_no": "779001",
                "pdc_state": "deposited",
            }
        )
        cheque.action_pdc_clear()
        self.assertEqual(cheque.pdc_state, "cleared")
        self.assertFalse(cheque.move_id)

    def test_a_landlord_s_cheque_never_reaches_our_ledger(self):
        """BR-116: held and banked for somebody else."""
        managed = self._make_building("MNB", operating_model="owner_management")
        _lease, cheques = self._running(building=managed)
        cheques[0].action_pdc_deposit()
        self.assertFalse(cheques[0].move_id)
        cheques[0].action_pdc_bounce()
        self.assertFalse(cheques[0].move_id)

    def test_a_tenancy_s_cheques_open_in_the_list_that_can_bank_them(self):
        lease, _cheques = self._running()
        action = lease.action_view_pdcs()
        arch = self.env["account.payment"].get_views(action["views"])["views"]["list"]["arch"]
        for button in ("action_pdc_deposit", "action_pdc_bounce"):
            self.assertIn(button, arch)

    def test_odoo_s_own_buttons_cannot_move_a_tenant_s_cheque(self):
        _lease, cheques = self._running()
        for button in ("action_post", "action_cancel"):
            with self.assertRaisesRegex(UserError, "register"):
                getattr(cheques[0], button)()
        cheques[0].action_pdc_deposit()
        with self.assertRaisesRegex(UserError, "register"):
            cheques[0].action_draft()
        for button in ("button_draft", "button_cancel"):
            with self.assertRaisesRegex(UserError, "register"):
                getattr(cheques[0].move_id, button)()

    def test_a_cheque_handed_over_cannot_be_deleted(self):
        lease = self._lease()
        cheques = self._give_cheques(lease)
        with self.assertRaises(UserError):
            cheques[0].unlink()

    def test_an_ordinary_payment_is_untouched(self):
        journal = self._lease()._cheque_journal()
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "partner_type": "customer",
                "payment_type": "inbound",
                "amount": 100.0,
                "journal_id": journal.id,
            }
        )
        payment.action_post()
        payment.action_draft()
        payment.unlink()


@tagged("post_install", "-at_install")
class TestDepositsAreOwedBack(TenantMoneyCase):
    def test_the_deposit_is_a_liability_and_carries_no_vat(self):
        """The account is the Security Deposit product's, which is where Odoo
        keeps it for any charge. The tax is not: a deposit is not a supply,
        and Odoo puts the company's default sales tax on a product it
        creates, so one is put there for this to prove anything."""
        tax = self.env.company.account_sale_tax_id
        self.assertTrue(tax, "the condition this test exists for")
        deposit_product(self.env).taxes_id = tax
        account = deposit_account(self.env)
        lease, _cheques = self._running(security_deposit=5000.0)
        deposit = lease.invoice_ids.filtered("c2p_is_deposit")
        self.assertEqual(deposit.state, "draft")
        self.assertEqual(deposit.invoice_line_ids.product_id, deposit_product(self.env))
        self.assertEqual(deposit.invoice_line_ids.account_id, account)
        self.assertEqual(deposit.amount_total, 5000.0)
        self.assertFalse(deposit.invoice_line_ids.tax_ids)

    def test_an_agreed_deposit_is_not_held_until_the_tenant_pays_it(self):
        deposit_account(self.env)
        lease, _cheques = self._running(security_deposit=5000.0)
        deposit = lease.invoice_ids.filtered("c2p_is_deposit")
        deposit.action_post()
        self.assertEqual(lease.deposit_received, 0.0)
        pay_invoice(deposit)
        self.assertEqual(lease.deposit_received, 5000.0)

    def test_a_deposit_invoice_cancelled_by_a_credit_note_holds_nothing(self):
        """Its balance is nil exactly as if it had been paid, so a figure read
        off the balance alone reported money that never came in."""
        deposit_account(self.env)
        lease, _cheques = self._running(security_deposit=5000.0)
        deposit = lease.invoice_ids.filtered("c2p_is_deposit")
        deposit.action_post()
        credit = deposit._reverse_moves(cancel=True)
        self.assertEqual(deposit.amount_residual, 0.0)
        self.assertEqual(credit.c2p_lease_id, lease)
        self.assertEqual(lease.deposit_received, 0.0)

    def test_a_deposit_taken_before_go_live_counts_from_its_opening_entry(self):
        account = deposit_account(self.env)
        lease = self._lease(security_deposit=5000.0)
        lease._activate_as_loaded()
        equity = self.env["account.account"].create(
            {"name": "Opening Balances (test)", "code": "399901", "account_type": "equity"}
        )
        self.env["account.move"].create(
            {
                "move_type": "entry",
                "c2p_lease_id": lease.id,
                "c2p_is_deposit": True,
                "line_ids": [
                    (0, 0, {"account_id": equity.id, "debit": 5000.0, "partner_id": self.tenant.id}),
                    (0, 0, {"account_id": account.id, "credit": 5000.0, "partner_id": self.tenant.id}),
                ],
            }
        ).action_post()
        self.assertEqual(lease.deposit_received, 5000.0)

    def test_terminating_a_tenancy_releases_its_deposit(self):
        """No move-out case can be opened on it afterwards."""
        lease = self._lease(security_deposit=5000.0)
        lease._activate_as_loaded()
        receive_deposit(lease)
        self.env["c2p.lease.terminate"].create(
            {"lease_id": lease.id, "date_termination": self.today + timedelta(days=30)}
        ).action_terminate()
        release = lease.invoice_ids.filtered(lambda m: m.move_type == "out_refund")
        self.assertEqual((release.state, release.amount_total), ("draft", 5000.0))

    def test_with_no_account_on_the_product_the_deposit_is_reported_and_not_misposted(self):
        """Left to Odoo, a product without an income account posts to its
        category's, and the deposit would be reported as revenue."""
        deposit_product(self.env).with_company(self.env.company).property_account_income_id = False
        lease, _cheques = self._running(security_deposit=5000.0)
        self.assertFalse(lease.invoice_ids.filtered("c2p_is_deposit"))
        self.assertIn("Security Deposit product", " ".join(lease.message_ids.mapped("body")))

    def test_an_income_account_on_the_product_counts_as_no_account(self):
        """BRD 6.1: never income. The product form will take any account, so
        the kind of account is checked where the deposit is invoiced."""
        income = self.env["account.account"].create(
            {"name": "Deposits (wrongly income)", "code": "499901", "account_type": "income"}
        )
        deposit_product(self.env).with_company(self.env.company).property_account_income_id = income
        lease, _cheques = self._running(security_deposit=5000.0)
        self.assertFalse(lease.invoice_ids.filtered("c2p_is_deposit"))
        self.assertIn("liability account", " ".join(lease.message_ids.mapped("body")))

    def test_a_deposit_invoiced_to_any_account_the_guard_allows_is_one_the_tenancy_counts(self):
        """Two readings of "a liability" sit in the model: the kinds of account
        a new deposit may be invoiced to, and the lines counted as the deposit
        held. The first has to stay inside the second, or a deposit could be
        invoiced, paid, and never appear on its tenancy. Walks every kind the
        guard allows."""
        product = deposit_product(self.env).with_company(self.env.company)
        for number, kind in enumerate(DEPOSIT_ACCOUNT_TYPES):
            with self.subTest(kind=kind):
                product.property_account_income_id = self.env["account.account"].create(
                    {"name": f"Deposits ({kind})", "code": f"23995{number}", "account_type": kind}
                )
                lease = self._lease(security_deposit=5000.0)
                lease._activate_as_loaded()
                pay_invoice(lease._raise_deposit_invoice())
                self.assertEqual(lease.deposit_received, 5000.0)

    def test_a_deposit_is_released_from_the_account_it_sits_in(self):
        """The product can be pointed at another account after a deposit was
        taken. Released from the new one, the old would hold the money for ever."""
        held_in = deposit_account(self.env)
        lease = self._lease(security_deposit=5000.0)
        lease._activate_as_loaded()
        receive_deposit(lease)
        elsewhere = self.env["account.account"].create(
            {"name": "Tenant Deposits (new)", "code": "239902", "account_type": "liability_current"}
        )
        deposit_product(self.env).with_company(self.env.company).property_account_income_id = elsewhere
        release = lease._release_deposit()
        self.assertEqual(release.invoice_line_ids.account_id, held_in)

    def test_a_deposit_held_in_two_accounts_is_released_from_both(self):
        """A renewal's increase is invoiced where the product points on that
        day. The first deposit is still where it was taken."""
        first_account = deposit_account(self.env)
        first = self._lease(security_deposit=5000.0)
        first._activate_as_loaded()
        receive_deposit(first)
        second_account = self.env["account.account"].create(
            {"name": "Tenant Deposits (new)", "code": "239902", "account_type": "liability_current"}
        )
        deposit_product(self.env).with_company(self.env.company).property_account_income_id = second_account
        renewal = first.copy(
            {
                "renewed_from_id": first.id,
                "date_start": first.date_end + timedelta(days=1),
                "date_end": first.date_end + timedelta(days=365),
                "security_deposit": 6000.0,
            }
        )
        pay_invoice(renewal._raise_deposit_invoice())
        self.assertEqual(renewal.deposit_received, 6000.0)
        release = renewal._release_deposit()
        self.assertEqual(
            {line.account_id: line.price_unit for line in release.invoice_line_ids},
            {first_account: 5000.0, second_account: 1000.0},
        )

    def test_a_renewal_carries_the_deposit_and_bills_only_the_increase(self):
        first = self._lease(security_deposit=5000.0)
        first._activate_as_loaded()
        receive_deposit(first)
        renewal = first.copy(
            {
                "renewed_from_id": first.id,
                "date_start": first.date_end + timedelta(days=1),
                "date_end": first.date_end + timedelta(days=365),
                "security_deposit": 6000.0,
            }
        )
        self.assertEqual(renewal.deposit_received, 5000.0)
        self.assertEqual(renewal._raise_deposit_invoice().amount_total, 1000.0)

    def test_releasing_the_deposit_settles_arrears_and_leaves_the_refund_due(self):
        lease = self._lease(security_deposit=5000.0)
        lease._activate_as_loaded()
        receive_deposit(lease)
        release = lease._release_deposit()
        self.assertEqual(release.state, "draft")
        release.action_post()
        self.assertEqual(lease.deposit_received, 0.0)
        self.assertEqual(self._ledger(lease), -5000.0, "The company now owes the tenant.")
        self.assertFalse(lease._release_deposit())


@tagged("post_install", "-at_install")
class TestWhatTheTenantOwes(TenantMoneyCase):
    def _invoice(self, amount, date=None, lease=None):
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.tenant.id,
                "invoice_date": date or self.today,
                "c2p_lease_id": lease.id if lease else False,
                "invoice_line_ids": [(0, 0, {"name": "Charge", "quantity": 1, "price_unit": amount, "tax_ids": []})],
            }
        )
        invoice.action_post()
        return invoice

    def _loaded(self, **kw):
        lease = self._lease(**kw)
        lease._activate_as_loaded()
        return lease

    def test_an_unpaid_invoice_raised_directly_is_owed(self):
        """The live defect: a move-out showing 0.00 for a tenant with an unpaid
        posted invoice, because it had no sales order."""
        lease = self._loaded()
        self._invoice(30000.0)
        self.assertEqual(lease._posted_outstanding(lease.date_end), 30000.0)

    def test_another_tenancy_s_arrears_are_not_charged_here(self):
        lease, other = self._loaded(), self._loaded()
        self._invoice(1000.0, lease=other)
        self.assertEqual(lease._posted_outstanding(lease.date_end), 0.0)
        self.assertEqual(other._posted_outstanding(other.date_end), 1000.0)

    def test_rent_for_after_the_tenant_leaves_is_not_owed(self):
        lease = self._loaded()
        self._invoice(1000.0, lease=lease)
        self._invoice(2000.0, date=self.today + timedelta(days=90), lease=lease)
        self.assertEqual(lease._posted_outstanding(self.today + timedelta(days=30)), 1000.0)

    def test_an_unpaid_deposit_is_not_counted_as_arrears(self):
        deposit_account(self.env)
        lease = self._loaded(security_deposit=5000.0)
        lease._raise_deposit_invoice().action_post()
        self.assertEqual(lease._posted_outstanding(lease.date_end), 0.0)

    def test_a_returned_cheque_is_owed_again(self):
        lease, cheques = self._running()
        self._rent_invoices(lease)[0].action_post()
        cheques[0].action_pdc_deposit()
        self.assertEqual(lease._posted_outstanding(lease.date_end), 0.0)
        cheques[0].action_pdc_bounce()
        self.assertEqual(lease._posted_outstanding(lease.date_end), 25000.0)
