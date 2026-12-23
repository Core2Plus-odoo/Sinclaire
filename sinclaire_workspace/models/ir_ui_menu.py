from odoo import Command
from odoo import api
from odoo import models

# Standard apps Sinclair's staff do not work in. They stay installed (the
# property module needs Sales, for one) and administrators still see them.
ADMIN_ONLY_APPS = (
    "sale.sale_menu_root",
    "utm.menu_link_tracker_root",
    "spreadsheet_dashboard.spreadsheet_dashboard_menu_root",
    "base.menu_management",
)


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _sinclaire_hide_unused_apps(self):
        """Restrict ADMIN_ONLY_APPS to administrators.

        Looked up softly, because not every database has every one of them.
        """
        admin = self.env.ref("base.group_system")
        for xmlid in ADMIN_ONLY_APPS:
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu:
                menu.sudo().group_ids = [Command.set(admin.ids)]
