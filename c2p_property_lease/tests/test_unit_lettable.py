"""NS-032: a unit is 'lettable' in one place, derived from EMPTY_STATES.

The enquiry's unit picker (its domain) and the availability views both ask the
same question — can this unit be let — and must give the same answer.
`is_lettable` is that one answer, computed from EMPTY_STATES, the set unit.py's
own comment calls the one every screen must agree on. A second state list typed
into the view domain would be the recurring defect in this codebase: two
structures that must agree about a set of values, with nothing asserting it.

`test_every_state_matches_empty_states` walks the whole selection and fails the
moment the compute and EMPTY_STATES disagree.
"""

from odoo.addons.c2p_property_lease.models.unit import EARNING_STATES
from odoo.addons.c2p_property_lease.models.unit import EMPTY_STATES
from odoo.addons.c2p_property_lease.models.unit import UNIT_STATES
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestAUnitIsLettableExactlyInTheEmptyStates(TransactionCase):
    def test_every_state_matches_empty_states(self):
        """Walked over the whole selection via new(), so the state write guard
        (c2p.unit.write refuses state moves) does not get in the way of checking
        a pure derivation. Fails if is_lettable is ever given a hand-typed list
        that drifts from EMPTY_STATES."""
        Unit = self.env["c2p.unit"]
        for state, _label in UNIT_STATES:
            rec = Unit.new({"state": state})
            self.assertEqual(rec.is_lettable, state in EMPTY_STATES, state)

    def test_the_lettable_and_earning_groups_do_not_overlap(self):
        """is_lettable leans on EMPTY and the earning checks on EARNING; a state
        in both would make the availability board and the P&L disagree about it."""
        self.assertFalse(set(EMPTY_STATES) & set(EARNING_STATES))
