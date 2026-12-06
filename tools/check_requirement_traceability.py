#!/usr/bin/env python3
"""A requirement claimed Built must have a test that names it.

`docs/requirement_response_matrix.md` is a contract document and its Status
column is what the client reads. Until now nothing connected that column to
the code: a row said Built because somebody wrote Built. The NS-000 baseline
verification on 2026-12-06 measured it — of 52 rows claiming Built or Partial,
28 had their BR id cited nowhere in any addon, and 30 had no test naming them
at all.

Spot-checking four of them (BR-015, BR-068, BR-076, BR-113 — all classified
`Cus`, all claimed Built) found working implementations in every case:
`wizard/landlord_cheque_register.py`, `wizard/pdc_register.py`, and
`action_activate` in `models/lease.py`. So the gap is traceability, not
delivery. That is a smaller problem than it first looked and a real one
anyway: a Built claim nobody can follow to a test is a claim that cannot be
re-checked when the code moves, and this repository has already lost a control
in a merge while the documentation still described it.

## The ratchet

Flipping this straight to blocking would fail the build on work that is
genuinely done, so the known gap is listed below and the rule is simple: the
list may shrink and may never grow. `tools/tests/test_requirement_traceability.py`
asserts its size against a recorded high-water mark, so adding an id costs a
deliberate edit in two files and a visible diff.

Citing a requirement means writing its id in a test's name, docstring or
comment, next to the behaviour it covers — the convention the stronger tests
here already follow.

Usage: python tools/check_requirement_traceability.py
"""

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MATRIX = REPO / "docs" / "requirement_response_matrix.md"
ADDONS = ("sinclaire_base", "c2p_property_lease", "c2p_ceo_command_center", "sinclaire_workspace")

ROW = re.compile(r"^\|\s*\**(BR-\d{3})\**\s*\|")
BR_CITE = re.compile(r"\bBR-\d{3}\b")

# Rows claiming Built on 2026-12-06 whose id no test names. Verified as
# implemented by inspection, each with where the implementation lives:
#
#   BR-008  no Odoo access for tenants and landlords - a negative property,
#           enforced by creating no portal users. Nothing in the repository can
#           evidence it; it needs a configuration export instead.
#   BR-015  wizard/landlord_cheque_register.py, action_issue
#   BR-068  models/lease.py, _rent_product and the yearly default
#   BR-076  models/lease.py, action_activate -> unit._set_state("occupied")
#   BR-113  wizard/pdc_register.py, action_confirm
#   BR-183  browser-based, mobile-responsive access - a property of Odoo,
#           classified `Std`. It was never work and arguably should not sit in
#           the Built count at all.
#
# This list may shrink. It may not grow.
KNOWN_UNTRACEABLE = {
    "BR-008",
    "BR-015",
    "BR-068",
    "BR-076",
    "BR-113",
    "BR-183",
}


def built_requirements():
    """Ids whose Status cell says Built."""
    built = set()
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        if not (m := ROW.match(line)):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[-1] == "Built":
            built.add(m.group(1))
    return built


def ids_named_in_tests():
    """Every BR id cited anywhere under a tests directory."""
    cited = set()
    for addon in ADDONS:
        base = REPO / addon
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            rel = str(path.relative_to(REPO))
            if "/tests/" not in rel and not path.name.startswith("test_"):
                continue
            cited |= set(BR_CITE.findall(path.read_text(encoding="utf-8", errors="replace")))
    return cited


def main():
    built = built_requirements()
    if not built:
        print("! no rows claiming Built were found - has the matrix format changed?")
        return 1

    tested = ids_named_in_tests()
    untraceable = built - tested

    stale = sorted(KNOWN_UNTRACEABLE - built)
    if stale:
        print(f"These are on the known-gap list but no longer claim Built: {', '.join(stale)}")
        print("Remove them from KNOWN_UNTRACEABLE - the list must reflect reality to be a ratchet.\n")

    fixed = sorted(KNOWN_UNTRACEABLE & tested)
    if fixed:
        print(f"Now covered by a test, remove from KNOWN_UNTRACEABLE: {', '.join(fixed)}")
        print("The list may shrink and may not grow; shrinking it is the point.\n")

    new = sorted(untraceable - KNOWN_UNTRACEABLE)
    if new or stale or fixed:
        if new:
            print("Claimed Built with no test naming the requirement:")
            for rid in new:
                print(f"  ! {rid}")
            print(
                "\nAdd a test that names the id in its docstring or comment, beside the "
                "behaviour it covers. A Built claim nobody can follow to a test cannot be "
                "re-checked when the code moves."
            )
        return 1

    covered = len(built) - len(untraceable)
    print(
        f"Traceability: {covered}/{len(built)} Built requirements are named by a test, {len(untraceable)} known gaps."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
