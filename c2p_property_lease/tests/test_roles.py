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

Runs in CI only.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

MODULE = "c2p_property_lease"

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
