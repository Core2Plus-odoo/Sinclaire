"""BR-007: the roles the status matrix depends on, and the one guard that wasn't.

`docs/status_matrix.md` names ten roles across its transition tables. The
module defined two groups, so every approver check in the codebase resolved to
`group_property_manager` — the only manager group that existed. These tests
pin the groups now that they exist, and pin the hierarchy, because an implied
chain that silently breaks is how a CEO loses access to an approval nobody
notices until a release.

`test_approving_off_standard_terms_needs_the_named_role` is the one that
matters. `action_approve` carried a docstring naming BR-072's two roles while
its body enforced nothing: anyone who could edit a lease could approve one.
It fails against the old behaviour.

`TestTheApproversAreTold` is the other half of BR-072 (NS-027). A tenancy sent
for approval changed state and told nobody, so the first one the client sent
waited for people who had no way to know it was there.

Runs in CI only.
"""

import importlib.util
import logging
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user
from odoo.tools.misc import file_path

from ..models.lease import APPROVAL_ACTIVITY

MODULE = "c2p_property_lease"


class _Undo(Exception):
    """Raised inside a savepoint to take back what was only being tried."""


# Every role docs/status_matrix.md names in a transition table, and the group
# that now carries it. Listed here so a role losing its group fails loudly
# rather than falling back to the generic manager.
SPEC_ROLES = {
    "Leasing Agent": "group_leasing_agent",
    "Property Administrator": "group_property_administrator",
    "Reservations Officer": "group_reservations_officer",
    "Facilities Manager": "group_facilities_manager",
    "Credit Controller": "group_credit_controller",
    "Sales / Brokerage Manager": "group_brokerage_manager",
    "Property Manager": "group_property_operations_manager",
    "Leasing Manager": "group_property_manager",
    "Leasing Director": "group_leasing_director",
    "CEO / General Manager": "group_ceo",
}


@tagged("post_install", "-at_install")
class TestRoleGroups(TransactionCase):
    def test_every_role_the_status_matrix_names_has_a_group(self):
        for label, xmlid in SPEC_ROLES.items():
            group = self.env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False)
            self.assertTrue(group, f"{label} has no group ({xmlid})")
            self.assertEqual(group.name, label)

    def test_the_operational_roles_imply_the_base_user(self):
        """Otherwise a leasing agent installs with the module invisible — the
        defect that put admin in the manager group in the first place."""
        base = self.env.ref(f"{MODULE}.group_property_user")
        for xmlid in (
            "group_leasing_agent",
            "group_property_administrator",
            "group_reservations_officer",
            "group_facilities_manager",
            "group_credit_controller",
            "group_brokerage_manager",
        ):
            group = self.env.ref(f"{MODULE}.{xmlid}")
            self.assertIn(base, group.implied_ids, f"{xmlid} does not imply group_property_user")

    def test_the_ceo_reaches_every_manager_role(self):
        """A check written against a specific manager role must still admit
        the CEO, or the final approver needs a second account."""
        ceo = new_test_user(self.env, login="c2p_role_ceo", groups=f"{MODULE}.group_ceo", name="Role CEO")
        for xmlid in (
            "group_leasing_director",
            "group_property_manager",
            "group_property_operations_manager",
            "group_brokerage_manager",
            "group_credit_controller",
            "group_property_administrator",
            "group_facilities_manager",
        ):
            self.assertTrue(ceo.has_group(f"{MODULE}.{xmlid}"), f"the CEO does not reach {xmlid}")

    def test_a_leasing_agent_is_not_a_manager(self):
        """The hierarchy runs one way. An agent reaching the manager group
        would quietly widen every approval in the module."""
        agent = new_test_user(
            self.env, login="c2p_role_agent", groups=f"{MODULE}.group_leasing_agent", name="Role Agent"
        )
        self.assertFalse(agent.has_group(f"{MODULE}.group_property_manager"))
        self.assertFalse(agent.has_group(f"{MODULE}.group_ceo"))


@tagged("post_install", "-at_install")
class TestOffStandardTermsApproval(TransactionCase):
    """BR-072, and the guard that was only ever a docstring."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Role Tenant"})
        cls.landlord = cls.env["res.partner"].create({"name": "Role Landlord"})
        plan = cls.env["account.analytic.plan"].create({"name": "Role Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Role Tower",
                "code": "ROL",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Role Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.agent = new_test_user(
            cls.env, login="c2p_role_la", groups=f"{MODULE}.group_leasing_agent", name="Role Leasing Agent"
        )
        cls.manager = new_test_user(
            cls.env, login="c2p_role_lm", groups=f"{MODULE}.group_property_manager", name="Role Leasing Manager"
        )
        cls.director = new_test_user(
            cls.env, login="c2p_role_ld", groups=f"{MODULE}.group_leasing_director", name="Role Leasing Director"
        )

    _seq = 0

    def _lease(self):
        type(self)._seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"ROL-{self._seq:03d}",
                "building_id": self.building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 900.0,
                "market_rent": 100000.0,
                "dewa_no": "2200003",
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

    def test_approving_off_standard_terms_needs_the_named_role(self):
        """The regression. Before this, action_approve enforced nothing while
        its docstring named two roles."""
        lease = self._lease()
        with self.assertRaises(UserError):
            lease.with_user(self.agent).action_approve()

    def test_the_leasing_manager_may_approve(self):
        lease = self._lease()
        lease.with_user(self.manager).action_approve()
        self.assertEqual(lease.state, "offered")

    def test_the_leasing_director_may_approve(self):
        """BR-072 names both, so both are tested; a guard that admitted only
        one of them would pass a single-role test."""
        lease = self._lease()
        lease.with_user(self.director).action_approve()
        self.assertEqual(lease.state, "offered")

    def test_the_loader_is_not_subject_to_it(self):
        """env.su covers migration and the data load, as it does for every
        other guard in this module."""
        lease = self._lease()
        lease.sudo().action_approve()
        self.assertEqual(lease.state, "offered")


@tagged("post_install", "-at_install")
class TestTheApproversAreTold(TransactionCase):
    """BR-072's hand-off: a tenancy waiting for approval is in front of the
    people who may approve it, and stops being once somebody has decided.

    These fail against main at ad71ec5, where Submit for Approval moved the
    state and scheduled nothing; the first tenancy the client sent, on
    25 December 2026, waited that way. The exceptions pass on both and say so.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tenant = cls.env["res.partner"].create({"name": "Told Tenant"})
        cls.landlord = cls.env["res.partner"].create({"name": "Told Landlord"})
        plan = cls.env["account.analytic.plan"].create({"name": "Told Properties"})
        cls.building = cls.env["c2p.building"].create(
            {
                "name": "Told Tower",
                "code": "TLD",
                "owner_id": cls.landlord.id,
                "analytic_account_id": cls.env["account.analytic.account"]
                .create({"name": "Told Tower", "plan_id": plan.id})
                .id,
            }
        )
        cls.agent = new_test_user(
            cls.env, login="c2p_told_la", groups=f"{MODULE}.group_leasing_agent", name="Told Leasing Agent"
        )
        cls.manager = new_test_user(
            cls.env, login="c2p_told_lm", groups=f"{MODULE}.group_property_manager", name="Told Leasing Manager"
        )
        cls.director = new_test_user(
            cls.env, login="c2p_told_ld", groups=f"{MODULE}.group_leasing_director", name="Told Leasing Director"
        )
        cls.approval = cls.env.ref(APPROVAL_ACTIVITY)

    _seq = 0

    def _lease(self):
        type(self)._seq += 1
        unit = self.env["c2p.unit"].create(
            {
                "name": f"TLD-{self._seq:03d}",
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

    def _sent(self):
        lease = self._lease()
        lease.with_user(self.agent).action_submit_for_approval()
        return lease

    def _todos(self, lease):
        """Every approval to-do on the tenancy, open or done. Read as the
        superuser: what exists, not what one user may see."""
        return (
            self.env["mail.activity"]
            .with_context(active_test=False)
            .search(
                [
                    ("res_model", "=", "c2p.lease"),
                    ("res_id", "=", lease.id),
                    ("activity_type_id", "=", self.approval.id),
                ]
            )
        )

    def _waiting_on(self, lease):
        return self._todos(lease).filtered("active").user_id

    def test_a_tenancy_sent_for_approval_is_put_in_front_of_both_roles(self):
        """The regression. The state moved to Pending Approval and nobody who
        could approve was told."""
        waiting_on = self._waiting_on(self._sent())
        self.assertIn(self.manager, waiting_on)
        self.assertIn(self.director, waiting_on)

    def test_the_person_who_sent_it_is_not_asked_to_approve_it(self):
        """An agent cannot approve, so a to-do for the agent would be one
        nobody can do. Passes on the old code, where nobody was told anything;
        it is here for the day somebody tells everyone on the record."""
        self.assertNotIn(self.agent, self._waiting_on(self._sent()))

    def test_whoever_is_told_is_whoever_may_approve(self):
        """Walks every internal user and asks the approval itself. A list of
        people told that was typed apart from the list of people allowed is
        the defect CLAUDE.md is about: somebody allowed to approve what they
        are never shown, or shown what they are then refused."""
        lease = self._sent()
        waiting_on = self._waiting_on(lease)
        users = self.env["res.users"].search([("share", "=", False)])
        self.assertGreaterEqual(len(users), 3)
        for user in users:
            try:
                with self.env.cr.savepoint():
                    lease.with_user(user).action_approve()
                    raise _Undo
            except UserError:
                allowed = False
            except _Undo:
                allowed = True
            self.env.invalidate_all()
            self.assertEqual(lease.state, "pending_approval")
            self.assertEqual(user in waiting_on, allowed, user.login)

    def test_each_approver_is_told_once(self):
        """Telling is safe to repeat, which is what the upgrade script relies
        on: it calls the same method over tenancies already waiting."""
        lease = self._sent()
        before = self._todos(lease)
        lease._tell_the_approvers()
        lease._tell_the_approvers()
        self.assertEqual(self._todos(lease), before)
        self.assertEqual(len(before), len(before.user_id))

    def _manager_of_another_company(self):
        other = self.env["res.company"].create({"name": "Told Other Co"})
        return new_test_user(
            self.env,
            login="c2p_told_lm_other",
            groups=f"{MODULE}.group_property_manager",
            name="Told Other Manager",
            company_id=other.id,
            company_ids=[(6, 0, other.ids)],
        )

    def test_a_manager_of_another_company_is_not_told(self):
        """Told means able to open it. The record rules decide that, not a
        company compared a second time in this module. Passes on the old code
        for the same reason as the agent's test above."""
        outsider = self._manager_of_another_company()
        self.assertNotIn(outsider, self._waiting_on(self._sent()))

    def test_a_manager_of_another_company_does_not_stop_the_tenancy_being_sent(self):
        """A browser session names the sender's companies in its context, and
        Odoo refuses to work as a user under a company that user is not in.
        Asking "can this approver open it" inside the sender's context
        therefore raised, and nobody could send a tenancy at all once a manager
        of another company existed. Found by reading, before it shipped: the
        suite's own context names no company, so no other test here meets it."""
        outsider = self._manager_of_another_company()
        lease = self._lease()
        in_a_session = lease.with_user(self.agent).with_context(allowed_company_ids=self.env.company.ids)
        in_a_session.action_submit_for_approval()
        self.assertEqual(lease.state, "pending_approval")
        self.assertIn(self.manager, self._waiting_on(lease))
        self.assertNotIn(outsider, self._waiting_on(lease))

    def test_approving_closes_it_for_everyone(self):
        """Done for the one who decided, gone for the rest. A to-do left open
        on a decision already taken is how a list stops being read."""
        lease = self._sent()
        lease.with_user(self.manager).action_approve()
        self.assertEqual(lease.state, "offered")
        todos = self._todos(lease)
        self.assertFalse(todos.filtered("active"))
        self.assertEqual(todos.user_id, self.manager)
        self.assertTrue(todos.date_done)

    def test_cancelling_takes_it_off_every_list(self):
        """The agent who cancels is not an approver and has no to-do of their
        own; the approvers' still have to go."""
        lease = self._sent()
        self.assertTrue(self._todos(lease))
        lease.with_user(self.agent).action_cancel()
        self.assertEqual(lease.state, "cancelled")
        self.assertFalse(self._todos(lease))

    def _upgrade_script(self):
        script = file_path(f"{MODULE}/migrations/20.0.1.53.0/post-migrate.py")
        spec = importlib.util.spec_from_file_location("_c2p_mig_20_0_1_53_0", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_upgrade_gives_a_tenancy_already_waiting_its_to_dos(self):
        """20.0.1.53.0's script, run as Odoo runs it. A tenancy sent before
        this version has no to-do; afterwards each approver has one, the log
        names every row it added, and a second run adds nothing."""
        lease = self._sent()
        self._todos(lease).unlink()
        module = self._upgrade_script()

        with self.assertLogs(module._logger, level=logging.INFO) as captured:
            module.migrate(self.env.cr, "20.0.1.52.0")
        added = self._todos(lease)
        self.assertEqual(added.user_id, lease._approvers())
        self.assertIn(self.manager, added.user_id)
        reversal = [line for line in captured.output if "to reverse" in line]
        self.assertEqual(len(reversal), 1, captured.output)
        for activity in added:
            self.assertRegex(reversal[0].split("IN (")[1], rf"\b{activity.id}\b")

        with self.assertLogs(module._logger, level=logging.INFO) as again:
            module.migrate(self.env.cr, "20.0.1.52.0")
        self.assertEqual(self._todos(lease), added)
        self.assertFalse([line for line in again.output if "to reverse" in line])

    def test_sending_notifies_each_approver_and_the_upgrade_notifies_nobody(self):
        """An upgrade is not the moment several people are written to about
        work that is days old, so the script adds the to-do and sends nothing.
        The first half is here so that the second cannot pass on a database
        where nothing is ever sent."""
        Notification = self.env["mail.notification"]
        before = Notification.search_count([])
        lease = self._sent()
        sent = Notification.search_count([])
        self.assertGreaterEqual(sent - before, 2)
        self._todos(lease).unlink()
        self._upgrade_script().migrate(self.env.cr, "20.0.1.52.0")
        self.assertTrue(self._todos(lease))
        self.assertEqual(Notification.search_count([]), sent)

    def test_a_fresh_install_runs_no_upgrade(self):
        """`version` is empty on an install, where nothing predates the rule."""
        lease = self._sent()
        self._todos(lease).unlink()
        self._upgrade_script().migrate(self.env.cr, None)
        self.assertFalse(self._todos(lease))

    def test_a_to_do_somebody_else_left_on_the_tenancy_survives_the_decision(self):
        """Why the approval has an activity type of its own. Closing it by the
        general To-Do type would take a reminder that is nothing to do with
        the approval. Passes on the old code, which closed nothing."""
        lease = self._sent()
        own = lease.activity_schedule(
            "mail.mail_activity_data_todo", summary="Ring the tenant about the keys", user_id=self.agent.id
        )
        lease.with_user(self.manager).action_approve()
        self.assertTrue(own.exists())
        self.assertTrue(own.active)
