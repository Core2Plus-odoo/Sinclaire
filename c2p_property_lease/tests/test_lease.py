from datetime import timedelta

from dateutil.relativedelta import relativedelta
from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user
from odoo.tools import mute_logger

from .common import complete_tenant_file


def _settle_tenant_file(lease):
    """Signing waits for the tenant's application documents (BR-077). Tests
    about something else set the file aside as superuser, which the checklist
    allows for fixtures and migrations; the documents' own controls are tested
    in test_tenant_file."""
    lease.document_check_ids.sudo().write({"state": "not_applicable"})


@tagged("post_install", "-at_install")
class TestLease(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.landlord = cls.env["res.partner"].create({"name": "Test Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Test Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Test Tower",
                "code": "TST",
                "owner_id": cls.landlord.id,
                # BR-018 refuses to release a unit whose building has no
                # analytic account, so the fixture building carries one.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Test Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.unit = cls._lettable_unit("TST-101")

    @classmethod
    def _lettable_unit(self, name, **kw):
        """A unit created and released, which is where most of these tests start.

        BR-018 holds a new unit in Draft until its mandatory data is in, so a
        test that wants a lettable unit has to supply that data and release it.
        """
        vals = {
            "name": name,
            "building_id": self.building.id,
            "unit_type": "1br",
            "floor": "1",
            "area_sqft": 900.0,
            "market_rent": 95000.0,
            "dewa_no": "2000001",
        }
        vals.update(kw)
        unit = self.env["c2p.unit"].create(vals)
        unit.sudo().action_release()
        return unit

    def _lease(self, **kw):
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": self.unit.id,
            "date_start": "2026-01-01",
            "date_end": "2026-12-31",
            "annual_rent": 100000.0,
            "cheque_count": "4",
        }
        vals.update(kw)
        return self.env["c2p.lease"].create(vals)

    def _exception_approver(self):
        """A property manager who is not the requester.

        Both halves matter: BRD §5.1 reserves the decision to a manager and
        §8.4 forbids approving your own request. A fixture that satisfied only
        one of them would pass here and prove nothing about the other.
        """
        user = self.env["res.users"].search([("login", "=", "fixture_exception_approver")], limit=1)
        if not user:
            user = self.env["res.users"].create(
                {
                    "name": "Fixture Exception Approver",
                    "login": "fixture_exception_approver",
                    "group_ids": [(4, self.env.ref("c2p_property_lease.group_property_manager").id)],
                }
            )
        return user

    def _activate(self, lease):
        """Activate a lease that has no cheques.

        BR-075 refuses that outright, so these tests - which are about other
        things - grant the approved exception BRD §5.1 requires and then use
        the ordinary action, so the state guards under test still run.

        This used to write state="approved" directly, which was the same
        bypass that made the approval control defeatable in the product: the
        fixture was quietly exercising the hole rather than the rule. It now
        approves the way a person has to, through action_approve as a manager
        who is not the requester.
        """
        self.env["c2p.lease.cheque.exception"].create(
            {
                "lease_id": lease.id,
                "reason": "Test fixture",
                "conditions": "Cheques to follow",
                "deadline": fields.Date.context_today(self.env.user) + timedelta(days=7),
                "responsible_user_id": self.env.uid,
            }
        ).with_user(self._exception_approver()).action_approve()
        complete_tenant_file(lease)
        lease.action_activate()
        return lease

    def test_unit_number_is_unique_per_building(self):
        """Regression: _sql_constraints is ignored on 19.0, so this must be a
        models.Constraint or duplicates reach the database silently."""
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            with self.cr.savepoint():
                self.env["c2p.unit"].create(
                    {
                        "name": "TST-101",
                        "building_id": self.building.id,
                    }
                )
                self.env.flush_all()

    def test_building_code_is_unique_per_company(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            with self.cr.savepoint():
                self.env["c2p.building"].create(
                    {
                        "name": "Another Tower",
                        "code": "TST",
                        "owner_id": self.landlord.id,
                    }
                )
                self.env.flush_all()

    def test_instalment_is_annual_rent_over_cheques(self):
        lease = self._lease()
        self.assertEqual(lease.instalment_amount, 25000.0)

    def test_lease_must_end_after_it_starts(self):
        with self.assertRaises(ValidationError):
            self._lease(date_start="2026-12-31", date_end="2026-01-01")

    def test_activating_marks_the_unit_occupied(self):
        lease = self._activate(self._lease())
        self.assertEqual(lease.state, "active")
        self.assertEqual(self.unit.state, "occupied")
        self.assertEqual(self.unit.current_lease_id, lease)

    def test_second_lease_cannot_occupy_the_same_unit(self):
        self._activate(self._lease())
        other = self._lease(tenant_id=self.landlord.id)
        # The message matters: with BR-075 in place an activation can be
        # refused for a missing cheque instead, and a test that only asserted
        # "it raised" would pass on the wrong refusal.
        with self.assertRaises(UserError) as caught:
            self._activate(other)
        self.assertIn("already taken", str(caught.exception))

    def test_second_lease_blocked_while_the_first_is_under_notice(self):
        """BR-001. A unit under notice is still occupied - the sitting tenant
        has not left. Before the ten-state model the guard only looked for
        "occupied", so notice was a hole in it."""
        first = self._activate(self._lease())
        first.action_give_notice()
        self.assertEqual(self.unit.state, "notice")
        other = self._lease(tenant_id=self.landlord.id)
        with self.assertRaises(UserError) as caught:
            self._activate(other)
        self.assertIn("already taken", str(caught.exception))

    def test_second_lease_blocked_while_the_unit_is_contracted(self):
        """Contracted means signed but not yet moved in. The unit is spoken
        for, so a second activation must still be refused."""
        self._activate(self._lease())
        self.unit._set_state("contracted")
        other = self._lease(tenant_id=self.landlord.id)
        with self.assertRaises(UserError) as caught:
            self._activate(other)
        self.assertIn("already taken", str(caught.exception))

    # ------------------------------------------------- BR-001: renewal and dates
    def _renewal_of(self, lease, **kw):
        vals = {
            "name": "New",
            "date_start": "2027-01-01",
            "date_end": "2027-12-31",
            "state": "draft",
            "renewed_from_id": lease.id,
        }
        vals.update(kw)
        return lease.copy(vals)

    def test_a_renewal_takes_over_the_unit_from_the_tenancy_it_renews(self):
        """BR-001. The defect: the guard read the outgoing tenancy as somebody
        else's, so a renewal drafted for want of cheques - the renewal wizard's
        usual outcome - could never be activated. The unit was always "taken",
        by the tenant's own lease. Fails against the guard before 19.0.1.18.0
        with "already taken"."""
        first = self._activate(self._lease())
        renewal = self._renewal_of(first)
        self._activate(renewal)
        self.assertEqual(renewal.state, "active")
        self.assertEqual(first.state, "renewed")
        self.assertEqual(self.unit.state, "occupied")
        self.assertEqual(self.unit.current_lease_id, renewal)

    def test_only_one_renewal_can_take_over(self):
        """Once a successor has taken the unit, a second renewal of the same
        tenancy is not succeeding the sitting tenant any more."""
        first = self._activate(self._lease())
        renewal = self._renewal_of(first)
        duplicate = self._renewal_of(first, date_start="2028-01-01", date_end="2028-12-31")
        self._activate(renewal)
        with self.assertRaises(UserError) as caught:
            self._activate(duplicate)
        self.assertIn("already taken", str(caught.exception))

    def test_a_handed_back_unit_cannot_be_let_before_its_turnaround(self):
        """BR-001. Vacant is "just handed back", kept apart from Available so
        the turnaround happens before the next tenant. Activation used to take
        a Vacant unit straight to Occupied."""
        unit = self._lettable_unit("TST-201")
        unit._set_state("vacant")
        lease = self._lease(unit_id=unit.id)
        with self.assertRaises(UserError) as caught:
            self._activate(lease)
        self.assertIn("turnaround", str(caught.exception))
        self.assertEqual(unit.state, "vacant")

    def test_a_blocked_empty_unit_cannot_be_let(self):
        """BR-001. A unit blocked from Available has no tenant, so the
        double-let check passed it, and activation set it Occupied - silently
        undoing the block."""
        unit = self._lettable_unit("TST-202")
        unit.action_block()
        lease = self._lease(unit_id=unit.id)
        with self.assertRaises(UserError) as caught:
            self._activate(lease)
        self.assertIn("blocked", str(caught.exception))
        self.assertEqual(unit.state, "blocked")

    def _sign(self, lease):
        lease.action_submit_for_approval()
        complete_tenant_file(lease)
        lease.action_approve()
        lease.action_send_for_signature()
        _settle_tenant_file(lease)
        lease.action_mark_signed()
        return lease

    def test_two_signed_tenancies_cannot_overlap_on_one_unit(self):
        """BR-001 / BRD §1.1. The activation guard reads the unit's state, so
        it says nothing about dates: a second tenancy could be signed over the
        sitting tenant's term and wait to collide."""
        self._activate(self._lease())
        other = self._lease(tenant_id=self.landlord.id, date_start="2026-07-01", date_end="2027-06-30")
        with self.assertRaises(ValidationError) as caught:
            self._sign(other)
        self.assertIn("already let", str(caught.exception))

    def test_a_tenancy_that_follows_on_can_be_signed_in_advance(self):
        """The next tenant may sign before the current one leaves, as long as
        the terms do not overlap."""
        self._activate(self._lease())
        other = self._lease(tenant_id=self.landlord.id, date_start="2027-01-01", date_end="2027-12-31")
        self._sign(other)
        self.assertEqual(other.state, "signed")

    def test_a_loaded_tenancy_cannot_overlap_a_running_one(self):
        """The data-load path activates without the guard, so the dates are
        the only thing stopping a bad import putting two tenants on one unit
        (BR-170)."""
        self._activate(self._lease())
        other = self._lease(tenant_id=self.landlord.id)
        with self.assertRaises(ValidationError):
            other._activate_as_loaded()

    def test_a_renewal_may_overlap_the_term_it_renews(self):
        """Agreed early, a renewal can start before the outgoing term ends;
        it takes over on activation rather than doubling the let."""
        first = self._activate(self._lease())
        renewal = self._renewal_of(first, date_start="2026-11-01", date_end="2027-10-31")
        self._activate(renewal)
        self.assertEqual(first.state, "renewed")

    def test_expiring_releases_the_unit(self):
        lease = self._activate(self._lease(date_start="2020-01-01", date_end="2020-12-31"))
        self.env["c2p.lease"]._cron_expire_leases()
        self.assertEqual(lease.state, "expired")
        self.assertEqual(self.unit.state, "vacant")
        self.assertFalse(self.unit.current_lease_id)

    def test_rent_product_resolves_by_xml_id(self):
        """Regression: products were resolved by translatable name."""
        lease = self._lease()
        self.assertEqual(
            lease._rent_product(),
            self.env.ref("c2p_property_lease.product_residential_rent").product_variant_id,
        )

    def test_commercial_unit_selects_the_commercial_product(self):
        self.unit.unit_type = "office"
        lease = self._lease()
        self.assertTrue(lease.is_commercial)
        self.assertEqual(
            lease._rent_product(),
            self.env.ref("c2p_property_lease.product_commercial_rent").product_variant_id,
        )

    def test_is_pdc_recomputes_when_cheque_no_is_written_later(self):
        """Regression: is_pdc was a stored compute with no @api.depends, so the
        backfill script's write() left every cheque flagged as not-a-PDC."""
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1
        )
        if not journal:
            self.skipTest("no bank journal in this company")
        payment = self.env["account.payment"].create(
            {
                "partner_id": self.tenant.id,
                "amount": 25000.0,
                "journal_id": journal.id,
            }
        )
        self.assertFalse(payment.is_pdc)
        payment.write({"cheque_no": "123456"})
        self.assertTrue(payment.is_pdc)

    def test_subscription_action_refuses_without_the_enterprise_app(self):
        """Soft dependency: on Community the action must refuse clearly rather
        than raise KeyError on a missing model."""
        lease = self._lease()
        if lease._subscriptions_installed():
            self.skipTest("Subscriptions is installed on this database")
        with self.assertRaises(UserError):
            lease.action_create_subscription()

    def test_subscriptions_available_matches_the_registry(self):
        lease = self._lease()
        self.assertEqual(
            lease.subscriptions_available,
            "sale.subscription.plan" in self.env,
        )

    def test_terminating_is_safe_without_subscriptions(self):
        lease = self._activate(self._lease())
        wizard = self.env["c2p.lease.terminate"].create(
            {
                "lease_id": lease.id,
                "date_termination": "2026-06-30",
            }
        )
        wizard.action_terminate()
        self.assertEqual(lease.state, "terminated")

    def test_plan_lookup_prefers_the_rent_plan_over_the_generic_one(self):
        """The live database holds both "Monthly" and "Monthly Rent (12 cheques)"
        on the same period; a bare limit=1 search would take the generic one."""
        lease = self._lease(cheque_count="12")
        if not lease._subscriptions_installed():
            self.skipTest("Subscriptions is not installed on this database")
        plan = lease._find_subscription_plan()
        self.assertTrue(plan, "no plan matched a 12-cheque schedule")
        self.assertIn("rent", plan.name.lower())

    def test_annual_schedule_falls_back_to_a_yearly_plan(self):
        lease = self._lease(cheque_count="1")
        if not lease._subscriptions_installed():
            self.skipTest("Subscriptions is not installed on this database")
        plan = lease._find_subscription_plan()
        self.assertTrue(plan)
        self.assertEqual(plan.billing_period_unit, "year")
        self.assertEqual(plan.billing_period_value, 1)

    def test_creating_a_subscription_confirms_it(self):
        lease = self._lease(cheque_count="4")
        if not lease._subscriptions_installed():
            self.skipTest("Subscriptions is not installed on this database")
        # A loaded tenancy, because one activated through the button is billed
        # by instalment from that moment (NS-018) and refuses a subscription.
        lease._activate_as_loaded()
        lease.action_create_subscription()
        order = lease.subscription_id
        self.assertTrue(order)
        self.assertEqual(order.plan_id, lease._find_subscription_plan())
        self.assertEqual(order.subscription_state, "3_progress")
        self.assertEqual(order.c2p_lease_id, lease)
        self.assertEqual(order.order_line.price_unit, lease.instalment_amount)

    # ------------------------------------------------------------- BR-018
    # Units are released for letting only once the data a lease depends on is
    # present, and only by a Leasing Manager.

    def test_a_new_unit_starts_in_draft(self):
        unit = self.env["c2p.unit"].create({"name": "R1", "building_id": self.building.id})
        self.assertEqual(unit.state, "draft")

    def test_an_incomplete_unit_cannot_be_released(self):
        unit = self.env["c2p.unit"].create({"name": "R2", "building_id": self.building.id})
        with self.assertRaises(UserError):
            unit.sudo().action_release()
        self.assertEqual(unit.state, "draft")

    def test_the_refusal_names_every_missing_field_at_once(self):
        unit = self.env["c2p.unit"].create({"name": "R3", "building_id": self.building.id})
        with self.assertRaises(UserError) as caught:
            unit.sudo().action_release()
        message = str(caught.exception)
        for label in ("Floor", "Area", "Market rent", "DEWA"):
            self.assertIn(label, message)

    def test_a_complete_unit_releases(self):
        unit = self._lettable_unit("R4")
        self.assertEqual(unit.state, "available")
        self.assertFalse(unit.release_blockers)
        self.assertTrue(unit.is_releasable)

    def test_a_building_without_an_analytic_account_blocks_release(self):
        """BR-012: rent that cannot be attributed to a building is the defect
        this prevents."""
        bare = self.env["c2p.building"].create({"name": "No Analytic", "code": "NAN", "owner_id": self.landlord.id})
        unit = self.env["c2p.unit"].create(
            {
                "name": "N1",
                "building_id": bare.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 95000.0,
                "dewa_no": "2000002",
            }
        )
        self.assertIn("Analytic", unit.release_blockers)
        with self.assertRaises(UserError):
            unit.sudo().action_release()

    def test_release_is_a_manager_action(self):
        user = self.env["res.users"].create(
            {
                "name": "Leasing Clerk",
                "login": "clerk_br018",
                "group_ids": [(4, self.env.ref("c2p_property_lease.group_property_user").id)],
            }
        )
        unit = self.env["c2p.unit"].create(
            {
                "name": "R5",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 95000.0,
                "dewa_no": "2000003",
            }
        )
        with self.assertRaises(UserError):
            unit.with_user(user).action_release()

    def test_a_lease_cannot_be_activated_on_an_unreleased_unit(self):
        """Without this the release gate is decorative: the lease would put a
        tenant into a unit whose mandatory data was never checked."""
        unit = self.env["c2p.unit"].create({"name": "R6", "building_id": self.building.id, "unit_type": "1br"})
        lease = self._lease(unit_id=unit.id)
        with self.assertRaises(UserError) as caught:
            self._activate(lease)
        self.assertIn("not been released", str(caught.exception))

    # ------------------------------------------------------------- BR-017
    # Floor rent is the approved minimum, and the override is a manager action.

    def test_a_lease_at_or_above_the_floor_is_fine(self):
        unit = self._lettable_unit("F1", floor_rent=90000.0)
        lease = self._lease(unit_id=unit.id, annual_rent=90000.0)
        self.assertEqual(lease.annual_rent, 90000.0)

    def test_a_lease_below_the_floor_is_refused(self):
        unit = self._lettable_unit("F2", floor_rent=90000.0)
        with self.assertRaises(ValidationError) as caught:
            self._lease(unit_id=unit.id, annual_rent=80000.0)
        self.assertIn("floor rent", str(caught.exception))

    def test_an_approved_discount_lets_it_through(self):
        unit = self._lettable_unit("F3", floor_rent=90000.0)
        lease = self._lease(unit_id=unit.id, annual_rent=80000.0, below_floor_approved=True)
        self.assertTrue(lease.below_floor_approved)

    def test_a_unit_with_no_floor_rent_is_unconstrained(self):
        """How units behaved before BR-017, and how they still behave until a
        floor is approved for them."""
        unit = self._lettable_unit("F4")
        lease = self._lease(unit_id=unit.id, annual_rent=1000.0)
        self.assertEqual(lease.annual_rent, 1000.0)

    def test_the_override_is_a_manager_action(self):
        user = self.env["res.users"].create(
            {
                "name": "Leasing Clerk 2",
                "login": "clerk_br017",
                "group_ids": [(4, self.env.ref("c2p_property_lease.group_property_user").id)],
            }
        )
        unit = self._lettable_unit("F5", floor_rent=90000.0)
        lease = self._lease(unit_id=unit.id, annual_rent=95000.0)
        with self.assertRaises(UserError):
            lease.with_user(user).write({"below_floor_approved": True})

    def test_the_three_rate_sets_are_held_separately(self):
        """A monthly let is not an annual rent over twelve: short lets carry a
        premium, so the rates are stored, not derived."""
        unit = self._lettable_unit("F6", market_rent_monthly=9000.0, market_rent_daily=450.0, floor_rent_monthly=8000.0)
        self.assertEqual(unit.market_rent_monthly, 9000.0)
        self.assertEqual(unit.market_rent_daily, 450.0)
        self.assertEqual(unit.floor_rent_monthly, 8000.0)
        self.assertNotEqual(unit.market_rent_monthly, unit.market_rent / 12.0)

    # ------------------------------------------------------------- BR-016
    # Units are reconciled against what the building declares.

    def test_a_building_with_nothing_declared_does_not_reconcile(self):
        """It has nothing to reconcile against. Reporting it as balanced would
        hide the buildings nobody has filled in."""
        self.assertFalse(self.building.units_reconciled)

    def test_a_building_reconciles_when_the_counts_agree(self):
        building = self.env["c2p.building"].create(
            {
                "name": "Reconciled Tower",
                "code": "REC",
                "owner_id": self.landlord.id,
                "declared_residential_units": 2,
                "declared_commercial_units": 0,
            }
        )
        for n in ("1", "2"):
            self.env["c2p.unit"].create({"name": f"REC-{n}", "building_id": building.id})
        building.invalidate_recordset()
        self.assertEqual(building.declared_unit_count, 2)
        self.assertEqual(building.unit_variance, 0)
        self.assertTrue(building.units_reconciled)

    def test_a_short_building_reports_a_negative_variance(self):
        """The import dropped rows. This is the number that says so."""
        building = self.env["c2p.building"].create(
            {
                "name": "Short Tower",
                "code": "SHT",
                "owner_id": self.landlord.id,
                "declared_residential_units": 5,
            }
        )
        self.env["c2p.unit"].create({"name": "SHT-1", "building_id": building.id})
        building.invalidate_recordset()
        self.assertEqual(building.unit_variance, -4)
        self.assertFalse(building.units_reconciled)

    def test_declared_count_is_residential_plus_commercial(self):
        building = self.env["c2p.building"].create(
            {
                "name": "Mixed Tower",
                "code": "MIX",
                "owner_id": self.landlord.id,
                "declared_residential_units": 8,
                "declared_commercial_units": 3,
            }
        )
        self.assertEqual(building.declared_unit_count, 11)

    def _declared_building(self, code, residential, commercial):
        return self.env["c2p.building"].create(
            {
                "name": f"{code} Tower",
                "code": code,
                "owner_id": self.landlord.id,
                "declared_residential_units": residential,
                "declared_commercial_units": commercial,
            }
        )

    def test_a_balanced_total_with_the_wrong_split_does_not_reconcile(self):
        """BR-016. The defect: only the total was compared, so 2 residential
        and 1 commercial declared, against 3 flats on record, reconciled - and
        the missing shop is a missing VAT-able rent (BRD §6.4). Fails against
        the total-only reconciliation before 19.0.1.19.0."""
        building = self._declared_building("SPL", 2, 1)
        for n in ("1", "2", "3"):
            self.env["c2p.unit"].create({"name": f"SPL-{n}", "building_id": building.id, "unit_type": "1br"})
        building.invalidate_recordset()
        self.assertEqual(building.unit_variance, 0)
        self.assertEqual(building.residential_variance, 1)
        self.assertEqual(building.commercial_variance, -1)
        self.assertFalse(building.units_reconciled)

    def test_a_mixed_building_reconciles_when_each_category_agrees(self):
        building = self._declared_building("MXR", 2, 1)
        self.env["c2p.unit"].create({"name": "MXR-1", "building_id": building.id, "unit_type": "studio"})
        self.env["c2p.unit"].create({"name": "MXR-2", "building_id": building.id, "unit_type": "2br"})
        self.env["c2p.unit"].create({"name": "MXR-G1", "building_id": building.id, "unit_type": "shop"})
        building.invalidate_recordset()
        self.assertEqual(building.residential_unit_count, 2)
        self.assertEqual(building.commercial_unit_count, 1)
        self.assertTrue(building.units_reconciled)

    def test_commercial_unit_types_are_real_unit_types(self):
        """One definition of "commercial", read by the reconciliation, the
        lease's VAT treatment and the sample portfolio. A type renamed in
        UNIT_TYPES and not here would make every such unit residential."""
        from odoo.addons.c2p_property_lease.models.unit import COMMERCIAL_UNIT_TYPES
        from odoo.addons.c2p_property_lease.models.unit import UNIT_TYPES

        self.assertTrue(set(COMMERCIAL_UNIT_TYPES))
        self.assertLessEqual(set(COMMERCIAL_UNIT_TYPES), {t for t, _ in UNIT_TYPES})

    def test_a_lease_is_commercial_exactly_when_its_unit_type_is(self):
        from odoo.addons.c2p_property_lease.models.unit import COMMERCIAL_UNIT_TYPES
        from odoo.addons.c2p_property_lease.models.unit import UNIT_TYPES

        for unit_type, _label in UNIT_TYPES:
            unit = self._lettable_unit(f"VAT-{unit_type}", unit_type=unit_type)
            lease = self._lease(unit_id=unit.id)
            self.assertEqual(lease.is_commercial, unit_type in COMMERCIAL_UNIT_TYPES, unit_type)

    def test_unit_numbers_are_unique_whatever_their_capitals(self):
        """BR-016. UNIQUE (building_id, name) compares bytes, so "a101" sat
        beside "A101" - the shape a hand-kept workbook import produces."""
        self.env["c2p.unit"].create({"name": "A101", "building_id": self.building.id})
        with self.assertRaises(ValidationError):
            self.env["c2p.unit"].create({"name": "a101", "building_id": self.building.id})

    def test_unit_numbers_are_stored_without_surrounding_spaces(self):
        """So "A102 " is the same unit as "A102", and the database constraint
        catches the duplicate."""
        unit = self.env["c2p.unit"].create({"name": "  A102 ", "building_id": self.building.id})
        self.assertEqual(unit.name, "A102")
        unit.write({"name": " A103"})
        self.assertEqual(unit.name, "A103")

    def test_the_same_unit_number_is_fine_in_another_building(self):
        other = self._declared_building("OTH", 1, 0)
        self.env["c2p.unit"].create({"name": "A104", "building_id": self.building.id})
        unit = self.env["c2p.unit"].create({"name": "a104", "building_id": other.id})
        self.assertEqual(unit.name, "a104")


@tagged("post_install", "-at_install")
class TestChequeSchedules(TransactionCase):
    """Every offered cheque count must have a schedule behind it.

    `_find_subscription_plan` indexes CHEQUE_PLAN by the selected cheque
    count, so a value offered in the dropdown but missing from the map raises
    KeyError when the lease is confirmed - which is how the 3-cheque option
    was unusable on the tenant lease while the head lease accepted it.
    """

    def _lease_for_schedule(self, cheque_count):
        """A lettable unit and a lease on it, for one cheque schedule.

        Built per subtest rather than once: a unit takes one tenancy at a
        time, so six schedules need six units.
        """
        landlord = self.env["res.partner"].create({"name": f"Schedule Landlord {cheque_count}"})
        plan = self.env["account.analytic.plan"].create({"name": f"Schedule Properties {cheque_count}"})
        building = self.env["c2p.building"].create(
            {
                "name": f"Schedule Tower {cheque_count}",
                "code": f"SC{cheque_count}",
                "owner_id": landlord.id,
                "analytic_account_id": self.env["account.analytic.account"]
                .create({"name": f"Schedule Tower {cheque_count}", "plan_id": plan.id})
                .id,
            }
        )
        unit = self.env["c2p.unit"].create(
            {
                "name": f"SC{cheque_count}-101",
                "building_id": building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 120000.0,
                "dewa_no": f"70{cheque_count:05d}",
            }
        )
        unit.sudo().action_release()
        return self.env["c2p.lease"].create(
            {
                "unit_id": unit.id,
                "tenant_id": self.env["res.partner"].create({"name": f"Schedule Tenant {cheque_count}"}).id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 120000.0,
                "cheque_count": str(cheque_count),
            }
        )

    def test_tenant_lease_offers_the_six_uae_schedules(self):
        selection = {int(v) for v, _ in self.env["c2p.lease"]._fields["cheque_count"].selection}
        self.assertEqual(selection, {1, 2, 3, 4, 6, 12})

    def test_head_lease_offers_the_six_uae_schedules(self):
        selection = {int(v) for v, _ in self.env["c2p.head.lease"]._fields["cheque_count"].selection}
        self.assertEqual(selection, {1, 2, 3, 4, 6, 12})

    def test_tenant_lease_schedule_map_covers_every_offered_count(self):
        from odoo.addons.c2p_property_lease.models.lease import CHEQUE_PLAN

        selection = {int(v) for v, _ in self.env["c2p.lease"]._fields["cheque_count"].selection}
        self.assertEqual(selection, set(CHEQUE_PLAN), "dropdown and CHEQUE_PLAN have drifted apart")

    def test_head_lease_schedule_map_covers_every_offered_count(self):
        from odoo.addons.c2p_property_lease.models.head_lease import CHEQUE_PLAN

        selection = {int(v) for v, _ in self.env["c2p.head.lease"]._fields["cheque_count"].selection}
        self.assertEqual(selection, set(CHEQUE_PLAN), "dropdown and CHEQUE_PLAN have drifted apart")

    def test_every_schedule_divides_the_year(self):
        from odoo.addons.c2p_property_lease.models.lease import CHEQUE_PLAN

        for cheques, months in CHEQUE_PLAN.items():
            self.assertEqual(cheques * months, 12, f"{cheques} cheques x {months} months != 12")

    def test_the_register_wizard_spaces_cheques_by_the_shared_plan(self):
        """The wizard must not carry a schedule map of its own.

        It did, and the copy never gained the 3-cheque option, so registering
        cheques on a 3-cheque lease raised KeyError on a value the form
        offers. Deleting the copy is not the fix on its own - whichever copy
        survives is the one that drifts next - so this drives the wizard for
        every offered count and checks the spacing against CHEQUE_PLAN. It
        fails if a second map comes back, however it is spelled.
        """
        from odoo.addons.c2p_property_lease.models.lease import CHEQUE_PLAN

        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1
        )
        if not journal or not journal.inbound_payment_method_line_ids:
            self.skipTest("no bank journal with an inbound payment method")

        first_maturity = fields.Date.to_date("2026-02-01")
        for count, months in sorted(CHEQUE_PLAN.items()):
            with self.subTest(cheques=count):
                lease = self._lease_for_schedule(count)
                wizard = self.env["c2p.pdc.register"].create(
                    {
                        "lease_id": lease.id,
                        "journal_id": journal.id,
                        "first_maturity": first_maturity,
                        "first_cheque_no": "700001",
                        # Required on the wizard, and the onchange reads it.
                        "bank_name": "Schedule Bank",
                    }
                )
                wizard._onchange_generate()
                dates = sorted(wizard.line_ids.mapped("maturity_date"))
                self.assertEqual(len(dates), count, "the wizard generated the wrong number of cheques")
                for i, date in enumerate(dates):
                    self.assertEqual(
                        date,
                        first_maturity + relativedelta(months=months * i),
                        f"cheque {i + 1} of {count} is not {months} month(s) after the one before",
                    )


@tagged("post_install", "-at_install")
class TestUnitStates(TransactionCase):
    """BRD §3.2's ten-state unit model, and the guarantee that adding it did
    not move any number the dashboard already showed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "States Landlord"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "States Tower",
                "code": "STT",
                "owner_id": cls.landlord.id,
                # BR-018 refuses release without an analytic account.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "States Tower", "plan_id": plan.id})
                .id,
            }
        )

    def _unit(self, name, state=None, market_rent=100000.0):
        """A unit carrying the data BR-018 requires, so it can be released.

        `state` is set through `_set_state`, the door the transition methods
        use: these tests are about the state machine, and most of them need a
        unit parked in a state the transitions would not reach from Draft. A
        plain write is refused now - see TestStatesAreNotWritable.
        """
        unit = self.env["c2p.unit"].create(
            {
                "name": name,
                "building_id": self.building.id,
                "market_rent": market_rent,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "dewa_no": f"24{abs(hash(name)) % 100000:05d}",
            }
        )
        if state:
            unit._set_state(state)
        return unit

    def test_all_ten_brd_states_exist(self):
        from odoo.addons.c2p_property_lease.models.unit import UNIT_STATES

        self.assertEqual(
            [s for s, _ in UNIT_STATES],
            [
                "draft",
                "available",
                "under_marketing",
                "viewing_hold",
                "reserved",
                "contracted",
                "occupied",
                "notice",
                "vacant",
                "blocked",
            ],
        )

    def test_earning_and_empty_states_do_not_overlap(self):
        from odoo.addons.c2p_property_lease.models.unit import EARNING_STATES
        from odoo.addons.c2p_property_lease.models.unit import EMPTY_STATES
        from odoo.addons.c2p_property_lease.models.unit import UNIT_STATES

        self.assertFalse(set(EARNING_STATES) & set(EMPTY_STATES))
        known = {s for s, _ in UNIT_STATES}
        self.assertTrue(set(EARNING_STATES) <= known)
        self.assertTrue(set(EMPTY_STATES) <= known)
        # Draft and Blocked belong to neither, deliberately.
        self.assertEqual(known - set(EARNING_STATES) - set(EMPTY_STATES), {"draft", "blocked"})

    def test_vacancy_loss_counts_every_empty_state(self):
        """The reason EMPTY_STATES exists: a unit being marketed, held or
        reserved earns nothing, exactly as it did when all four were one
        "vacant" state."""
        from odoo.addons.c2p_property_lease.models.unit import EMPTY_STATES

        for i, state in enumerate(EMPTY_STATES):
            self._unit(f"E{i}", state, market_rent=50000.0)
        self.building.invalidate_recordset()
        self.assertEqual(self.building.vacant_count, len(EMPTY_STATES))

    def test_blocked_and_draft_are_not_vacancy_loss(self):
        self._unit("D1", "draft")
        self._unit("B1", "blocked")
        self.building.invalidate_recordset()
        self.assertEqual(self.building.vacant_count, 0)

    def test_a_unit_cannot_skip_from_draft_to_reserved(self):
        unit = self._unit("S1", "draft")
        with self.assertRaises(UserError):
            unit.action_reserve()

    def test_release_then_market_then_hold_then_reserve(self):
        unit = self._unit("S2", "draft")
        unit.sudo().action_release()
        self.assertEqual(unit.state, "available")
        unit.action_market()
        self.assertEqual(unit.state, "under_marketing")
        unit.action_hold()
        self.assertEqual(unit.state, "viewing_hold")
        unit.action_reserve()
        self.assertEqual(unit.state, "reserved")

    def test_a_handed_back_unit_is_not_available_until_turnaround(self):
        """BRD §3.2 separates Vacant from Available. A unit straight out of a
        tenancy is not re-lettable until the turnaround is done."""
        unit = self._unit("S3", "vacant")
        with self.assertRaises(UserError):
            unit.action_market()
        unit.action_turnaround_complete()
        self.assertEqual(unit.state, "available")

    def test_unblocking_returns_the_unit_to_the_state_it_left(self):
        """Not to Available. An occupied unit blocked for maintenance is still
        occupied when the work finishes."""
        unit = self._unit("S4", "occupied")
        unit.action_block()
        self.assertEqual(unit.state, "blocked")
        unit.action_unblock()
        self.assertEqual(unit.state, "occupied")

    def test_unblocking_an_available_unit_stays_available(self):
        unit = self._unit("S5", "available")
        unit.action_block()
        unit.action_unblock()
        self.assertEqual(unit.state, "available")

    def test_a_blocked_occupied_unit_cannot_be_double_let_after_unblocking(self):
        """The defect this guards: if unblocking returned the unit to
        Available, the activation guard - which reads unit state - would let a
        second tenancy start over the sitting tenant. BR-001."""
        unit = self._unit("S6", "occupied")
        unit.action_block()
        unit.action_unblock()
        self.assertIn(unit.state, ("contracted", "occupied", "notice"))


@tagged("post_install", "-at_install")
class TestLeaseStates(TransactionCase):
    """BRD §3.2's twelve-state lease model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "LS Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "LS Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "LS Tower",
                "code": "LST",
                "owner_id": cls.landlord.id,
                # BR-018 refuses release without an analytic account.
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "LS Tower", "plan_id": plan.id})
                .id,
            }
        )

    def _lease(self, unit_name):
        unit = self.env["c2p.unit"].create(
            {
                "name": unit_name,
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": f"25{abs(hash(unit_name)) % 100000:05d}",
            }
        )
        # BR-018: a lease cannot be activated on a unit never released.
        unit.sudo().action_release()
        return self.env["c2p.lease"].create(
            {
                "unit_id": unit.id,
                "tenant_id": self.tenant.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 100000.0,
            }
        )

    def _exception_approver(self):
        """A property manager who is not the requester.

        Both halves matter: BRD §5.1 reserves the decision to a manager and
        §8.4 forbids approving your own request. A fixture that satisfied only
        one of them would pass here and prove nothing about the other.
        """
        user = self.env["res.users"].search([("login", "=", "fixture_exception_approver")], limit=1)
        if not user:
            user = self.env["res.users"].create(
                {
                    "name": "Fixture Exception Approver",
                    "login": "fixture_exception_approver",
                    "group_ids": [(4, self.env.ref("c2p_property_lease.group_property_manager").id)],
                }
            )
        return user

    def _activate(self, lease):
        """See TestLease._activate: BR-075 refuses a cheque-less activation, so
        the exception BRD §5.1 requires is granted first and the ordinary
        action is used, keeping the state guards under test in play - now
        genuinely, through action_approve rather than a direct state write."""
        self.env["c2p.lease.cheque.exception"].create(
            {
                "lease_id": lease.id,
                "reason": "Test fixture",
                "conditions": "Cheques to follow",
                "deadline": fields.Date.context_today(self.env.user) + timedelta(days=7),
                "responsible_user_id": self.env.uid,
            }
        ).with_user(self._exception_approver()).action_approve()
        complete_tenant_file(lease)
        lease.action_activate()
        return lease

    def test_all_twelve_brd_states_exist(self):
        from odoo.addons.c2p_property_lease.models.lease import LEASE_STATES

        self.assertEqual(
            [s for s, _ in LEASE_STATES],
            [
                "draft",
                "pending_approval",
                "offered",
                "awaiting_signature",
                "signed",
                "registration_pending",
                "active",
                "notice",
                "renewed",
                "expired",
                "terminated",
                "cancelled",
            ],
        )

    def test_the_three_groups_partition_every_state(self):
        """Every state belongs to exactly one group. A state added to the
        selection but to no group would silently vanish from the crons and the
        dashboard, which both search by group."""
        from odoo.addons.c2p_property_lease.models.lease import CLOSED_STATES
        from odoo.addons.c2p_property_lease.models.lease import LEASE_STATES
        from odoo.addons.c2p_property_lease.models.lease import LIVE_STATES
        from odoo.addons.c2p_property_lease.models.lease import PRE_ACTIVE_STATES

        groups = [set(LIVE_STATES), set(PRE_ACTIVE_STATES), set(CLOSED_STATES)]
        union = set().union(*groups)
        self.assertEqual(union, {s for s, _ in LEASE_STATES})
        for i, a in enumerate(groups):
            for b in groups[i + 1 :]:
                self.assertFalse(a & b, f"{a & b} is in two groups")

    def test_committed_is_everything_from_signature_that_is_not_closed(self):
        """BR-001's overlap check searches COMMITTED_STATES. A state added
        after Signed but left out of it would let two tenancies overlap with
        nothing to say so - the recurring defect in this codebase."""
        from odoo.addons.c2p_property_lease.models.lease import CLOSED_STATES
        from odoo.addons.c2p_property_lease.models.lease import COMMITTED_STATES
        from odoo.addons.c2p_property_lease.models.lease import LEASE_STATES

        order = [s for s, _ in LEASE_STATES]
        from_signature = order[order.index("signed") :]
        self.assertEqual(set(COMMITTED_STATES), set(from_signature) - set(CLOSED_STATES))

    def test_the_full_pre_active_path(self):
        lease = self._lease("P1")
        lease.action_submit_for_approval()
        self.assertEqual(lease.state, "pending_approval")
        complete_tenant_file(lease)
        lease.action_approve()
        self.assertEqual(lease.state, "offered")
        lease.action_send_for_signature()
        self.assertEqual(lease.state, "awaiting_signature")
        _settle_tenant_file(lease)
        lease.action_mark_signed()
        self.assertEqual(lease.state, "signed")
        lease.action_submit_registration()
        self.assertEqual(lease.state, "registration_pending")
        self._activate(lease)
        self.assertEqual(lease.state, "active")

    def test_a_draft_lease_with_its_cheques_in_can_be_activated_directly(self):
        """The approval and signature gates are BR-036 and BR-072 and are not
        built - both wait on OD-06 - so the short path through the state model
        stays open. BR-075 is built, so the one thing the short path cannot skip
        is the cheques: this lease gets there on an approved exception."""
        lease = self._lease("P2")
        self._activate(lease)
        self.assertEqual(lease.state, "active")

    def test_the_short_path_still_cannot_skip_the_cheques(self):
        """The other half of the test above, and the one that would catch the
        gate being lost: no exception, no activation, however short the path."""
        lease = self._lease("P2b")
        with self.assertRaises(UserError) as caught:
            lease.action_activate()
        self.assertIn("cheque", str(caught.exception).lower())
        self.assertEqual(lease.state, "draft")

    def test_a_signed_lease_cannot_go_back(self):
        """BRD §5.1.2: the signed document is immutable. Correction is an
        amendment version, not a reversal."""
        lease = self._lease("P3")
        complete_tenant_file(lease)
        lease.action_approve()
        lease.action_send_for_signature()
        _settle_tenant_file(lease)
        lease.action_mark_signed()
        with self.assertRaises(UserError):
            lease.action_send_for_signature()
        with self.assertRaises(UserError):
            lease.action_cancel()

    def test_an_active_lease_cannot_be_cancelled(self):
        lease = self._activate(self._lease("P4"))
        with self.assertRaises(UserError):
            lease.action_cancel()

    def test_notice_needs_a_running_tenancy(self):
        lease = self._lease("P5")
        with self.assertRaises(UserError):
            lease.action_give_notice()
        self._activate(lease)
        lease.action_give_notice()
        self.assertEqual(lease.state, "notice")

    def test_a_closed_lease_cannot_be_reactivated(self):
        lease = self._activate(self._lease("P6"))
        lease.action_give_notice()
        lease._set_state("expired")
        with self.assertRaises(UserError) as caught:
            lease.action_activate()
        self.assertIn("cannot be activated", str(caught.exception))

    # --- the state is not a writable field (status_matrix.md §1 and §2) ------
    # Every test from here to the end of the class failed against main at
    # 4d85aa5, where c2p.lease.write guarded only a move into Active and
    # c2p.unit.write did not exist.

    def _agent(self):
        return new_test_user(
            self.env,
            login="c2p_ls_agent",
            groups="c2p_property_lease.group_property_user",
            name="States Agent",
        )

    def test_a_signed_lease_cannot_be_written_back_to_draft(self):
        """§5.1.2: Signed has no way back. action_mark_signed was the only
        thing saying so, and a write went round it."""
        lease = self._lease("LS-W1")
        complete_tenant_file(lease)
        lease.action_approve()
        lease.action_send_for_signature()
        _settle_tenant_file(lease)
        lease.action_mark_signed()
        with self.assertRaises(UserError):
            lease.write({"state": "draft"})
        self.assertEqual(lease.state, "signed")

    def test_terminating_by_write_cannot_strand_the_unit(self):
        """A bare write moved the lease and not the unit, leaving it Occupied
        by a tenancy the system called finished."""
        lease = self._activate(self._lease("LS-W2"))
        with self.assertRaises(UserError):
            lease.write({"state": "terminated"})
        self.assertEqual(lease.state, "active")
        self.assertEqual(lease.unit_id.state, "occupied")
        self.assertEqual(lease.unit_id.current_lease_id, lease)

    def test_a_leasing_user_cannot_release_a_unit_by_writing_its_state(self):
        """BR-018's release is a manager's approval. The context key the
        transition methods set does not make the caller a manager."""
        unit = self.env["c2p.unit"].create({"name": "LS-W3", "building_id": self.building.id})
        agent = self._agent()
        with self.assertRaises(UserError):
            unit.with_user(agent).write({"state": "available"})
        with self.assertRaises(UserError):
            unit.with_user(agent).with_context(c2p_unit_state_recorded=True).write({"state": "available"})
        self.assertEqual(unit.state, "draft")

    def test_a_unit_state_cannot_be_written_directly(self):
        lease = self._activate(self._lease("LS-W4"))
        unit = lease.unit_id
        with self.assertRaises(UserError):
            unit.write({"state": "available"})
        self.assertEqual(unit.state, "occupied")

    def test_a_blocked_unit_with_a_tenant_cannot_be_let_again(self):
        """BR-001. Blocking records where the unit was; it does not end the
        tenancy. The double-let guard read only the earning states, so a
        second lease activated over the sitting tenant and took the unit."""
        first = self._activate(self._lease("LS-W5"))
        unit = first.unit_id
        unit.action_block()
        second = self.env["c2p.lease"].create(
            {
                "unit_id": unit.id,
                "tenant_id": self.landlord.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": 100000.0,
            }
        )
        with self.assertRaises(UserError) as caught:
            self._activate(second)
        self.assertIn("already taken", str(caught.exception))
        self.assertEqual(unit.current_lease_id, first)


@tagged("post_install", "-at_install")
class TestOperatingModels(TransactionCase):
    """BR-019 / BRD §4.1.2: the field that decides whose money the rent is.

    The defect these cover is not a missing feature. Before BR-019 every
    building was treated as a head lease, so an owner-managed building - which
    has no head lease, and therefore no head_lease_cost - reported the
    landlord's entire tenant rent as this company's gross margin. BRD §6.1
    calls that money "not New Sinclair cash or rental income".
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.landlord = cls.env["res.partner"].create({"name": "OM Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "OM Tenant"})
        plan = cls.env["account.analytic.plan"].create({"name": "Properties"})
        cls.plan = plan

    def _building(self, code, model):
        return self.env["c2p.building"].create(
            {
                "name": f"{code} Tower",
                "code": code,
                "owner_id": self.landlord.id,
                "operating_model": model,
                "analytic_account_id": self.env["account.analytic.account"]
                .create({"name": f"{code} Tower", "plan_id": self.plan.id})
                .id,
            }
        )

    def _let_unit(self, building, name, rent):
        unit = self.env["c2p.unit"].create(
            {
                "name": name,
                "building_id": building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": rent,
                "dewa_no": f"26{abs(hash(name)) % 100000:05d}",
            }
        )
        unit.sudo().action_release()
        lease = self.env["c2p.lease"].create(
            {
                "unit_id": unit.id,
                "tenant_id": self.tenant.id,
                "date_start": "2026-01-01",
                "date_end": "2026-12-31",
                "annual_rent": rent,
                "cheque_count": "1",
            }
        )
        unit._set_state("occupied", current_lease_id=lease.id)
        building.invalidate_recordset()
        return unit

    def test_a_building_defaults_to_head_lease(self):
        """Every building that existed before BR-019 was one."""
        self.assertEqual(self._building("DFL", "head_lease").operating_model, "head_lease")

    def test_owner_managed_rent_is_not_this_company_s_rent(self):
        """The defect, stated as a test."""
        b = self._building("OWM", "owner_management")
        self._let_unit(b, "OWM-101", 120000.0)
        self.assertEqual(b.contracted_rent, 0.0, "Owner-managed rent is not our contracted rent.")
        self.assertEqual(b.managed_rent, 120000.0, "It is rent administered for the landlord.")

    def test_owner_managed_buildings_report_no_margin(self):
        """Before BR-019 this returned the whole tenant rent as margin."""
        b = self._building("OWM2", "owner_management")
        self._let_unit(b, "OWM2-101", 120000.0)
        self.assertEqual(b.gross_margin, 0.0)
        self.assertEqual(b.coverage_ratio, 0.0)
        self.assertEqual(b.breakeven_occupancy, 0.0)

    def test_head_leased_rent_is_this_company_s_rent(self):
        """The other side of the same split: under a head lease it is ours."""
        b = self._building("HDL", "head_lease")
        self._let_unit(b, "HDL-101", 120000.0)
        self.assertEqual(b.contracted_rent, 120000.0)
        self.assertEqual(b.managed_rent, 0.0)

    def test_a_head_lease_cannot_attach_to_an_owner_managed_building(self):
        b = self._building("OWM3", "owner_management")
        with self.assertRaises(ValidationError):
            self.env["c2p.head.lease"].create(
                {
                    "building_id": b.id,
                    "landlord_id": self.landlord.id,
                    "date_start": "2026-01-01",
                    "date_end": "2026-12-31",
                    "annual_amount": 500000.0,
                }
            )

    def test_brokerage_buildings_carry_neither(self):
        """Brokerage earns commission on transactions, not rent on units."""
        b = self._building("BRK", "brokerage")
        self._let_unit(b, "BRK-101", 120000.0)
        self.assertEqual(b.contracted_rent, 0.0)
        self.assertEqual(b.gross_margin, 0.0)
        self.assertEqual(b.managed_rent, 120000.0)
