#!/usr/bin/env python3
"""Fail when a module's source changed but its manifest version did not.

Odoo.sh upgrades a module on a production push only when the manifest version
is higher than the version recorded in the database. Ship changed code under an
unchanged version and the build restarts with the new Python loaded but the
schema untouched: fields exist in the registry with no column behind them, and
the first read raises

    psycopg2.errors.UndefinedColumn: column account_move.c2p_building_id
    does not exist

which is what happened in production on 2026-09-16 after the underwriting
change added fields and models under an unchanged 19.0.1.0.0.

Nothing in `ruff`, the manifest validator or the install job can see this: the
code is correct, the module installs cleanly into an empty database, and every
test passes. It only breaks when upgrading a database that already holds the
previous version - which is every real deployment.

The version is compared against the **head of the base branch**, not the merge
base, because the head is what the database will hold when the deploy runs.
Comparing against the merge base left a hole that a collision went through on
2026-12-06 - `deploy_floor` carries that history. Newly added migration
directories are checked against the same floor, since a script outside the
upgrade window never runs.

Usage:
    python tools/check_version_bumps.py [--base <ref>]

The base defaults to $GITHUB_BASE_REF (set on pull requests), then origin/main.
Requires enough git history to read the base; in CI, checkout with
fetch-depth: 0. A shallow clone makes the base unreadable and the check skips
itself rather than passing silently on a comparison it could not make.
"""

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NON_ADDON_DIRS = {".git", ".github", "conf", "docs", "tools", ".ruff_cache"}


def git(*args, check=True):
    result = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def parse_version(text):
    """Pull the version out of a manifest's source without importing it."""
    try:
        manifest = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return None
    return manifest.get("version") if isinstance(manifest, dict) else None


def version_tuple(version):
    try:
        return tuple(int(p) for p in version.split("."))
    except (AttributeError, ValueError):
        return None


def addons():
    return sorted(
        p.name
        for p in REPO.iterdir()
        if p.is_dir() and p.name not in NON_ADDON_DIRS and (p / "__manifest__.py").is_file()
    )


def exists(ref):
    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
            cwd=REPO,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def resolve_base(explicit):
    """An explicit --base that cannot be resolved is an error, never a silent
    fall back to main: a typo there would pass the check green while comparing
    against the wrong thing."""
    if explicit:
        for candidate in (explicit, f"origin/{explicit}") if "/" not in explicit else (explicit,):
            if exists(candidate):
                return candidate
        raise SystemExit(f"--base {explicit!r} does not resolve to a commit.")

    for ref in (os.environ.get("GITHUB_BASE_REF"), "origin/main", "main"):
        if not ref:
            continue
        for candidate in (ref, f"origin/{ref}") if "/" not in ref else (ref,):
            if exists(candidate):
                return candidate
    return None


def version_at(ref, addon):
    text = git("show", f"{ref}:{addon}/__manifest__.py", check=False)
    return parse_version(text) if text else None


def deploy_floor(merge_base, base, addon):
    """The version this branch has to beat, and the ref that sets it.

    Comparing against the merge base alone is not enough, and the gap is not
    theoretical - it let a collision through on 2026-12-06. Two branches each
    added a model and each moved c2p_property_lease from 19.0.1.19.0 to
    19.0.1.20.0, independently. The first merged. The second still had a merge
    base from before that, so against the merge base its 19.0.1.20.0 was a
    clean increase and this check passed - while the number it would land on
    main with was the number main already carried. Odoo.sh compares the
    manifest against the version in the database, finds no increase, skips the
    upgrade, and the first read of the new table raises UndefinedColumn. That
    is the 2026-09-16 outage reached from a second direction.

    What the database will hold at deploy time is the head of the base branch,
    so that is the floor. The merge base still matters for a different
    question - whether the author bumped anything at all - so take whichever
    is higher and report which one decided.
    """
    candidates = [
        (version_tuple(version_at(ref, addon)), label, version_at(ref, addon))
        for ref, label in ((merge_base, "the merge base"), (base, f"{base}"))
    ]
    known = [c for c in candidates if c[0] is not None]
    if not known:
        return None, None, None
    return max(known, key=lambda c: c[0])


def migration_versions(ref, addon):
    """The migration directory names present at `ref` (empty if none)."""
    listing = git("ls-tree", "--name-only", f"{ref}:{addon}/migrations", check=False)
    return {line.strip("/") for line in listing.splitlines() if line.strip()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", help="ref to compare against (default: $GITHUB_BASE_REF, then origin/main)")
    args = ap.parse_args(argv)

    base = resolve_base(args.base)
    if base is None:
        print("! no base ref to compare against - skipping the version check.")
        print("  In CI, check out with fetch-depth: 0 so the base branch is available.")
        return 0

    merge_base = git("merge-base", "HEAD", base, check=False) or base
    changed = git("diff", "--name-only", f"{merge_base}...HEAD").splitlines()
    # The merge base answers "which files did this branch touch", and that is
    # all it is used for. It must NOT be the version we compare against: see
    # `deploy_floor`.

    # Uncommitted addon changes are invisible to a commit-range diff, so a run
    # before `git commit` reports a clean pass on work that has not been
    # checked at all. That false pass is how an unbumped module reached a
    # pushed commit here. Fold the working tree in and say so.
    pending = [
        f
        for f in set(git("diff", "--name-only").splitlines() + git("diff", "--name-only", "--cached").splitlines())
        if f
    ]
    if pending:
        print(f"! {len(pending)} uncommitted change(s) included - this is a working-tree check, not a commit check.")
        changed = list(set(changed) | set(pending))

    problems = []
    checked = []
    for addon in addons():
        touched = [f for f in changed if f.startswith(f"{addon}/")]
        if not touched:
            continue

        now = parse_version((REPO / addon / "__manifest__.py").read_text(encoding="utf-8"))
        floor_t, floor_ref, floor = deploy_floor(merge_base, base, addon)
        if floor_t is None:
            checked.append(f"  {addon}: new module at {now}")
            continue

        at_merge_base = version_tuple(version_at(merge_base, addon))
        new_t = version_tuple(now)
        if new_t is None:
            problems.append(f"{addon}: version {now!r} is not a dotted number")
        elif new_t > floor_t:
            checked.append(f"  {addon}: {floor} -> {now}, {len(touched)} file(s) changed (floor: {floor_ref})")
        elif new_t == at_merge_base:
            files = ", ".join(sorted(touched)[:3]) + (" ..." if len(touched) > 3 else "")
            problems.append(
                f"{addon}: {len(touched)} file(s) changed but version is still {now} "
                f"- an Odoo.sh deploy will NOT upgrade it, so any schema change is "
                f"left unapplied.\n      changed: {files}"
            )
        elif new_t == floor_t:
            problems.append(
                f"{addon}: version {now} is already what {floor_ref} carries, so an "
                f"Odoo.sh deploy sees no increase and skips the upgrade. Another "
                f"branch reached this number first - bump past it."
            )
        else:
            problems.append(f"{addon}: version {now} is behind {floor_ref}, which is at {floor}")

        # A migration only runs when the database's version is below the
        # directory's and the new manifest version is at or above it. A
        # directory outside that window is dead code that reads as applied: a
        # script at 19.0.1.15.0 against a base already at 19.0.1.15.0 was
        # written, reviewed and merged on #24 without ever running.
        added_migrations = migration_versions("HEAD", addon) - migration_versions(merge_base, addon)
        for name in sorted(added_migrations):
            mig_t = version_tuple(name)
            if mig_t is None:
                problems.append(f"{addon}: migration directory {name!r} is not a dotted version")
            elif mig_t <= floor_t:
                problems.append(
                    f"{addon}: migration {name} will never run - {floor_ref} is already "
                    f"at {floor}, so no upgrade crosses it. Move it above {floor}."
                )
            elif new_t is not None and mig_t > new_t:
                problems.append(
                    f"{addon}: migration {name} is above the manifest version {now}, so "
                    f"the upgrade stops before reaching it. Lower it, or raise the manifest."
                )

    if checked:
        print(f"Version check against {base}:")
        for line in checked:
            print(line)

    if problems:
        print("\nVersion bump missing:")
        for p in problems:
            print(f"  ! {p}")
        print(
            "\nBump the manifest version: 19.0.<major>.<minor>.<patch>, the last "
            "segment for a fix, the middle one for new behaviour. A data-only or "
            "comment-only change still needs one if it must reach an existing database."
        )
        return 1

    if not checked:
        print(f"Version check against {base}: no addon source changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
