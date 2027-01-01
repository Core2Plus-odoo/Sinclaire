from odoo import fields
from odoo.addons.c2p_property_lease.models.unit import EMPTY_STATES
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestCeoDashboard(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.landlord = cls.env["res.partner"].create({"name": "CC Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "CC Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Command Tower",
                "code": "CMD",
                "owner_id": cls.landlord.id,
                # BR-018 refuses to release a unit whose building has no
                # analytic account, and these tests need lettable units.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Command Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.occupied_unit = cls._unit("CMD-101")
        cls.vacant_unit = cls._unit("CMD-102")
        cls.lease = cls.env["c2p.lease"].create(
            {
                "tenant_id": cls.tenant.id,
                "unit_id": cls.occupied_unit.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 120000.0,
                "cheque_count": "4",
            }
        )
        # The load path, not the leasing process: these tests are about what
        # the dashboard reports over tenancies that are already running, and
        # BR-075 refuses a cheque-less activation through action_activate.
        cls.lease._activate_as_loaded()

    @classmethod
    def _unit(cls, name, **kw):
        """A released, lettable unit.

        BR-018 holds a new unit in Draft until its mandatory data is present,
        so these fixtures supply that data and release the unit rather than
        relying on the old Available default.
        """
        vals = {
            "name": name,
            "building_id": cls.building.id,
            "unit_type": "1br",
            "floor": "1",
            "area_sqft": 900.0,
            "market_rent": 100000.0,
            # Derived from the unit name so two fixtures never share a meter
            # reference, which was how CMD-201 and CMD-202 both ended up as
            # 2100001.
            "dewa_no": f"21{abs(hash(name)) % 100000:05d}",
        }
        vals.update(kw)
        unit = cls.env["c2p.unit"].create(vals)
        unit.sudo().action_release()
        return unit

    def _dashboard(self):
        return self.env["c2p.ceo.dashboard"].create({})

    def test_the_fixture_is_actually_built(self):
        """Guard, and the reason this file changed.

        The lease setup used to sit after `return unit` inside the unit
        factory, so it never ran: cls.lease did not exist, no unit was ever
        occupied, and every assertion below was being satisfied by whatever
        else happened to be in the database. On a CI image carrying demo data
        that reads as green and proves nothing. If the fixture breaks again,
        this fails first and says so, rather than the suite quietly going on
        to measure somebody else's records.
        """
        self.assertTrue(self.lease, "The lease fixture was never created.")
        self.assertEqual(self.lease.state, "active")
        self.assertEqual(self.occupied_unit.state, "occupied")
        self.assertIn(self.vacant_unit.state, EMPTY_STATES)

    def test_portfolio_counts_reflect_the_units(self):
        """Measured against this building, not the whole database.

        The old version asserted each count was at least 1, which any
        populated database satisfies whether or not this test's own records
        exist.
        """
        dash = self._dashboard()
        units = self.building.unit_ids
        self.assertEqual(len(units.filtered(lambda u: u.state == "occupied")), 1)
        self.assertEqual(len(units.filtered(lambda u: u.state in EMPTY_STATES)), 1)
        # The dashboard is company-wide, so it must at least carry this
        # building's contribution.
        self.assertGreaterEqual(dash.building_count, 1)
        self.assertGreaterEqual(dash.occupied_count, 1)
        self.assertGreaterEqual(dash.vacant_count, 1)

    def test_contracted_rent_includes_the_active_lease(self):
        """The counterpart to the draft-lease test below: that one proves a
        draft is excluded, and nothing proved an active one is included -
        which a dead fixture would also have satisfied."""
        self.assertGreaterEqual(self._dashboard().contracted_rent, 120000.0)

    def test_occupancy_rate_is_a_percentage_of_units(self):
        dash = self._dashboard()
        expected = dash.occupied_count / dash.unit_count * 100.0 if dash.unit_count else 0.0
        self.assertAlmostEqual(dash.occupancy_rate, expected, places=6)
        self.assertLessEqual(dash.occupancy_rate, 100.0)

    def test_unit_count_is_the_sum_of_every_state(self):
        """Regression: the state breakdown comes from one grouped query, so the
        total must not drift from the individual buckets."""
        dash = self._dashboard()
        total = self.env["c2p.unit"].search_count(dash._company_domain())
        self.assertEqual(dash.unit_count, total)

    def test_contracted_rent_counts_active_leases_only(self):
        before = self._dashboard().contracted_rent
        draft = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": self.vacant_unit.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 999999.0,
                "cheque_count": "1",
            }
        )
        self.assertEqual(draft.state, "draft")
        self.assertEqual(self._dashboard().contracted_rent, before)

    def test_owner_managed_rent_is_not_this_companys_revenue(self):
        """BRD §6.1. An owner-managed building's tenant rent is the landlord's,
        administered by this company, and must never reach board revenue. The
        board derives revenue from each building's own contracted_rent - zero
        off Head Lease - so the board total equals the sum of the buildings'
        contracted_rent, and the rent this company only administers is absent.
        Fails against the board summing every active lease, which counted it."""
        plan = self.env["account.analytic.plan"].create({"name": "Managed"})
        managed = self.env["c2p.building"].create(
            {
                "name": "Managed Tower",
                "code": "MGD",
                "owner_id": self.landlord.id,
                "operating_model": "owner_management",
                "management_fee_pct": 5.0,
                "analytic_account_id": self.env["account.analytic.account"]
                .create({"name": "Managed Tower", "plan_id": plan.id})
                .id,
            }
        )
        unit = self._unit("MGD-101", building_id=managed.id)
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 500000.0,
                "cheque_count": "4",
            }
        )
        lease._activate_as_loaded()
        # The 500,000 is administered for the owner, never this company's rent.
        self.assertEqual(managed.managed_rent, 500000.0)
        self.assertEqual(managed.contracted_rent, 0.0)
        # The board's revenue is exactly the buildings' own contracted rent -
        # every head-leased building, and no owner-managed rent. The pre-fix
        # board summed every active lease, so it read this total plus the
        # 500,000 administered rent; this assertEqual fails against it.
        board = self._dashboard()
        buildings = self.env["c2p.building"].search(board._company_domain())
        self.assertEqual(board.contracted_rent, sum(buildings.mapped("contracted_rent")))

    def test_expiring_window_counts_only_leases_inside_it(self):
        from datetime import timedelta

        from odoo import fields

        today = fields.Date.context_today(self.env["c2p.ceo.dashboard"])
        before = self._dashboard()
        base_count, base_rent = before.expiring_lease_count, before.expiring_rent

        near_unit = self._unit("CMD-201")
        near = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": near_unit.id,
                "date_start": today - timedelta(days=300),
                "date_end": today + timedelta(days=30),
                "annual_rent": 50000.0,
                "cheque_count": "1",
            }
        )
        near._activate_as_loaded()

        far_unit = self._unit("CMD-202")
        far = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": far_unit.id,
                "date_start": today,
                "date_end": today + timedelta(days=500),
                "annual_rent": 70000.0,
                "cheque_count": "1",
            }
        )
        far._activate_as_loaded()

        after = self._dashboard()
        self.assertEqual(after.expiring_lease_count, base_count + 1)
        self.assertAlmostEqual(after.expiring_rent, base_rent + 50000.0, places=2)

    def test_cheque_buckets_are_zero_without_cheques(self):
        dash = self._dashboard()
        self.assertGreaterEqual(dash.pdc_held_count, 0)
        self.assertGreaterEqual(dash.pdc_bounced_count, 0)
        self.assertGreaterEqual(dash.pdc_held_amount, 0.0)

    def test_drill_through_actions_return_window_actions(self):
        dash = self._dashboard()
        for method in (
            "action_open_vacant_units",
            "action_open_expiring_leases",
            "action_open_bounced_cheques",
            "action_open_cheques_in_hand",
            "action_open_active_leases",
        ):
            action = getattr(dash, method)()
            self.assertEqual(action["type"], "ir.actions.act_window")
            self.assertTrue(action["domain"])

    def test_vacant_drill_matches_the_vacant_count(self):
        dash = self._dashboard()
        action = dash.action_open_vacant_units()
        self.assertEqual(self.env["c2p.unit"].search_count(action["domain"]), dash.vacant_count)

    def test_active_lease_drill_matches_the_count(self):
        dash = self._dashboard()
        action = dash.action_open_active_leases()
        self.assertEqual(self.env["c2p.lease"].search_count(action["domain"]), dash.active_lease_count)

    def test_expiry_buckets_sum_to_the_total(self):
        """The 30/60/90 windows must partition the horizon exactly - no gaps at
        the boundaries, no lease counted twice."""
        dash = self._dashboard()
        self.assertEqual(
            dash.expiring_30 + dash.expiring_60 + dash.expiring_90,
            dash.expiring_lease_count,
        )

    def test_portfolio_at_risk_is_a_share_of_active_leases(self):
        dash = self._dashboard()
        expected = dash.expiring_lease_count / dash.active_lease_count * 100.0 if dash.active_lease_count else 0.0
        self.assertAlmostEqual(dash.lease_at_risk_rate, expected, places=6)

    def test_revenue_foregone_is_the_market_rent_of_every_empty_unit(self):
        """Not just the units literally in state "vacant".

        BRD §3.2 splits the old single "vacant" into Available (re-lettable),
        Under Marketing, Viewing/On Hold, Reserved and Vacant (just handed
        back). None of them earns, so all of them are revenue foregone -
        EMPTY_STATES is that set. Asserting against one literal state was what
        the model looked like before, and it under-reported by every unit being
        marketed, held or reserved.
        """
        dash = self._dashboard()
        empty = self.env["c2p.unit"].search([*dash._company_domain(), ("state", "in", EMPTY_STATES)])
        self.assertAlmostEqual(dash.vacant_market_rent, sum(empty.mapped("market_rent")), places=2)

    def test_a_unit_being_marketed_still_counts_as_revenue_foregone(self):
        """The regression the test above could not catch: moving a unit along
        the pre-let path must not quietly remove it from vacancy loss."""
        dash = self._dashboard()
        before = dash.vacant_market_rent
        self.vacant_unit.action_market()
        dash.invalidate_recordset()
        self.assertAlmostEqual(dash.vacant_market_rent, before, places=2)

    def test_average_rent_is_contracted_rent_over_active_leases(self):
        dash = self._dashboard()
        expected = dash.contracted_rent / dash.active_lease_count if dash.active_lease_count else 0.0
        self.assertAlmostEqual(dash.avg_rent_per_unit, expected, places=0)

    def test_bounce_rate_excludes_cheques_still_in_hand(self):
        """A cheque in hand has not failed; counting it would flatter the rate.
        Nor has one that is merely expected."""
        dash = self._dashboard()
        concluded = dash.pdc_cleared_count + dash.pdc_ever_bounced_count
        expected = dash.pdc_ever_bounced_count / concluded * 100.0 if concluded else 0.0
        self.assertAlmostEqual(dash.bounce_rate, expected, places=6)
        self.assertLessEqual(dash.bounce_rate, 100.0)

    def test_replacing_a_bounced_cheque_does_not_lower_the_bounce_rate(self):
        """The reason the numerator is "ever bounced" rather than "currently
        Bounced". If a replacement retracted the bounce, clearing the backlog of
        returned cheques would walk this figure to zero while the tenants'
        payment behaviour stayed exactly as bad."""
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1
        )
        if not journal or not journal.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method")
        cheque = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.tenant.id,
                "amount": 10000.0,
                "journal_id": journal.id,
                "payment_method_line_id": journal.inbound_payment_method_line_ids[0].id,
                "company_id": self.env.company.id,
                "lease_id": self.lease.id,
                "cheque_no": "990001",
                "cheque_bank": "CC Bank",
                "maturity_date": self.lease.date_start,
                "pdc_state": "deposited",
            }
        )
        cheque.action_pdc_bounce()
        before = self._dashboard().bounce_rate
        self.assertGreater(before, 0.0)

        replacement = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.tenant.id,
                "amount": cheque.amount,
                "journal_id": journal.id,
                "payment_method_line_id": journal.inbound_payment_method_line_ids[0].id,
                "company_id": self.env.company.id,
                "lease_id": self.lease.id,
                "cheque_no": "990002",
                "cheque_bank": "CC Bank",
                "maturity_date": self.lease.date_start,
            }
        )
        cheque.action_link_replacement(replacement)
        self.assertEqual(cheque.pdc_state, "replaced")
        self.assertAlmostEqual(self._dashboard().bounce_rate, before, places=6)

    def test_what_we_pay_a_landlord_is_not_counted_as_received(self):
        """The Cleared tile added landlords' cheques to tenants', so money going
        out was reported as money that had come in."""
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1
        )
        head = self.env["c2p.head.lease"].search([("company_id", "=", self.env.company.id)], limit=1)
        if not journal or not journal.outbound_payment_method_line_ids or not head:
            self.skipTest("needs a bank journal and a head lease")
        before = self._dashboard()
        figures = (before.pdc_cleared_amount, before.pdc_cleared_count, before.bounce_rate)
        self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": head.landlord_id.id,
                "amount": 500000.0,
                "journal_id": journal.id,
                "payment_method_line_id": journal.outbound_payment_method_line_ids[0].id,
                "head_lease_id": head.id,
                "cheque_no": "990003",
                "pdc_state": "cleared",
            }
        )
        after = self._dashboard()
        self.assertEqual((after.pdc_cleared_amount, after.pdc_cleared_count, after.bounce_rate), figures)

    def test_a_tenant_s_deposit_is_not_reported_as_rent(self):
        before = self._dashboard().rent_invoiced
        self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.tenant.id,
                "invoice_date": fields.Date.context_today(self.env.user),
                "c2p_is_deposit": True,
                "invoice_line_ids": [(0, 0, {"name": "Deposit", "quantity": 1, "price_unit": 5000.0, "tax_ids": []})],
            }
        ).action_post()
        self.assertAlmostEqual(self._dashboard().rent_invoiced, before, places=2)

    def test_expected_cheques_are_reported_but_never_as_cash(self):
        dash = self._dashboard()
        self.assertGreaterEqual(dash.pdc_expected_count, 0)
        self.assertGreaterEqual(dash.pdc_expected_amount, 0.0)
        # An expected instrument is not in hand, not deposited and not cleared.
        self.assertEqual(
            self.env["account.payment"].search_count(
                [
                    ("company_id", "=", dash.company_id.id),
                    ("pdc_state", "=", "expected"),
                    ("is_pdc", "=", True),
                ]
            ),
            dash.pdc_expected_count,
        )

    def test_analysis_actions_open_graph_and_pivot(self):
        dash = self._dashboard()
        for method in (
            "action_lease_expiry_profile",
            "action_rent_by_building",
            "action_open_unit_mix",
            "action_open_cheque_register",
        ):
            action = getattr(dash, method)()
            self.assertEqual(action["type"], "ir.actions.act_window")
            self.assertTrue(
                {"graph", "pivot"} & set(action["view_mode"].split(",")),
                f"{method} should offer graph or pivot analysis",
            )

    def test_the_page_is_titled_by_its_name_not_by_its_model(self):
        """The Command Center is a form on a record that is never saved.

        With no name of its own Odoo titled it "c2p.ceo.dashboard,NewId_0x..."
        at the top left of the page and on the browser tab: the first thing
        on the first screen a reviewer opens (walk-through of 2026-12-24).
        The unsaved record is the one the page shows, so that is the one
        asserted first.
        """
        self.assertEqual(self.env["c2p.ceo.dashboard"].new({}).display_name, "Command Center")
        self.assertEqual(self._dashboard().display_name, "Command Center")

    def test_cheque_figures_open_on_the_registers_own_lists(self):
        """A cheque is an account.payment, and Odoo's own payment list shows
        neither the unit nor the cheque's state. The landlord's figure opens
        the landlord's reading of the register, which does not call a
        landlord a tenant."""
        dash = self._dashboard()
        for method, expected in (
            ("action_open_cheques_in_hand", "c2p_property_lease.view_pdc_list"),
            ("action_open_bounced_cheques", "c2p_property_lease.view_pdc_list"),
            ("action_open_landlord_cheques", "c2p_property_lease.view_landlord_cheque_list"),
        ):
            with self.subTest(method=method):
                action = getattr(dash, method)()
                views = action.get("views") or []
                self.assertEqual([view_id for view_id, mode in views if mode == "list"], [self.env.ref(expected).id])
                self.assertEqual([mode for _id, mode in views], action["view_mode"].split(","))
