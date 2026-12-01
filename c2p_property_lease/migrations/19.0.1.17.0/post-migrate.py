"""Two backfills the hardening release (19.0.1.17.0) needs on rows that already exist.

1. `has_bounced` on **replaced** cheques. The 19.0.1.12.0 script set the flag
   from `pdc_state = 'bounced'` only - but a Replaced instrument is one that
   bounced and was made good, so every one of them bounced by definition, and
   the Replaced state was already on main when 1.12.0 was written. Those rows
   were left reading "never bounced", which under-counts exactly the bounce
   rate that script existed to make honest. 1.12.0 is not edited instead: a
   database that has recorded it as applied would never run it again.

2. `is_pdc` on **expected** instruments. The flag is a stored compute, and it
   used to read the cheque number alone, so every instrument Generate Expected
   Schedule created - which has no number until the cheque arrives - was
   stored as not a PDC. The compute is fixed in this release, but Odoo does
   not recompute a stored field when only its code changes, so rows written
   under the old rule keep the old answer until something touches them.

post-migrate, not pre-: both columns already exist; this is data, not schema.

Each statement captures its rows with RETURNING and logs the statement that
puts them back - docs/migration_plan.md §8.
"""

import logging

_logger = logging.getLogger(__name__)


def _log_reversal(what, column, ids):
    if not ids:
        _logger.info("c2p_property_lease: no %s to update", what)
        return
    _logger.info("c2p_property_lease: updated %s %s", len(ids), what)
    _logger.info(
        "c2p_property_lease: to reverse, run - UPDATE account_payment SET %s = false WHERE id IN (%s);",
        column,
        ", ".join(str(i) for i in ids),
    )


def migrate(cr, version):
    if not version:
        return

    cr.execute(
        """
        UPDATE account_payment
           SET has_bounced = true
         WHERE pdc_state = 'replaced'
           AND has_bounced IS NOT TRUE
        RETURNING id
        """
    )
    _log_reversal("replaced cheque(s) flagged as ever bounced", "has_bounced", sorted(r[0] for r in cr.fetchall()))

    cr.execute(
        """
        UPDATE account_payment
           SET is_pdc = true
         WHERE pdc_state = 'expected'
           AND (lease_id IS NOT NULL OR head_lease_id IS NOT NULL)
           AND is_pdc IS NOT TRUE
        RETURNING id
        """
    )
    _log_reversal("expected instrument(s) put on the cheque register", "is_pdc", sorted(r[0] for r in cr.fetchall()))
