"""The contractual denominator must never absorb a candidate requirement.

BRD §9.1 makes `docs/requirement_response_matrix.md` the evidence of scope
agreement, and §11.1 fixes the baseline at BR-001..BR-186. BR-187 arrived on
2026-12-06 from the client's own process documents as a candidate for Schedule
1A. The matrix said so in prose, added a whole section explaining it — and then
counted it anyway, so the headline read "187 requirements, BR-001 to BR-187"
and the status table totalled 187.

That is the commercially dangerous version of this repository's recurring
defect. Nobody misreads a paragraph three screens down; everybody reads the
total. An un-agreed requirement sitting inside the contractual denominator is
how scope expands without anyone deciding to expand it.

These exercise `check_requirement_matrix.py` as a subprocess against written
fixtures, because what is under test is how it reads a document.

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
CHECKER = REPO / "tools" / "check_requirement_matrix.py"

HEADER = (
    "| ID | § | Requirement | Pri | Class | Model | Approach | Stage | Status |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
)


def row(rid, status):
    return f"| {rid} | 4.1 | Something required | Must | Cus | `c2p.thing` | An approach | S2 | {status} |\n"


class MatrixFixture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="matrix-baseline-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "tools").mkdir()
        shutil.copy(CHECKER, self.dir / "tools" / "check_requirement_matrix.py")
        (self.dir / "docs").mkdir()

    def write_matrix(self, *, last=186, candidates=(), headline_total=None, headline_last=None, baseline_built=1):
        """A matrix with BR-001..BR-`last` plus any candidate ids given."""
        body = [HEADER]
        for n in range(1, last + 1):
            body.append(row(f"BR-{n:03d}", "Built" if n <= baseline_built else "—"))
        for rid, status in candidates:
            body.append(row(rid, status))

        not_started = last - baseline_built
        summary = (
            "\n## Coverage\n\n| Status | Count |\n| --- | --- |\n"
            f"| Built | {baseline_built} |\n| Partial | 0 |\n| Not started | {not_started} |\n\n"
            f"{headline_total if headline_total is not None else last} requirements, "
            f"BR-001 to BR-{(headline_last if headline_last is not None else last):03d} "
            "with no gaps or duplicates.\n"
        )
        if candidates:
            built = sum(1 for _, s in candidates if s == "Built")
            partial = sum(1 for _, s in candidates if s == "Partial")
            none = len(candidates) - built - partial
            summary += (
                "\n| Status | Count |\n| --- | --- |\n"
                f"| Candidate — Built | {built} |\n"
                f"| Candidate — Partial | {partial} |\n"
                f"| Candidate — Not started | {none} |\n"
            )
        (self.dir / "docs" / "requirement_response_matrix.md").write_text("".join(body) + summary, encoding="utf-8")

    def run_checker(self):
        result = subprocess.run(
            [sys.executable, "tools/check_requirement_matrix.py"],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
            env=dict(os.environ),
        )
        return result.returncode, result.stdout + result.stderr


class TestTheBaselineDenominator(MatrixFixture):
    def test_a_baseline_only_matrix_passes(self):
        self.write_matrix()
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_a_candidate_counted_in_the_headline_is_refused(self):
        """2026-12-06 exactly: BR-187 built, headline says 187."""
        self.write_matrix(candidates=[("BR-187", "Built")], headline_total=187, headline_last=187)
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("must not enter this sentence", out)

    def test_a_candidate_counted_apart_passes(self):
        """The fix: the candidate exists, is counted, and stays outside the
        contractual total."""
        self.write_matrix(candidates=[("BR-187", "Built")])
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_the_headline_range_must_end_at_the_baseline(self):
        """A correct total with a stretched range is still a widened scope."""
        self.write_matrix(candidates=[("BR-187", "Built")], headline_last=187)
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("range ends at BR-187", out)

    def test_a_candidate_folded_into_the_baseline_table_is_refused(self):
        """Counted in the baseline status table rather than the candidate one."""
        self.write_matrix(candidates=[("BR-187", "Built")], baseline_built=1)
        path = self.dir / "docs" / "requirement_response_matrix.md"
        path.write_text(path.read_text().replace("| Candidate — Built | 1 |", "| Candidate — Built | 0 |"), "utf-8")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("Candidate Built", out)

    def test_a_missing_headline_is_refused(self):
        """Deleting the sentence must not be a way to pass the check."""
        self.write_matrix()
        path = self.dir / "docs" / "requirement_response_matrix.md"
        path.write_text(path.read_text().replace("186 requirements, BR-001 to BR-186", "Lots of requirements"), "utf-8")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("headline", out)

    def test_a_declared_zero_with_no_rows_is_allowed(self):
        """`report_catalogue.md` carries `Built = 0` honestly; a reverse check
        that forbade it would fail a correct document."""
        self.write_matrix(baseline_built=0)
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
