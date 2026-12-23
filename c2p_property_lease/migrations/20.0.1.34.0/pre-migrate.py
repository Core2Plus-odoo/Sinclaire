"""An opportunity that was Converted is now Handed Over.

20.0.1.34.0 follows the client's Business Development workflow, which has a
stage after the building exists: it is handed over, its units are counted and
its snags are listed. `converted` - the old end of the record - is replaced by
`handover` and `handed_over`.

An opportunity converted before this version has a building that has been
operated for however long it has been since. Putting it in Handover In
Progress would ask somebody to confirm an inventory and record keys for a
building that was taken on months ago, so it goes to the end.

Runs before the registry loads, because `stage` is a stored field computed
from `state` and a row still saying `converted` has no stage to be given.

Reversal: every id moved is logged in one statement that puts it back.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return

    # RETURNING, rather than a SELECT first, so the logged rows are exactly the
    # ones changed - no window in which the two could disagree.
    cr.execute(
        """
        UPDATE c2p_property_opportunity
           SET state = 'handed_over'
         WHERE state = 'converted'
        RETURNING id
        """
    )
    ids = sorted(row[0] for row in cr.fetchall())
    if not ids:
        _logger.info("c2p_property_lease: no opportunity was in Converted, nothing to migrate")
        return

    _logger.info("c2p_property_lease: moved %s converted opportunit(ies) to Handed Over", len(ids))
    # One line, however long: a truncated list reads as complete.
    _logger.info(
        "c2p_property_lease: to reverse, run - UPDATE c2p_property_opportunity SET state = 'converted' WHERE id IN (%s);",
        ", ".join(str(i) for i in ids),
    )
