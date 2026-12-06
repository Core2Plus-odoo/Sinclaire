#!/usr/bin/env python3
"""Fail when an `OD-nn` cited anywhere is not defined in the decisions register.

CLAUDE.md's rule for a policy the BRD does not settle is to log it in
`docs/decisions_required.md` as an `OD-nn` and build the mechanism without
inventing the value. That only works while the citation and the register agree
about which number means which decision, and nothing checked that they did.

They had already drifted. BR-187 shipped on 2026-12-06 citing `OD-14` for the
approver role and `OD-15` for the penalty policy, in three places in
`cheque_hold_request.py` and once in the requirement matrix, while the
decisions actually registered for it were `OD-11` and `OD-12`. Both numbers
read as deliberate, both survived review, and a reader following either one
landed nowhere.

This is the defect CLAUDE.md names - two structures that must agree about a
set of values, with nothing asserting that they do - so the fix is not only
to renumber the citations but to make a dangling one fail the build.

A number that is registered but not yet cited is fine and is only listed: a
decision can be logged before the code that depends on it exists.

Usage:
    python tools/check_decision_ids.py
"""

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REGISTER = REPO / "docs" / "decisions_required.md"

# A decision is *defined* by a heading that carries its id, in either of the
# two forms the register actually uses:
#
#     ### OD-03. Product eligibility and commercial rules - Open
#     ### C1. Owner-management client money - Partly answered (OD-02)
#
# The second form matters. The BRD's own §11 table numbers decisions OD-01
# upward, and several of those are answered under this register's own
# lettered entries, with the BRD id in brackets. A first version of this
# check matched only the first form and reported OD-01 and OD-02 as missing
# when both are answered, at N1 and C1. Reading a heading's whole line is the
# difference between a gate and a nuisance.
#
# Only heading lines count. The register discusses other decisions inside an
# entry's body - OD-11 ends by deferring to OD-06 - and a body mention must
# not pass as a definition.
HEADING = re.compile(r"^#+\s+.*$", re.MULTILINE)
CITATION = re.compile(r"\bOD-\d+\b")

SEARCHED_SUFFIXES = {".py", ".xml", ".md", ".csv"}
SKIPPED_DIRS = {".git", ".github", ".ruff_cache", "__pycache__", "node_modules"}

# This checker and its test name real ids while explaining the drift they
# exist to catch. Those are not citations by anything that depends on a
# decision, and counting them made the first run report itself.
SKIPPED_FILES = {
    Path("tools/check_decision_ids.py"),
    Path("tools/tests/test_decision_ids.py"),
}


def defined_ids():
    if not REGISTER.is_file():
        raise SystemExit(f"{REGISTER.relative_to(REPO)} is missing - the register is the source of truth.")
    text = REGISTER.read_text(encoding="utf-8")
    return {number for heading in HEADING.findall(text) for number in CITATION.findall(heading)}


def citations():
    """Every OD id cited outside the register, as {id: [locations]}."""
    found = {}
    for path in sorted(REPO.rglob("*")):
        if path.suffix not in SEARCHED_SUFFIXES or not path.is_file():
            continue
        if any(part in SKIPPED_DIRS for part in path.parts):
            continue
        if path == REGISTER or path.relative_to(REPO) in SKIPPED_FILES:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for match in set(CITATION.findall(line)):
                found.setdefault(match, []).append(f"{path.relative_to(REPO)}:{number}")
    return found


def main():
    defined = defined_ids()
    cited = citations()

    dangling = {key: where for key, where in sorted(cited.items()) if key not in defined}
    uncited = sorted(defined - set(cited))

    if uncited:
        print(f"Registered and not yet cited (fine): {', '.join(uncited)}")

    if not dangling:
        print(f"Decision ids: {len(defined)} registered, {len(cited)} cited, all resolve.")
        return 0

    print("Cited but not registered:")
    for key, where in dangling.items():
        shown = ", ".join(where[:4]) + (f" ... and {len(where) - 4} more" if len(where) > 4 else "")
        print(f"  ! {key} - {len(where)} citation(s): {shown}")
    print(
        "\nEither the citation has the wrong number, or the decision was never "
        f"logged. Add a '### {next(iter(dangling))}. <subject> - Open' entry to "
        "docs/decisions_required.md, or correct the citation. Do not invent the "
        "answer: an entry records that the policy is outstanding."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
