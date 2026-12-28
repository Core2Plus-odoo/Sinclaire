from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval

from .common import confirm_by_bank


@tagged("post_install", "-at_install")
class TestHeadLease(TransactionCase):
    """Under underwriting, vacancy is our cost. These assert the numbers that
    say whether a building earns its keep."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "HL Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "HL Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Underwritten Tower",
                "code": "UWT",
                "owner_id": cls.landlord.id,
                # BR-027 refuses to activate a head lease over a building with
                # no municipality reference.
                "plot_no": "UWT-PLOT-411",
                "municipality_no": "661-UWT",
                # BR-018 refuses release without an analytic account.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Underwritten Tower", "plan_id": plan.id})
                .id,
            }
        )
        # Two units at 100k market rent each: potential rent 200k.
        cls.unit_a, cls.unit_b = [
            cls.env["c2p.unit"].create(
                {
                    "name": f"UWT-10{i}",
                    "building_id": cls.building.id,
                    "unit_type": "2br",
                    "market_rent": 100000.0,
                    "area_sqft": 1200,
                    "floor": "1",
                    "dewa_no": f"230000{i}",
                }
            )
            for i in (1, 2)
        ]
        # BR-018: released so they are lettable, as these tests assume.
        for unit in (cls.unit_a, cls.unit_b):
            unit.sudo().action_release()

    def _head_lease(self, amount=140000.0, **kw):
        """A head lease these tests can activate.

        BR-027 refuses activation until the agreement is evidenced, so the
        fixture now carries the terms a signed agreement would. It used to
        create a commitment to pay a landlord for a year with no agreement
        reference, no signature date, no insurance and nowhere to send the
        money - which the gate exists to prevent, and which these tests were
        quietly relying on being possible.
        """
        bank = self.env["res.partner.bank"].search([("partner_id", "=", self.landlord.id)], limit=1) or self.env[
            "res.partner.bank"
        ].create({"account_number": "AE070331000000000111", "partner_id": self.landlord.id})
        vals = {
            "building_id": self.building.id,
            "landlord_id": self.landlord.id,
            "date_start": "2026-01-01",
            "date_end": "2026-12-31",
            "annual_amount": amount,
            "cheque_count": "4",
            "agreement_ref": "HLA-UWT-2026",
            "date_signed": "2025-12-10",
            "landlord_bank_id": bank.id,
            "insurance_expiry": "2027-06-30",
            "sublease_permitted": True,
            "contracting_party": "manager",
            "collection_party": "manager",
        }
        vals.update(kw)
        lease = self.env["c2p.head.lease"].create(vals)
        lease.action_activate()
        return lease

    def _let(self, unit, rent):
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": rent,
                "cheque_count": "4",
            }
        )
        # These tests are about what a let unit does to the building's coverage
        # and margin, so what they need is a running tenancy. The load path
        # gives them one; BR-075 refuses the leasing path without cheques, and
        # registering four of them here would test nothing extra.
        lease._activate_as_loaded()
        return lease

    def test_a_bank_account_created_from_the_head_lease_is_the_landlords(self):
        """Found on production, 24 December 2026: creating the landlord's
        account from this form failed with "Missing required field 'Partner'".
        Odoo 20's bank account form shows no Partner box outside developer
        mode and takes the holder from `default_partner_id`, so the field has
        to hand the landlord over. Asserted on the view the user is served,
        and then on what Odoo does with that context."""
        arch = etree.fromstring(self.env["c2p.head.lease"].get_view(view_type="form")["arch"])
        field = arch.xpath("//field[@name='landlord_bank_id']")[0]
        context = safe_eval(field.get("context") or "{}", {"landlord_id": self.landlord.id})
        self.assertEqual(context.get("default_partner_id"), self.landlord.id)
        Bank = self.env["res.partner.bank"].with_context(**context)
        account = Bank.create({"account_number": "AE460331000000000222"})
        self.assertEqual(account.partner_id, self.landlord)

    def test_instalment_splits_the_annual_amount(self):
        self.assertEqual(self._head_lease().instalment_amount, 35000.0)

    def test_breakeven_occupancy_is_cost_over_market_rent(self):
        """140k owed against 200k of market rent means 70% of the building must
        be let before we make a penny."""
        head = self._head_lease()
        self.assertAlmostEqual(head.breakeven_occupancy, 70.0, places=4)

    def test_a_building_below_break_even_shows_negative_margin(self):
        head = self._head_lease()
        self._let(self.unit_a, 100000.0)  # one of two units let
        self.building.invalidate_recordset()
        head.invalidate_recordset()
        self.assertEqual(head.contracted_rent, 100000.0)
        self.assertEqual(head.gross_margin, -40000.0)
        self.assertLess(head.coverage_ratio, 1.0)

    def test_full_occupancy_covers_the_head_lease(self):
        head = self._head_lease()
        self._let(self.unit_a, 100000.0)
        self._let(self.unit_b, 100000.0)
        self.building.invalidate_recordset()
        head.invalidate_recordset()
        self.assertEqual(head.gross_margin, 60000.0)
        self.assertGreater(head.coverage_ratio, 1.0)

    def test_a_building_cannot_be_underwritten_twice_over(self):
        self._head_lease()
        with self.assertRaises(ValidationError):
            self._head_lease()

    def test_head_lease_must_end_after_it_starts(self):
        with self.assertRaises(ValidationError):
            self._head_lease(date_start="2026-12-31", date_end="2026-01-01")

    def test_expiry_cron_closes_finished_agreements(self):
        head = self._head_lease(date_start="2020-01-01", date_end="2020-12-31")
        self.env["c2p.head.lease"]._cron_expire_head_leases()
        self.assertEqual(head.state, "expired")

    def test_building_reports_its_active_head_lease(self):
        head = self._head_lease()
        self.building.invalidate_recordset()
        self.assertEqual(self.building.head_lease_id, head)
        self.assertEqual(self.building.head_lease_cost, 140000.0)

    def _list_arch(self, view):
        return etree.fromstring(self.env["account.payment"].get_view(view.id, "list")["arch"])

    def test_the_landlord_cheque_list_calls_the_party_the_landlord(self):
        """Landlord Cheques on a head lease opened the tenant register, which
        heads the party "Tenant" and carries the unit, who signed the cheque
        and whose funds it is. A cheque we drew to a landlord has none of
        those (walk-through of 2026-12-24)."""
        head = self._head_lease()
        action = head.action_view_cheques()
        # Read from the action, as the screen is: whichever list it opens.
        list_ids = [view_id for view_id, mode in action["views"] if mode == "list"]
        arch = self._list_arch(self.env["ir.ui.view"].browse(list_ids))
        self.assertEqual(arch.xpath("//field[@name='partner_id']")[0].get("string"), "Landlord")
        self.assertTrue(arch.xpath("//field[@name='head_lease_id']"))
        for tenant_only in ("unit_id", "building_id", "drawer_partner_id", "is_third_party", "is_owner_funds"):
            with self.subTest(column=tenant_only):
                self.assertFalse(arch.xpath(f"//field[@name='{tenant_only}']"))
        self.assertEqual(list_ids, [self.env.ref("c2p_property_lease.view_landlord_cheque_list").id])

    def test_the_landlord_list_keeps_the_registers_own_buttons(self):
        """Inherited, not copied. A second set of row buttons would be a
        second copy of the transition table, and the test that checks the
        buttons against the table reads only the views it knows."""

        def buttons(xmlid):
            arch = self._list_arch(self.env.ref(xmlid))
            return [(button.get("name"), button.get("invisible")) for button in arch.xpath("//button")]

        register = buttons("c2p_property_lease.view_pdc_list")
        self.assertTrue(register, "the register has lost its buttons, so this compares nothing")
        self.assertEqual(buttons("c2p_property_lease.view_landlord_cheque_list"), register)

    def test_the_landlord_cheques_menu_opens_the_same_list(self):
        action = self.env.ref("c2p_property_lease.action_landlord_cheques")
        landlord_list = self.env.ref("c2p_property_lease.view_landlord_cheque_list")
        self.assertEqual([view_id for view_id, mode in action.views if mode == "list"], [landlord_list.id])
        self.assertEqual(action.search_view_id, self.env.ref("c2p_property_lease.view_landlord_cheque_search"))

    def test_neither_landlord_view_is_the_default_for_a_payment(self):
        """They are bound to their actions by name. Ranked with the rest they
        could become the list or the search Odoo picks for any payment opened
        without one, which is every payment screen in Accounting."""
        for xmlid in ("view_landlord_cheque_list", "view_landlord_cheque_search"):
            view = self.env.ref(f"c2p_property_lease.{xmlid}")
            default = self.env["ir.ui.view"].default_view("account.payment", view.type)
            self.assertNotEqual(default, view.id, xmlid)

    def _landlord_cheque(self, head, cheque_no):
        """A cheque this company issued to the landlord under the head lease."""
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1
        )
        if not journal or not journal.outbound_payment_method_line_ids:
            self.skipTest("no bank journal with an outbound payment method")
        return self.env["account.payment"].create(
            {
                "partner_id": self.landlord.id,
                "partner_type": "supplier",
                "payment_type": "outbound",
                "amount": head.instalment_amount,
                "journal_id": journal.id,
                "payment_method_line_id": journal.outbound_payment_method_line_ids[0].id,
                "head_lease_id": head.id,
                "cheque_no": cheque_no,
            }
        )

    def _listed_by(self, xmlid):
        """What a menu's screen lists before anybody filters it."""
        return self.env["account.payment"].search(safe_eval(self.env.ref(xmlid).domain))

    def test_a_landlords_cheque_is_on_the_landlords_list_and_not_the_tenants_register(self):
        """The regression (NS-028). Finance > Tenant Cheques listed every
        cheque that had a number. A cheque this company had issued to a
        landlord has one, so it was listed there too: the landlord under a
        column headed Tenant, and the tenants' Deposit button on its row."""
        payment = self._landlord_cheque(self._head_lease(), "400002")
        self.assertIn(payment, self._listed_by("c2p_property_lease.action_landlord_cheques"))
        self.assertNotIn(payment, self._listed_by("c2p_property_lease.action_pdc_register"))

    def test_landlord_cheques_are_flagged_as_outbound(self):
        head = self._head_lease()
        payment = self._landlord_cheque(head, "400001")
        self.assertTrue(payment.is_landlord_cheque)
        self.assertTrue(payment.is_pdc)
        head.invalidate_recordset()
        self.assertEqual(head.outstanding_amount, head.instalment_amount)
        # §3 clears only from Deposited: a cheque cannot clear without having
        # been presented. And since NS-019 one of our own clears the way a
        # tenant's does, when the bank statement shows it (BR-118).
        payment.action_pdc_deposit()
        confirm_by_bank(payment)
        head.invalidate_recordset()
        self.assertEqual(head.paid_amount, head.instalment_amount)
        self.assertEqual(head.outstanding_amount, 0.0)
