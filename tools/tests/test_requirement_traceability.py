"""The Status column and the tests must agree, both ways, and the gaps must shrink.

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
from unittest import mock

from tools import check_requirement_traceability as checker
from tools.check_requirement_traceability import KNOWN_UNCLAIMED
from tools.check_requirement_traceability import KNOWN_UNTRACEABLE
from tools.check_requirement_traceability import built_requirements
from tools.check_requirement_traceability import ids_named_in_tests
from tools.check_requirement_traceability import main
from tools.check_requirement_traceability import not_started_requirements

# Measured by the NS-000 baseline verification, 2026-12-06. Lower this when
# the list shrinks; never raise it.
HIGH_WATER_MARK = 6

# Measured on 2026-12-07, when the reverse direction was added. Same rule.
UNCLAIMED_HIGH_WATER_MARK = 5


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


class TestTheRatchetOnTheOtherDirection(unittest.TestCase):
    """Added 2026-12-07, after four merged and tested requirements were found
    still reading Not started."""

    def test_the_known_mentions_have_not_grown(self):
        self.assertLessEqual(
            len(KNOWN_UNCLAIMED),
            UNCLAIMED_HIGH_WATER_MARK,
            "A test now names a requirement the matrix calls Not started. Usually that "
            "means the Status column is behind the code, not that the list needs an entry.",
        )

    def test_the_mark_matches_the_list_when_it_shrinks(self):
        self.assertEqual(len(KNOWN_UNCLAIMED), UNCLAIMED_HIGH_WATER_MARK)

    def test_every_listed_id_is_still_not_started(self):
        """An id that has since been marked Built or Partial does not belong
        on the list, and leaving it there hides that the drift was fixed."""
        self.assertEqual(sorted(KNOWN_UNCLAIMED - not_started_requirements()), [])

    def test_the_two_lists_do_not_overlap(self):
        """A row cannot be both a Built claim with no test and a Not started
        row that a test names. An id in both means the matrix was misparsed."""
        self.assertEqual(sorted(KNOWN_UNCLAIMED & KNOWN_UNTRACEABLE), [])


class TestTheCheckItself(unittest.TestCase):
    def test_it_passes_against_the_repository_as_it_stands(self):
        """The ratchet has to be green today or it is not a gate, it is a
        permanently red check that everyone learns to ignore."""
        self.assertEqual(main(), 0)

    def test_built_requirements_are_actually_found(self):
        """Guards the parse: a matrix format change that silently matched no
        rows would make every other assertion here vacuous."""
        self.assertGreater(len(built_requirements()), 10)

    def test_not_started_requirements_are_actually_found(self):
        """The same guard for the reverse direction. An em dash that stopped
        matching would make the new check pass by finding nothing."""
        self.assertGreater(len(not_started_requirements()), 50)

    def _matrix_with(self, text, extra=""):
        """Run the checker against a hand-written matrix.

        CLAUDE.md: a test written against a bug makes the bug permanent unless
        it fails against the old behaviour. The old behaviour is this file
        before the reverse check existed, and the fixture below is the exact
        drift that was live on main — a row with a dedicated test file reading
        Not started — so it reproduces it rather than describing it.
        """
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            matrix = Path(tmp) / "matrix.md"
            matrix.write_text(text + extra, encoding="utf-8")
            with mock.patch.object(checker, "MATRIX", matrix):
                return main()

    def test_it_catches_a_tested_requirement_left_at_not_started(self):
        """BR-045's shape: a dedicated test names it and the row says —."""
        rows = "\n".join(f"| BR-{n:03d} | 1 | r | Must | Cus | m | a | S2 | Built |" for n in range(1, 30))
        with (
            mock.patch.object(checker, "ids_named_in_tests", lambda: {"BR-045"}),
            mock.patch.object(checker, "KNOWN_UNTRACEABLE", set()),
            mock.patch.object(checker, "KNOWN_UNCLAIMED", set()),
        ):
            self.assertEqual(
                self._matrix_with(rows, "\n| BR-045 | 1 | r | Must | Cus | m | a | S2 | — |\n"),
                1,
                "the reverse check did not fire on a Not started row that a test names",
            )

    def test_it_passes_once_that_row_is_marked_built(self):
        """The same fixture with the Status column corrected. Without this the
        test above would also pass against a check that failed on everything."""
        rows = "\n".join(f"| BR-{n:03d} | 1 | r | Must | Cus | m | a | S2 | Built |" for n in range(1, 30))
        named = {"BR-045", *(f"BR-{n:03d}" for n in range(1, 30))}
        with (
            mock.patch.object(checker, "ids_named_in_tests", lambda: named),
            mock.patch.object(checker, "KNOWN_UNTRACEABLE", set()),
            mock.patch.object(checker, "KNOWN_UNCLAIMED", set()),
        ):
            self.assertEqual(
                self._matrix_with(rows, "\n| BR-045 | 1 | r | Must | Cus | m | a | S2 | Built |\n"),
                0,
            )


if __name__ == "__main__":
    unittest.main()
