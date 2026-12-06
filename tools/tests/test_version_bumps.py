"""`check_version_bumps.py` must compare against the base branch HEAD.

The gate exists to stop changed code reaching a database under a version that
database already holds, because Odoo.sh then skips the upgrade and the first
read of a new column raises `UndefinedColumn` - the 2026-09-16 production
outage.

It had a hole. The version was compared against the *merge base* rather than
the head of the base branch, so a branch that `main` had caught up to still
looked like an increase. On 2026-12-06 two branches independently moved
`c2p_property_lease` from 19.0.1.19.0 to 19.0.1.20.0; the first merged, the
second still passed this check while carrying the number `main` already had.
`test_a_version_main_has_already_reached_is_refused` is that exact history, and
it fails against the old one-line comparison.

These build real git repositories in a temp directory and run the checker as a
subprocess, because the thing under test is its reading of git history, not a
pure function. The checker locates the repo from its own `__file__`, so each
fixture gets a copy of the script at the path it expects.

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
CHECKER = REPO / "tools" / "check_version_bumps.py"

MANIFEST = """\
{{
    "name": "Demo Addon",
    "version": "{version}",
    "license": "LGPL-3",
    "depends": ["base"],
    "data": [],
}}
"""


class VersionGateFixture(unittest.TestCase):
    """A throwaway repo with one addon, on a `main` plus a feature branch."""

    addon = "demo_addon"

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="version-gate-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "tools").mkdir()
        shutil.copy(CHECKER, self.dir / "tools" / "check_version_bumps.py")
        (self.dir / self.addon).mkdir()

        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Version Gate Test")
        self.write_manifest("19.0.1.19.0")
        self.write_model("the first model")
        self.commit("the addon as main has it")

    # ------------------------------------------------------------- utilities
    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def write_manifest(self, version):
        (self.dir / self.addon / "__manifest__.py").write_text(MANIFEST.format(version=version), encoding="utf-8")

    def write_model(self, marker):
        """Any source change at all - the gate only needs the file to differ."""
        (self.dir / self.addon / "models.py").write_text(f"# {marker}\n", encoding="utf-8")

    def add_migration(self, version):
        path = self.dir / self.addon / "migrations" / version
        path.mkdir(parents=True)
        (path / "pre-migrate.py").write_text("def migrate(cr, version):\n    pass\n", encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_checker(self, base="main"):
        """Returns (exit code, combined output)."""
        env = dict(os.environ)
        env.pop("GITHUB_BASE_REF", None)
        result = subprocess.run(
            [sys.executable, "tools/check_version_bumps.py", "--base", base],
            cwd=self.dir,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        return result.returncode, result.stdout + result.stderr

    def branch_and_change(self, version, marker="a change on the branch"):
        self.git("checkout", "-q", "-b", "feature")
        self.write_manifest(version)
        self.write_model(marker)
        self.commit("the branch's own work")

    def advance_main(self, version, marker="another branch's work, now merged"):
        """What the other branch landing on main looks like from here."""
        here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("checkout", "-q", "main")
        self.write_manifest(version)
        self.write_model(marker)
        self.commit("the other branch, merged to main")
        self.git("checkout", "-q", here)


class TestTheGateStillCatchesWhatItAlwaysDid(VersionGateFixture):
    def test_a_source_change_with_no_bump_at_all_is_refused(self):
        self.branch_and_change("19.0.1.19.0")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("will NOT upgrade it", out)

    def test_a_proper_bump_above_main_passes(self):
        self.branch_and_change("19.0.1.20.0")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_a_version_that_went_backwards_is_refused(self):
        """Asserts the refusal, not its wording. The wording changed with the
        base-head fix, and a test pinned to the old phrasing would have failed
        here while the behaviour was intact - which says nothing useful."""
        self.branch_and_change("19.0.1.18.0")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)

    def test_an_untouched_addon_is_not_reported(self):
        self.git("checkout", "-q", "-b", "feature")
        (self.dir / "README.md").write_text("docs only\n", encoding="utf-8")
        self.commit("a change outside any addon")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)
        self.assertIn("no addon source changed", out)


class TestTheBaseBranchHeadIsTheFloor(VersionGateFixture):
    """The hole this class exists to close.

    Each of these passes against the old merge-base comparison, because the
    merge base predates main moving. That is the bug.
    """

    def test_a_version_main_has_already_reached_is_refused(self):
        """2026-12-06, exactly: both branches chose 19.0.1.20.0."""
        self.branch_and_change("19.0.1.20.0")
        self.advance_main("19.0.1.20.0")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("already what", out)
        self.assertIn("skips the upgrade", out)

    def test_a_version_below_main_is_refused_even_when_above_the_merge_base(self):
        """A bump that was an increase when it was written, and no longer is."""
        self.branch_and_change("19.0.1.20.0")
        self.advance_main("19.0.1.21.0")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("behind", out)

    def test_a_bump_past_where_main_got_to_passes(self):
        """The fix for the above: renumber above the base branch, not the
        merge base. This is what landing #33 required."""
        self.branch_and_change("19.0.1.20.0")
        self.advance_main("19.0.1.20.0")
        self.write_manifest("19.0.1.21.0")
        self.commit("renumber above main")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_the_floor_names_which_ref_decided_it(self):
        """A failure that does not say what it compared against sends the
        reader to the wrong history."""
        self.branch_and_change("19.0.1.20.0")
        self.advance_main("19.0.1.20.0")
        _code, out = self.run_checker()
        self.assertIn("main", out)


class TestMigrationsThatCouldNeverRun(VersionGateFixture):
    """A migration runs only when the database's version is below the
    directory's and the new manifest version is at or above it. Outside that
    window the script is dead code that reads as applied - #24 merged one."""

    def test_a_migration_at_or_below_the_base_branch_is_refused(self):
        self.branch_and_change("19.0.1.21.0")
        self.add_migration("19.0.1.20.0")
        self.commit("a migration that main has already passed")
        self.advance_main("19.0.1.20.0")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("will never run", out)

    def test_a_migration_above_the_manifest_version_is_refused(self):
        self.branch_and_change("19.0.1.20.0")
        self.add_migration("19.0.1.22.0")
        self.commit("a migration the upgrade stops short of")
        code, out = self.run_checker()
        self.assertEqual(code, 1, out)
        self.assertIn("above the manifest version", out)

    def test_a_migration_inside_the_window_passes(self):
        self.branch_and_change("19.0.1.21.0")
        self.add_migration("19.0.1.21.0")
        self.commit("a migration the upgrade reaches")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)

    def test_a_migration_already_on_the_base_branch_is_left_alone(self):
        """Only directories this branch ADDS are judged; the ones already
        applied in production are none of this check's business."""
        self.add_migration("19.0.1.3.0")
        self.commit("a migration that shipped long ago")
        self.branch_and_change("19.0.1.20.0")
        code, out = self.run_checker()
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
