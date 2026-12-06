#!/usr/bin/env python3
"""The Status column and the tests must agree, in both directions.

`docs/requirement_response_matrix.md` is a contract document and its Status
column is what the client reads. Until now nothing connected that column to
the code: a row said Built because somebody wrote Built. The NS-000 baseline
verification on 2026-12-06 measured it — of 52 rows claiming Built or Partial,
28 had their BR id cited nowhere in any addon, and 30 had no test naming them
at all.

The first version of this gate ran one way only — Built must have a test — and
on 2026-12-07 the other direction failed: BR-045, BR-046, BR-072 and BR-115
were implemented, merged and tested, and all four rows still read Not started.
A one-way gate on a two-way agreement is the recurring defect in this
repository wearing a gate's clothes, so both directions are checked here, off
one parse of the matrix, rather than in two files that would then have to agree
about the row format.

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

NOT_STARTED = "—"

# The other direction: ids a test names while the row still reads Not started.
# Naming an id is not the same as covering it, and each of these is a mention
# rather than a claim:
#
#   BR-036  one aside in test_lease.py saying the approval and signature gates
#           are *not* what that test covers. A citation of the boundary.
#   BR-099  the refusal half is enforced — test_tenancy_event.py asserts
#           c2p.lease grows no field that would let the system decide a notice
#           by itself — while the notice workflow BR-099 also describes does
#           not exist. Arguably Partial; that is a status call for the
#           Managing Partner, not for this gate.
#   BR-116  likewise: the payee refusals in test_cheque_payee.py hold, and the
#           custody control account the row turns on waits on OD-02.
#   BR-118  one test asserts nothing clears before it is presented, which is
#           part of the row and not the row.
#   BR-170  a parenthetical in test_lease.py beside a validation that happens
#           to be one of the rejections BR-170 lists.
#
# This list may shrink. It may not grow. An id that genuinely became Built
# belongs in the Status column, not here.
KNOWN_UNCLAIMED = {
    "BR-036",
    "BR-099",
    "BR-116",
    "BR-118",
    "BR-170",
}


def matrix_status():
    """Every row's id mapped to its Status cell.

    One parse, so the two directions below cannot drift apart about what a row
    says — which is the defect this file was extended to catch.
    """
    status = {}
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        if not (m := ROW.match(line)):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells:
            status[m.group(1)] = cells[-1]
    return status


def built_requirements():
    """Ids whose Status cell says Built."""
    return {rid for rid, cell in matrix_status().items() if cell == "Built"}


def not_started_requirements():
    """Ids whose Status cell is still the em dash."""
    return {rid for rid, cell in matrix_status().items() if cell == NOT_STARTED}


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
    if new:
        print("Claimed Built with no test naming the requirement:")
        for rid in new:
            print(f"  ! {rid}")
        print(
            "\nAdd a test that names the id in its docstring or comment, beside the "
            "behaviour it covers. A Built claim nobody can follow to a test cannot be "
            "re-checked when the code moves."
        )

    # The other direction. Four rows were merged, tested and still read Not
    # started on 2026-12-07, so the Status column understated delivery by a
    # month's work and nothing said so.
    unclaimed = not_started_requirements() & tested
    settled = sorted(KNOWN_UNCLAIMED - unclaimed)
    if settled:
        print(f"No longer Not started, so remove from KNOWN_UNCLAIMED: {', '.join(settled)}")
        print("The list must reflect reality to be a ratchet.\n")

    drifted = sorted(unclaimed - KNOWN_UNCLAIMED)
    if drifted:
        print("A test names these, yet the matrix still says Not started:")
        for rid in drifted:
            print(f"  ! {rid}")
        print(
            "\nEither the row is Built or Partial and the Status column is behind the "
            "code, or the test only mentions the id in passing — in which case say so "
            "in KNOWN_UNCLAIMED with the reason, and expect to justify it."
        )

    if new or stale or fixed or settled or drifted:
        return 1

    covered = len(built) - len(untraceable)
    print(
        f"Traceability: {covered}/{len(built)} Built requirements are named by a test, "
        f"{len(untraceable)} known gaps; {len(unclaimed)} ids named by a test while Not started."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
