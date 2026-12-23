"""NS-015: each role sees the apps it works in."""

from odoo import Command
from odoo.tests.common import TransactionCase
from odoo.tests.common import tagged

from ..models.ir_ui_menu import ADMIN_ONLY_APPS

ACQUISITION = "c2p_property_lease.menu_acquisition_root"
PROPERTY = "c2p_property_lease.menu_property_root"

# role -> (sees Property Acquisition, sees Property)
APPS_BY_ROLE = {
    # the shared base group alone is not a job, so it opens neither app
    "group_property_user": (False, False),
    "group_brokerage_manager": (True, False),
    "group_property_administrator": (True, True),
    "group_finance": (True, True),
    "group_property_manager": (True, True),
    "group_leasing_director": (True, True),
    "group_property_operations_manager": (True, True),
    "group_facilities_manager": (True, True),
    "group_ceo": (True, True),
    "group_leasing_agent": (False, True),
    "group_reservations_officer": (False, True),
    "group_credit_controller": (False, True),
}


@tagged("post_install", "-at_install")
class TestMenusByRole(TransactionCase):
    def _visible(self, group):
        user = self.env["res.users"].create(
            {
                "name": group,
                "login": f"menus_{group}",
                "group_ids": [
                    Command.link(self.env.ref("base.group_user").id),
                    Command.link(self.env.ref(f"c2p_property_lease.{group}").id),
                ],
            }
        )
        return self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()

    def test_each_role_sees_its_own_apps(self):
        for group, expected in APPS_BY_ROLE.items():
            with self.subTest(role=group):
                visible = self._visible(group)
                seen = tuple(self.env.ref(x).id in visible for x in (ACQUISITION, PROPERTY))
                self.assertEqual(seen, expected)

    def test_staff_do_not_see_the_unused_apps(self):
        visible = self._visible("group_ceo")
        for xmlid in ADMIN_ONLY_APPS:
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu:
                with self.subTest(menu=xmlid):
                    self.assertNotIn(menu.id, visible)
