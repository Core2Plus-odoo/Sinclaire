"""Give the acquisition hand-offs already open their own activity type.

From 20.0.1.54.0 what a building acquisition leaves with the next person is an
activity type of its own, *Acquisition To-Do*, and moving the building on
closes it (NS-028). Until this version a hand-off was Odoo's general To-Do. The
rule that closes one looks for the new type, so a hand-off left open by an
earlier version would never be closed. This moves each of them to the new
type, and the building's next move then closes it as it closes any other.

Which rows: open, on a building acquisition, of the general To-Do type, and
scheduled by the system rather than added by a person (`automated`). Until
this version `_hand_to` was the only thing in this module that scheduled an
activity on an acquisition, so those are the hand-offs. A to-do somebody added
to a building by hand is not `automated` and is left as it is. A database with
an automation of its own that schedules a general To-Do on acquisitions would
have those moved as well; the rows cannot tell the two apart, and the log
below names every row so that one can be put back.

It closes nothing. Which of a building's open hand-offs is the one still
waited on is not written anywhere - a move that hands to nobody looks, in the
rows, like no move at all - and removing a to-do somebody is waiting for is
worse than leaving one that is over. So they stay until the building next
moves, or until whoever holds one marks it done.

In SQL and not through the ORM, on purpose: an activity's summary, note,
deadline and user are computed from its type, and writing the type through the
ORM recomputes them from whatever the new type then says. The type is the
client's to reword (`noupdate`), and a default summary added to it one day
would have replaced "Cost this property and recommend an annual figure" on
every row here.

Post, and not pre: the activity type is created by this version's data, which
has loaded by now.

Reversal: one column is overwritten in place, so the rows are captured with
RETURNING and logged with the statement that puts the old type back.
"""

import logging

from odoo import SUPERUSER_ID
from odoo import api

_logger = logging.getLogger(__name__)

GENERAL_TODO = "mail.mail_activity_data_todo"
HANDOFF_ACTIVITY = "c2p_property_lease.mail_activity_acquisition_handoff"
ACQUISITION = "c2p.property.opportunity"


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    general = env.ref(GENERAL_TODO, raise_if_not_found=False)
    handoff = env.ref(HANDOFF_ACTIVITY, raise_if_not_found=False)
    if not general or not handoff:
        _logger.warning(
            "c2p_property_lease: activity type missing (general To-Do: %s, Acquisition To-Do: %s), "
            "so no acquisition hand-off was moved to its own type",
            bool(general),
            bool(handoff),
        )
        return
    cr.execute(
        """
        UPDATE mail_activity
           SET activity_type_id = %s
         WHERE res_model = %s
           AND activity_type_id = %s
           AND automated IS TRUE
           AND active IS TRUE
     RETURNING id
        """,
        (handoff.id, ACQUISITION, general.id),
    )
    moved = sorted(row[0] for row in cr.fetchall())
    if not moved:
        _logger.info(
            "c2p_property_lease: no acquisition hand-off is open under the general To-Do type, nothing to migrate"
        )
        return
    # The registry may hold these rows from the data load that ran before this.
    env["mail.activity"].invalidate_model(["activity_type_id"])
    _logger.info(
        "c2p_property_lease: moved %s open acquisition hand-off(s) from activity type %s to %s",
        len(moved),
        general.id,
        handoff.id,
    )
    _logger.info(
        "c2p_property_lease: to reverse, UPDATE mail_activity SET activity_type_id = %s WHERE id IN (%s)",
        general.id,
        ", ".join(str(activity_id) for activity_id in moved),
    )
