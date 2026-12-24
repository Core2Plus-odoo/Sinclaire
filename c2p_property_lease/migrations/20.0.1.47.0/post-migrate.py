"""Carry the tenant deposit account from this module's setting to the product.

Until 20.0.1.47.0 the account a security deposit is posted to was a setting of
this module. Odoo already has the place for it - the income account of the
product on the invoice line - so the deposit is now a product and the setting
is gone. A database that had chosen an account keeps its choice: each
company's account is copied onto the Security Deposit product here.

Post, and not pre: the product is created by this version's data, which has
loaded by now. The setting's column is still in the table, because Odoo drops
the columns of removed fields only once every module has been upgraded.

The three landlord rent settings removed in the same version are not carried
anywhere. They fed entries this module no longer makes; where landlord rent is
charged is now the Head Lease Rent product's expense account and Odoo's own
deferred expense setting, and neither can be derived from the old choices.

Reversal: nothing is overwritten. The product is new, and a company that
already has an account on it is left alone. Every account set is logged with
its company; to undo one, clear the product's income account for that company.
"""

import logging

from odoo import SUPERUSER_ID
from odoo import api

_logger = logging.getLogger(__name__)

COLUMN = "c2p_tenant_deposit_account_id"


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'res_company' AND column_name = %s",
        (COLUMN,),
    )
    if not cr.fetchall():
        _logger.info("c2p_property_lease: no tenant deposit setting in this database, nothing to carry over")
        return
    cr.execute(f"SELECT id, {COLUMN} FROM res_company WHERE {COLUMN} IS NOT NULL ORDER BY id")
    chosen = cr.fetchall()
    if not chosen:
        _logger.info("c2p_property_lease: no company had chosen a tenant deposit account, nothing to carry over")
        return

    env = api.Environment(cr, SUPERUSER_ID, {})
    product = env.ref("c2p_property_lease.product_security_deposit", raise_if_not_found=False)
    if not product:
        _logger.warning(
            "c2p_property_lease: the Security Deposit product is missing, so the tenant deposit account "
            "of %s compan(ies) was not carried over: %s",
            len(chosen),
            ", ".join(f"(company {company}, account {account})" for company, account in chosen),
        )
        return
    for company_id, account_id in chosen:
        for_company = product.with_company(company_id)
        if for_company.property_account_income_id:
            _logger.info(
                "c2p_property_lease: company %s already has an income account on the Security Deposit "
                "product, left alone (its setting was account %s)",
                company_id,
                account_id,
            )
            continue
        for_company.property_account_income_id = account_id
        _logger.info(
            "c2p_property_lease: company %s - Security Deposit product (template %s) now posts to account %s, "
            "carried from the removed setting; to reverse, clear that product's income account for company %s",
            company_id,
            product.id,
            account_id,
            company_id,
        )
