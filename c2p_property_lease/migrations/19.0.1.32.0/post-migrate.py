"""Give every opportunity already in flight the owner's document checklist.

New opportunities build theirs on create. Those created before this version
have none, and a gate with no checklist refuses outright - which would stop
every live acquisition at its next hand-off with nothing to fill in. So the
lines are created here, all at Required, through the same method the form's
button calls.

Only inserts. Reversal is the DELETE logged below, which removes exactly the
lines this script created and nothing a user added afterwards.
"""

# migration-reversal: not-applicable - inserts only; the DELETE in this file is the logged reversal, never executed.
import logging

from odoo import SUPERUSER_ID
from odoo import api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    Check = env["c2p.document.check"]
    before = set(Check.search([]).ids)
    env["c2p.property.opportunity"].with_context(active_test=False).search([]).action_build_checklist()
    created = sorted(set(Check.search([]).ids) - before)
    _logger.info("BR-038: created %d owner's document checklist lines on existing opportunities.", len(created))
    if created:
        _logger.info(
            "BR-038 reversal: DELETE FROM c2p_document_check WHERE id IN (%s);",
            ", ".join(str(i) for i in created),
        )
