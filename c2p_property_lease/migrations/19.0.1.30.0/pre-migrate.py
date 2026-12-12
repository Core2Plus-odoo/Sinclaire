"""Carry the rent-free period from days into months before it is recomputed.

`free_period_days` was a plain Integer that nothing read. This version makes
the rent-free period drive the landlord's annualised cost, and it does so in
**months**, because the client's management-contract list divides by months and
carries halves - 39, 40, 40.5, 41.5 - and because their cheque schedule takes
the grace as gaps between instalments rather than a rent-free stretch at the
front. BRD §4.1.1 names the period in days, so `free_period_days` stays and is
now derived from `grace_months`; one stored fact, one derivation.

That derivation is the hazard this script exists for. Once `free_period_days`
is a stored compute, the upgrade recomputes it from `grace_months` - which is
new, and therefore zero - and every existing day value is silently overwritten
with 0. No error, no trace, and the rent-free period of every head lease on the
database quietly becomes nothing.

So the column is created and populated **here**, in pre-migrate, before the
registry loads the new field definitions. Odoo then finds `grace_months`
already present and leaves the values alone, and `free_period_days` recomputes
from them back to roughly what it held.

Roughly, and not exactly: 30 days becomes 0.99 months and recomputes to 30, but
45 days becomes 1.48 and recomputes to 45 while 46 becomes 1.51 and recomputes
to 46 - the round trip is stable to the day, but a value that was only ever
decorative is now load-bearing, and the months are a better record of what the
agreement said than the days were. Whether the agreements state the grace in
months or in days is OD-18, and until that is answered the converted figure is
an estimate standing in for a fact.

Reversal, per CONTRIBUTING.md and the 19.0.1.3.0 script above: this overwrites
nothing, but it does populate a column from which `free_period_days` is then
rebuilt, so the pre-migration day values exist nowhere else afterwards. Every
id and its original day count is logged below, as one statement that restores
both columns.
"""

import logging

_logger = logging.getLogger(__name__)

# 365/12, the client's own ratio: their rent rolls prorate a part period as
# annual/365*days, so a month is a twelfth of 365 days and not a flat 30.
DAYS_PER_MONTH = 365.0 / 12.0


def migrate(cr, version):
    if not version:
        return

    # Created here rather than left to the registry, so the UPDATE below runs
    # before anything can recompute free_period_days to zero.
    cr.execute("ALTER TABLE c2p_head_lease ADD COLUMN IF NOT EXISTS grace_months double precision")

    # RETURNING, rather than a SELECT first, so the logged rows are exactly the
    # ones changed - no window in which the two could disagree.
    cr.execute(
        """
        UPDATE c2p_head_lease
           SET grace_months = ROUND((free_period_days / %s)::numeric, 2)
         WHERE COALESCE(free_period_days, 0) <> 0
           AND COALESCE(grace_months, 0) = 0
        RETURNING id, free_period_days
        """,
        (DAYS_PER_MONTH,),
    )
    rows = sorted(cr.fetchall())
    if not rows:
        _logger.info("c2p_property_lease: no head lease carries a rent-free period, nothing to migrate")
        return

    _logger.info(
        "c2p_property_lease: converted the rent-free period on %s head lease(s) from days to months",
        len(rows),
    )
    # One line, however long. A reversal needs every id and its own old value;
    # a truncated list is worse than none, because it reads as complete.
    values = ", ".join(f"({row_id}, {days})" for row_id, days in rows)
    _logger.info(
        "c2p_property_lease: to reverse, run - UPDATE c2p_head_lease AS t "
        "SET grace_months = 0, free_period_days = v.days "
        "FROM (VALUES %s) AS v(id, days) WHERE t.id = v.id;",
        values,
    )
