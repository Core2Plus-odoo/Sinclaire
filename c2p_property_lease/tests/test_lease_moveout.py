"""BR-108, BR-096, BR-107: moving a tenant out, from the request to the refund.

The sequence under test is section 3 of the to-be workflows paper: Accounts
calculates, the Leasing Manager approves the inspection, Maintenance inspects,
Accounts settles, Management approves, and the case closes only when every
check is done. The unit cannot be re-let while it is open.

Most of these are refusals. A move-out is where a deposit leaves the company,
so the controls are the point, and only a negative test notices a control that
has gone (CLAUDE.md).
"""

from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import complete_tenant_file
from .common import receive_deposit


@tagged("post_install", "-at_install")
class TestMoveout(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "Move-out Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Move-out Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Move-out Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Move-out Tower",
                "code": "MOV",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Move-out Tower", "plan_id": plan.id})
                .id,
            }
        )
        # Two managers, so one can approve what the other prepared, and an
        # agent who can do the work but approve nothing.
        cls.accounts = new_test_user(
            cls.env, login="c2p_mo_accounts", groups="c2p_property_lease.group_property_manager", name="MO Accounts"
        )
        cls.approver = new_test_user(
            cls.env, login="c2p_mo_approver", groups="c2p_property_lease.group_property_manager", name="MO Approver"
        )
        cls.agent = new_test_user(
            cls.env, login="c2p_mo_agent", groups="c2p_property_lease.group_property_user", name="MO Agent"
        )

    def _lease(self, name, **kw):
        unit = self.env["c2p.unit"].create(
            {
                "name": name,
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2300001",
            }
        )
        unit.sudo().action_release()
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": unit.id,
            "date_start": "2026-01-01",
            "date_end": "2026-12-31",
            "annual_rent": 100000.0,
            "security_deposit": 5000.0,
            "cheque_count": "4",
        }
        vals.update(kw)
        lease = self.env["c2p.lease"].create(vals)
        lease._activate_as_loaded()
        return lease

    def _request(self, lease, **kw):
        vals = {"lease_id": lease.id, "move_out_date": "2026-10-31", "request_channel": "email"}
        vals.update(kw)
        complete_tenant_file(lease, "tenant_move_out")
        return self.env["c2p.lease.moveout"].with_user(self.agent).create(vals)

    def _to_inspected(self, case, charges=0.0):
        case.with_user(self.accounts).action_calculate_dues()
        case.with_user(self.approver).action_approve_inspection()
        if charges:
            case.with_user(self.agent).write({"maintenance_charges": charges, "inspection_notes": "Wall damage"})
        case.with_user(self.agent).action_record_inspection()
        return case

    def _to_approved(self, case, charges=0.0):
        self._to_inspected(case, charges)
        case.with_user(self.accounts).action_propose_settlement()
        case.with_user(self.approver).action_approve_settlement()
        return case

    def _tick_everything(self, case):
        case.write(
            {
                "keys_returned": True,
                "dewa_clearance": True,
                "accounting_posted": True,
                "refund_settled": True,
                "tenant_acknowledged": True,
            }
        )

    # ------------------------------------------------------------- request
    def test_a_request_puts_the_tenancy_under_notice(self):
        """The tenant is still in the unit, but leaving: Under Notice on both
        the lease and the unit, so the unit is not offered as available."""
        lease = self._lease("MOV-101")
        case = self._request(lease)
        self.assertEqual(case.state, "requested")
        self.assertEqual(lease.state, "notice")
        self.assertEqual(lease.unit_id.state, "notice")

    def test_only_a_running_tenancy_can_be_moved_out(self):
        lease = self._lease("MOV-102")
        lease._set_state("expired")
        with self.assertRaises(UserError):
            self._request(lease)

    def test_one_move_out_at_a_time(self):
        lease = self._lease("MOV-103")
        self._request(lease)
        with self.assertRaises(ValidationError):
            self._request(lease)

    def test_a_case_cannot_be_created_already_approved(self):
        """create() is a door too: a case born at Settlement Approved would
        skip both decisions."""
        lease = self._lease("MOV-104")
        with self.assertRaises(UserError):
            self._request(lease, state="settlement_approved")

    # ---------------------------------------------------------------- dues
    def test_dues_are_read_from_posted_invoices_up_to_the_move_out_date(self):
        """BR-107: from posted records, as of a stated date. An instalment
        invoiced for after the tenant leaves is not owed."""
        lease = self._lease("MOV-105")
        journal = self.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", self.env.company.id)], limit=1
        )
        if not journal:
            self.skipTest("no sales journal")
        product = self.env["product.product"].create(
            {"name": "MO Rent", "type": "service", "invoice_policy": "order", "list_price": 25000.0}
        )
        owed = self._invoice(lease, product, "2026-10-01")
        self._invoice(lease, product, "2026-11-15")
        case = self._request(lease)
        case.with_user(self.accounts).action_calculate_dues()
        self.assertAlmostEqual(case.outstanding_rent, owed.amount_residual, places=2)
        self.assertGreater(case.outstanding_rent, 0.0)

    def _invoice(self, lease, product, date):
        order = self.env["sale.order"].create(
            {
                "partner_id": lease.tenant_id.id,
                "c2p_lease_id": lease.id,
                "order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": 1})],
            }
        )
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.invoice_date = date
        invoice.action_post()
        return invoice

    def test_a_penalty_needs_its_reason(self):
        lease = self._lease("MOV-106")
        case = self._request(lease)
        with self.assertRaises(ValidationError):
            case.write({"penalty_amount": 2000.0})

    def test_maintenance_charges_need_inspection_notes(self):
        lease = self._lease("MOV-107")
        case = self._request(lease)
        with self.assertRaises(ValidationError):
            case.write({"maintenance_charges": 800.0})

    # ---------------------------------------------------------- approvals
    def test_whoever_calculated_the_dues_cannot_approve_the_inspection(self):
        """BRD §8.4: no self-approval. Both users are managers, so only the
        self-approval rule stands between them and the gate."""
        lease = self._lease("MOV-108")
        case = self._request(lease)
        case.with_user(self.accounts).action_calculate_dues()
        with self.assertRaises(UserError) as caught:
            case.with_user(self.accounts).action_approve_inspection()
        self.assertIn("cannot approve", str(caught.exception))

    def test_a_leasing_user_cannot_approve_the_inspection(self):
        lease = self._lease("MOV-109")
        case = self._request(lease)
        case.with_user(self.accounts).action_calculate_dues()
        with self.assertRaises(UserError):
            case.with_user(self.agent).action_approve_inspection()

    def test_whoever_proposed_the_settlement_cannot_approve_it(self):
        """A refund is never self-approved (BRD §8.4)."""
        lease = self._lease("MOV-110")
        case = self._to_inspected(self._request(lease))
        case.with_user(self.approver).action_propose_settlement()
        with self.assertRaises(UserError) as caught:
            case.with_user(self.approver).action_approve_settlement()
        self.assertIn("cannot approve", str(caught.exception))

    def test_the_status_bar_cannot_skip_the_approvals(self):
        """The rule is on the transition, not the button (CLAUDE.md). An agent
        writing the state straight to Settlement Approved meets the approver
        check; a bare move to anything else meets the transition check."""
        lease = self._lease("MOV-111")
        case = self._to_inspected(self._request(lease))
        case.with_user(self.accounts).action_propose_settlement()
        with self.assertRaises(UserError):
            case.with_user(self.agent).write({"state": "settlement_approved"})
        with self.assertRaises(UserError):
            case.with_user(self.agent).write({"state": "done"})
        self.assertEqual(case.state, "settlement_proposed")

    def test_an_approval_cannot_be_written_out_of_order(self):
        """The approver check also requires the step before it, so a manager
        writing Settlement Approved onto a fresh request is refused."""
        lease = self._lease("MOV-112")
        case = self._request(lease)
        with self.assertRaises(UserError):
            case.with_user(self.approver).write({"state": "settlement_approved"})

    # --------------------------------------------------------- settlement
    def test_the_settlement_is_deposit_less_dues_penalty_and_charges(self):
        lease = self._lease("MOV-113")
        receive_deposit(lease)
        case = self._request(lease)
        case.write({"penalty_amount": 1000.0, "penalty_reason": "Short notice, clause 7"})
        self._to_inspected(case, charges=500.0)
        case.with_user(self.accounts).action_propose_settlement()
        self.assertEqual(case.deposit_held, 5000.0)
        self.assertAlmostEqual(case.settlement_amount, 5000.0 - 0.0 - 1000.0 - 500.0, places=2)

    def test_a_deposit_never_recorded_is_pointed_out_before_anyone_approves(self):
        """Settled silently at nil, the tenant would be refunded too little."""
        lease = self._lease("MOV-131")
        case = self._to_inspected(self._request(lease))
        case.with_user(self.accounts).action_propose_settlement()
        self.assertEqual(case.deposit_held, 0.0)
        self.assertIn("Resolve the difference", " ".join(case.message_ids.mapped("body")))

    def test_charges_above_the_deposit_leave_a_balance_due(self):
        lease = self._lease("MOV-114")
        receive_deposit(lease)
        case = self._to_inspected(self._request(lease), charges=7000.0)
        case.with_user(self.accounts).action_propose_settlement()
        self.assertAlmostEqual(case.settlement_amount, -2000.0, places=2)

    def test_approved_figures_cannot_change(self):
        """Approved at one amount and paid at another is what §8.4 is about."""
        lease = self._lease("MOV-115")
        case = self._to_approved(self._request(lease), charges=500.0)
        with self.assertRaises(UserError):
            case.write({"maintenance_charges": 50.0})
        with self.assertRaises(UserError):
            case.write({"settlement_amount": 5000.0})

    # ------------------------------------------------------------ closing
    def test_closing_names_every_open_check(self):
        lease = self._lease("MOV-116")
        case = self._to_approved(self._request(lease))
        with self.assertRaises(UserError) as caught:
            case.action_complete()
        message = str(caught.exception)
        for words in ("keys", "DEWA", "acknowledgement"):
            self.assertIn(words, message)

    def test_closing_waits_for_the_move_out_documents(self):
        """NS-016: ticks alone once closed a case with no paper behind them."""
        lease = self._lease("MOV-130")
        case = (
            self.env["c2p.lease.moveout"]
            .with_user(self.agent)
            .create({"lease_id": lease.id, "move_out_date": "2026-10-31", "request_channel": "email"})
        )
        self._to_approved(case)
        self._tick_everything(case)
        with self.assertRaisesRegex(UserError, "DEWA Clearance Certificate"):
            case.action_complete()
        complete_tenant_file(lease, "tenant_move_out")
        case.action_complete()
        self.assertEqual(case.state, "done")

    def test_with_the_hold_off_a_move_out_closes_and_names_the_papers_it_lacked(self):
        """NS-021. The papers stop being a blocker; they do not stop being a fact."""
        lease = self._lease("MOV-140")
        case = (
            self.env["c2p.lease.moveout"]
            .with_user(self.agent)
            .create({"lease_id": lease.id, "move_out_date": "2026-10-31", "request_channel": "email"})
        )
        self._to_approved(case)
        self._tick_everything(case)
        self.env.company.c2p_documents_hold_steps = False
        self.assertFalse(case.completion_blockers)
        case.action_complete()
        self.assertEqual(case.state, "done")
        self.assertIn("DEWA Clearance Certificate", " ".join(case.message_ids.mapped("body")))

    def test_the_hold_switch_leaves_the_other_closing_checks_in_force(self):
        """Keys, clearance, posting, refund and acknowledgement are not
        documents on a checklist and are not what the switch is about."""
        lease = self._lease("MOV-141")
        case = self._to_approved(self._request(lease))
        self.env.company.c2p_documents_hold_steps = False
        with self.assertRaisesRegex(UserError, "keys"):
            case.action_complete()

    def test_closing_early_terminates_the_tenancy_and_vacates_the_unit(self):
        lease = self._lease("MOV-117")
        case = self._to_approved(self._request(lease))
        self._tick_everything(case)
        case.action_complete()
        self.assertEqual(case.state, "done")
        self.assertEqual(lease.state, "terminated")
        self.assertEqual(str(lease.date_end), "2026-10-31")
        self.assertEqual(lease.unit_id.state, "vacant")
        self.assertFalse(lease.unit_id.current_lease_id)

    def test_leaving_on_the_end_date_expires_the_tenancy(self):
        lease = self._lease("MOV-118")
        case = self._to_approved(self._request(lease, move_out_date="2026-12-31"))
        self._tick_everything(case)
        case.action_complete()
        self.assertEqual(lease.state, "expired")

    def test_a_cheque_for_after_the_move_out_blocks_closing(self):
        """A cheque still held for rent after the tenant has gone must be
        returned first, or depositing it later takes money that is not owed."""
        lease = self._lease("MOV-119")
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1
        )
        if not journal or not journal.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method")
        self.env["account.payment"].create(
            {
                "partner_id": lease.tenant_id.id,
                "partner_type": "customer",
                "payment_type": "inbound",
                "amount": 25000.0,
                "date": "2026-11-30",
                "journal_id": journal.id,
                "payment_method_line_id": journal.inbound_payment_method_line_ids[0].id,
                "lease_id": lease.id,
                "cheque_no": "990001",
                "cheque_bank": "Test Bank",
                "maturity_date": "2026-11-30",
                "pdc_state": "held",
            }
        )
        case = self._to_approved(self._request(lease))
        self._tick_everything(case)
        case.invalidate_recordset()
        with self.assertRaises(UserError) as caught:
            case.action_complete()
        self.assertIn("cheque", str(caught.exception))

    # --------------------------------------------------------- the unit
    def test_the_unit_cannot_be_re_let_while_a_move_out_is_open(self):
        """BR-108. The nightly expiry can vacate the unit before the case is
        settled; the turnaround to Available must still wait for it."""
        lease = self._lease("MOV-120")
        case = self._request(lease)
        unit = lease.unit_id
        unit._set_state("vacant", current_lease_id=False)
        with self.assertRaises(UserError) as caught:
            unit.action_turnaround_complete()
        self.assertIn("still open", str(caught.exception))
        self.assertEqual(case.state, "requested")

    def test_the_unit_can_be_re_let_once_the_move_out_closes(self):
        lease = self._lease("MOV-121")
        case = self._to_approved(self._request(lease))
        self._tick_everything(case)
        case.action_complete()
        lease.unit_id.action_turnaround_complete()
        self.assertEqual(lease.unit_id.state, "available")

    # --------------------------------------------------------- withdrawal
    def test_a_withdrawn_move_out_puts_the_tenancy_back(self):
        """Under Notice -> Active is a withdrawn notice, not an activation, so
        BR-075's cheque gate does not refuse it - this lease has no cheques."""
        lease = self._lease("MOV-122")
        case = self._request(lease)
        case.action_cancel()
        self.assertEqual(case.state, "cancelled")
        self.assertEqual(lease.state, "active")
        self.assertEqual(lease.unit_id.state, "occupied")

    def test_an_approved_settlement_cannot_be_withdrawn(self):
        lease = self._lease("MOV-123")
        case = self._to_approved(self._request(lease))
        with self.assertRaises(UserError):
            case.action_cancel()
