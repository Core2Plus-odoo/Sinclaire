"""`check_decision_ids.py` must resolve every cited `OD-nn` to the register.

The defect it exists for: BR-187 shipped citing `OD-14` and `OD-15` in the
model and the requirement matrix, while the decisions registered for it were
`OD-11` and `OD-12`. Nothing in the repository compared the two, which is the
recurring defect CLAUDE.md names.

`test_a_lettered_heading_defines_the_id_in_brackets` is here for the gate's own
first version rather than for the repository. That version matched only
headings that *opened* with the id, and reported `OD-01` and `OD-02` as
unregistered when both are answered - at `N1` and `C1`, with the BRD's id in
brackets. A gate that cries wolf on correct content gets switched off, so the
bracket form is a property under test, not an incidental detail.

Each case writes a small register and a citing file into a temp directory with
a copy of the checker, because what is under test is how it reads a tree.

Runs without Odoo.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECKER = REPO / "tools" / "check_decision_ids.py"


class DecisionIdFixture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="decision-ids-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "tools").mkdir()
        shutil.copy(CHECKER, self.dir / "tools" / "check_decision_ids.py")
        (self.dir / "docs").mkdir()
        (self.dir / "addon").mkdir()

    def register(self, body):
        (self.dir / "docs" / "decisions_required.md").write_text(f"# Decisions required\n\n{body}\n", encoding="utf-8")

    def cite(self, text, name="addon/models.py"):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_checker(self):
        result = subprocess.run(
            [sys.executable, "tools/check_decision_ids.py"],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
            env=dict(os.environ),
        )
        return result.returncode, result.stdout + result.stderr


class TestResolution(DecisionIdFixture):
    def test_a_cited_id_with_its_own_heading_passes(self):
        self.register("### OD-03. Product eligibility - Open\n\nSomething undecided.")
        self.cite("# OD-03 owes the eligibility rule.\n")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_a_lettered_heading_defines_the_id_in_brackets(self):
        """The register answers some BRD ids under its own lettered entries."""
        self.register("### C1. Owner-management client money - Partly answered (OD-02)\n\nText.")
        self.cite("# Blocked on OD-02.\n")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_a_cited_id_with_no_heading_is_refused(self):
        self.register("### OD-11. Cheque holds: who approves one - Open\n\nText.")
        self.cite("# Who may decide a hold is OD-14.\n")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("OD-14", out)

    def test_the_wrong_number_is_refused_even_when_the_right_one_exists(self):
        """2026-12-06 exactly: OD-11 and OD-12 registered, OD-14 and OD-15 cited."""
        self.register("### OD-11. Who approves - Open\n\nA.\n\n### OD-12. What penalty - Open\n\nB.")
        self.cite("# OD-14 and OD-15 carry these.\n")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("OD-14", out)
        self.assertIn("OD-15", out)

    def test_a_body_mention_does_not_define_an_id(self):
        """OD-11's entry ends by deferring to OD-06. That defers, it does not
        register, and treating it as a definition would hide a real miss."""
        self.register("### OD-11. Who approves - Open\n\nDepends on OD-06, which owes the mapping.")
        self.cite("# Blocked on OD-06.\n")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("OD-06", out)

    def test_registered_but_not_yet_cited_is_reported_and_passes(self):
        """A decision may be logged before the code that depends on it."""
        self.register("### OD-04. Portfolio counts - Partly answered\n\nText.")
        self.cite("# nothing cited here\n")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)
        self.assertIn("OD-04", out)

    def test_several_citations_of_one_missing_id_are_counted(self):
        self.register("### OD-03. Something - Open\n\nText.")
        self.cite("# OD-99\n", name="addon/a.py")
        self.cite("OD-99 again\n", name="docs/b.md")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("2 citation(s)", out)

    def test_a_missing_register_is_an_error_not_a_pass(self):
        """An absent register must never read as 'nothing to check'."""
        self.cite("# OD-03\n")
        code, out = self.run_checker()
        self.assertNotEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
