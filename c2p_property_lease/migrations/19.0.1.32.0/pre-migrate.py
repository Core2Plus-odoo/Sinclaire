"""Record which opportunities were ticked "documents collected" by hand.

Until this version `documents_complete` was a plain Boolean anyone could
tick. It is now derived from the owner's document checklist (BR-038), so the
upgrade recomputes it and every hand-set True becomes False - correctly, since
nothing behind those ticks was ever attached or checked.

The tick was still somebody's statement that the pack was in hand, and after
the recompute it exists nowhere. So this script only reads: it logs the ids
that held True, which is the whole of what is lost. Nothing is changed here;
there is nothing to reverse.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        SELECT column_name FROM information_schema.columns
         WHERE table_name = 'c2p_property_opportunity' AND column_name = 'documents_complete'
        """
    )
    if not cr.fetchall():
        return
    cr.execute("SELECT id FROM c2p_property_opportunity WHERE documents_complete IS TRUE ORDER BY id")
    ids = [row[0] for row in cr.fetchall()]
    _logger.info(
        "BR-038: %d opportunities were marked 'Owner's Documents Collected' by hand before the "
        "checklist replaced the tick. Their ids: %s",
        len(ids),
        ids,
    )
