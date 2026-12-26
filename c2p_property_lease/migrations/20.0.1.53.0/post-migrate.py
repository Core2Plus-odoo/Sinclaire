"""Tell the approvers about the tenancies that were already waiting.

From 20.0.1.53.0 a tenancy sent for approval puts a to-do in front of each
Leasing Director and Leasing Manager (NS-027, BR-072). It is scheduled on the
transition, so a tenancy sent before this version has none - and the tenancies
already waiting are the ones the change was made for. This gives each of them
the to-dos it would have had.

It calls the model's own method and nothing else. That method tells only the
approvers who have not been told, so running this twice adds nothing the second
time, and a tenancy sent between the upgrade and this script is left as it is.

Post, and not pre: the activity type is created by this version's data, which
has loaded by now.

Quiet: the to-dos are created without Odoo's "assigned to you" notification.
An upgrade is not the moment to write to several people at once about work
that is days old. The to-do is in each approver's clock menu when they next
look, and a tenancy sent from now on notifies as any activity does.

Reversal: no row is changed in place, which is why nothing here is captured
with RETURNING. Rows are only added, to `mail.activity`, through the ORM, and
every one is logged by its id with what removes it.
"""

import logging

from odoo import SUPERUSER_ID
from odoo import api

_logger = logging.getLogger(__name__)

APPROVAL_ACTIVITY = "c2p_property_lease.mail_activity_tenancy_approval"


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"mail_activity_quick_update": True})
    waiting = env["c2p.lease"].search([("state", "=", "pending_approval")], order="id")
    if not waiting:
        _logger.info("c2p_property_lease: no tenancy is waiting for approval, nothing to migrate")
        return
    before = set(waiting.activity_search([APPROVAL_ACTIVITY]).ids)
    waiting._tell_the_approvers()
    added = waiting.activity_search([APPROVAL_ACTIVITY]).filtered(lambda a: a.id not in before).sorted("id")
    if not added:
        _logger.info(
            "c2p_property_lease: %s tenanc(ies) waiting for approval, every approver already told, nothing to migrate",
            len(waiting),
        )
        return
    _logger.info(
        "c2p_property_lease: %s tenanc(ies) waiting for approval (ids %s) - added %s approval to-do(s): %s",
        len(waiting),
        ", ".join(str(i) for i in waiting.ids),
        len(added),
        ", ".join(f"(activity {a.id}, tenancy {a.res_id}, user {a.user_id.id})" for a in added),
    )
    _logger.info(
        "c2p_property_lease: to reverse, delete the mail.activity records with id IN (%s)",
        ", ".join(str(i) for i in added.ids),
    )
