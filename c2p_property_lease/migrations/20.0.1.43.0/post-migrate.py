"""Carry the renamed proof-of-income line to a database that already has it.

The requirement is noupdate data, so the new name in the XML reaches fresh
installs only. The swimlane accepts a labour contract as proof of income and the
old name did not say so. A name the client has since edited is left alone.
"""

import logging

from odoo import SUPERUSER_ID
from odoo import api

_logger = logging.getLogger(__name__)

OLD = "Bank Statements or Salary Certificate"
NEW = "Bank Statements, Salary Certificate or Labour Contract"


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    record = env.ref("c2p_property_lease.doc_req_t_financials", raise_if_not_found=False)
    if record and record.name == OLD:
        record.name = NEW
        _logger.info("Requirement %s renamed; to reverse, set its name back to %r.", record.id, OLD)
