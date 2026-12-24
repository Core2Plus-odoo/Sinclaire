from odoo import fields
from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    # No accounts are chosen here. Where a security deposit is posted, and
    # where landlord rent is charged, are the accounts on the two products
    # (Security Deposit, Head Lease Rent); how landlord rent is spread is
    # Odoo's own deferred expense setting. Each had a setting of this module
    # until 20.0.1.47.0, beside the place Odoo already keeps it.

    # Who an acquisition is handed to when nobody has said otherwise. The
    # client asked for this by name - their Head of Accounts as the Finance
    # reviewer and their CEO as the approver, every time a building enters the
    # pipeline. Names do not belong in code, and the people will change; the
    # company holds the three defaults and the opportunity copies them when it
    # is created. Each stays a field on the opportunity, so one building can
    # still go to somebody else.
    c2p_acquisition_finance_user_id = fields.Many2one(
        "res.users",
        string="Default Finance Reviewer",
        help="Proposed as the Finance reviewer on every new property opportunity.",
    )
    c2p_acquisition_approver_user_id = fields.Many2one(
        "res.users",
        string="Default Approver",
        help="Proposed as the Senior Management approver on every new property opportunity.",
    )
    c2p_acquisition_admin_user_id = fields.Many2one(
        "res.users",
        string="Default Admin Owner",
        help="Proposed as the Admin / Property Management owner on every new property opportunity.",
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    c2p_acquisition_finance_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_finance_user_id", readonly=False
    )
    c2p_acquisition_approver_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_approver_user_id", readonly=False
    )
    c2p_acquisition_admin_user_id = fields.Many2one(related="company_id.c2p_acquisition_admin_user_id", readonly=False)
