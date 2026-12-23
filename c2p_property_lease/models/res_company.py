from odoo import fields
from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Who an acquisition is handed to when nobody has said otherwise. The
    # client asked for this by name - their Head of Accounts as the Finance
    # reviewer and their CEO as the approver, every time a building enters the
    # pipeline. Names do not belong in code, and the people will change; the
    # company holds the three defaults and the opportunity copies them when it
    # is created. Each stays a field on the opportunity, so one building can
    # still go to somebody else.
    # The account is finance's to choose: the UAE chart ships none for tenants'
    # deposits, and a code invented here would be a guess in their ledger.
    c2p_tenant_deposit_account_id = fields.Many2one(
        "account.account",
        string="Tenant Deposits Account",
        domain="[('account_type', 'in', ('liability_current', 'liability_non_current'))]",
        help="Security deposits held for tenants. A liability: the money is owed back.",
    )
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

    c2p_tenant_deposit_account_id = fields.Many2one(related="company_id.c2p_tenant_deposit_account_id", readonly=False)
    c2p_acquisition_finance_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_finance_user_id", readonly=False
    )
    c2p_acquisition_approver_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_approver_user_id", readonly=False
    )
    c2p_acquisition_admin_user_id = fields.Many2one(related="company_id.c2p_acquisition_admin_user_id", readonly=False)
