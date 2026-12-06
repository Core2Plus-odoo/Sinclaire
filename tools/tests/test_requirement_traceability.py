"""The traceability gap must shrink and must never grow.

`check_requirement_traceability.py` carries a list of requirements that claim
Built while no test names them. The list exists because flipping the rule
straight to blocking would have failed the build on work that is genuinely
done — the six were each inspected and found implemented.

A tolerated-exceptions list without a ratchet is just a way of never fixing
anything, so the high-water mark below is asserted. Adding an id costs an edit
here as well as there, and shows up in the diff as what it is.

Runs without Odoo.
"""

import unittest

from tools.check_requirement_traceability import KNOWN_UNTRACEABLE
from tools.check_requirement_traceability import built_requirements
from tools.check_requirement_traceability import ids_named_in_tests
from tools.check_requirement_traceability import main

# Measured by the NS-000 baseline verification, 2026-12-06. Lower this when
# the list shrinks; never raise it.
HIGH_WATER_MARK = 6


class TestTheRatchetOnlyTurnsOneWay(unittest.TestCase):
    def test_the_known_gap_has_not_grown(self):
        self.assertLessEqual(
            len(KNOWN_UNTRACEABLE),
            HIGH_WATER_MARK,
            "The traceability exception list has grown. A new Built claim with no test "
            "naming it should get a test, not an entry here.",
        )

    def test_the_mark_matches_the_list_when_it_shrinks(self):
        """Shrinking the list without lowering the mark leaves a gap that the
        next person can quietly fill back up."""
        self.assertEqual(
            len(KNOWN_UNTRACEABLE),
            HIGH_WATER_MARK,
            "KNOWN_UNTRACEABLE and HIGH_WATER_MARK disagree. If you removed an id, "
            "lower the mark in the same commit so the ratchet holds at the new level.",
        )

    def test_every_listed_id_still_claims_built(self):
        """An id that is no longer Built does not belong on the list, and
        leaving it there hides the fact that the gap closed."""
        built = built_requirements()
        self.assertEqual(
            sorted(KNOWN_UNTRACEABLE - built),
            [],
            "These are listed as untraceable Built claims but no longer claim Built.",
        )

    def test_no_listed_id_is_already_covered(self):
        """If a test now names one of these, the entry is stale."""
        self.assertEqual(
            sorted(KNOWN_UNTRACEABLE & ids_named_in_tests()),
            [],
            "A test now names these, so they should come off the list and the mark drop.",
        )


class TestTheCheckItself(unittest.TestCase):
    def test_it_passes_against_the_repository_as_it_stands(self):
        """The ratchet has to be green today or it is not a gate, it is a
        permanently red check that everyone learns to ignore."""
        self.assertEqual(main(), 0)

    def test_built_requirements_are_actually_found(self):
        """Guards the parse: a matrix format change that silently matched no
        rows would make every other assertion here vacuous."""
        self.assertGreater(len(built_requirements()), 10)


if __name__ == "__main__":
    unittest.main()
