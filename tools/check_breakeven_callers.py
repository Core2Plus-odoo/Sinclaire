#!/usr/bin/env python3
"""Refuse a hand-written copy of the break-even or total-cost arithmetic.

`c2p_property_lease/models/operating_cost.py` holds two rules that several
models need and that must agree everywhere:

    breakeven_occupancy(total_annual_cost, potential_annual_rent)
    grace_amortised_annual_cost(annual_amount, term_months, grace_months)

The module has already learned this the expensive way twice. BR-122 found the
landlord-rent-only break-even written out in three models; the formula moved
into one function and the three callers were switched. A fourth copy in
`c2p_ceo_command_center` was missed, so the board's break-even and margin sat
on the old rule - landlord rent with no operating cost at all - while every
other screen had moved. Nobody noticed, because nothing was watching.

That is CLAUDE.md's recurring defect: two structures that must agree about a
set of values, with nothing asserting that they do. Removing the fourth copy
is not the fix. The fix is removing it and adding this.

Two rules, both mechanical:

1. **Anything that sets a `breakeven_occupancy` field must get the value from
   the shared function**, or set it to a zero literal. Zero is allowed because
   `c2p.building` deliberately reports zero outside Head Lease rather than
   computing a spread on the landlord's money.

2. **`annual_amount` and `annual_operating_cost` may not be added together.**
   That sum is the pre-fix total cost: it ignores the rent-free months, which
   overstates the landlord's annual cost on most of the portfolio. The cost
   side of the sum is `annualised_cost`.

Both are deliberately about syntax rather than behaviour, because the thing
being prevented is a *copy* - and a copy is a syntactic event. A gate that
tried to compare computed results would need a database, and CI is the first
place any Odoo code here runs at all.
"""

from __future__ import annotations

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# This file names the arithmetic it bans, so it would fail its own scan.
EXCLUDED = {
    pathlib.Path("tools/check_breakeven_callers.py"),
    pathlib.Path("tools/tests/test_breakeven_callers.py"),
    # The definitions themselves.
    pathlib.Path("c2p_property_lease/models/operating_cost.py"),
}

SHARED_FUNCTION = "breakeven_occupancy"
FIELD = "breakeven_occupancy"
NOMINAL = "annual_amount"
OPEX = "annual_operating_cost"


def _is_zero(node: ast.AST) -> bool:
    """A literal 0, 0.0 or False - a field switched off, not a computation."""
    return isinstance(node, ast.Constant) and node.value in (0, 0.0, False)


def _calls_shared(node: ast.AST) -> bool:
    """Whether the expression is a call to the shared function.

    Matches a bare call and an attribute call, so both `breakeven_occupancy(..)`
    and `some.module.breakeven_occupancy(..)` pass.
    """
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == SHARED_FUNCTION
    if isinstance(func, ast.Attribute):
        return func.attr == SHARED_FUNCTION
    return False


def _assigned_names(target: ast.AST) -> list[str]:
    """Attribute names being assigned to, e.g. `rec.breakeven_occupancy`."""
    names = []
    if isinstance(target, ast.Attribute):
        names.append(target.attr)
    elif isinstance(target, ast.Tuple | ast.List):
        for element in target.elts:
            names.extend(_assigned_names(element))
    return names


def _names_in(node: ast.AST) -> set[str]:
    """Every identifier and attribute name mentioned in an expression."""
    found = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
    return found


def check_source(source: str, where: str) -> list[str]:
    """Both rules, over one file's parsed source."""
    problems: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:  # pragma: no cover - ruff catches these first
        return [f"{where}: could not be parsed ({exc})"]

    for node in ast.walk(tree):
        # Rule 1: an assignment to the field must come from the function.
        if isinstance(node, ast.Assign):
            targets = [n for t in node.targets for n in _assigned_names(t)]
            if FIELD in targets and not (_calls_shared(node.value) or _is_zero(node.value)):
                problems.append(
                    f"{where}:{node.lineno}: sets {FIELD} without calling "
                    f"{SHARED_FUNCTION}(). Import it from "
                    f"c2p_property_lease.models.operating_cost rather than "
                    f"writing the arithmetic again."
                )

        # Rule 2: the nominal amount must not be added to the operating cost.
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            names = _names_in(node)
            if NOMINAL in names and OPEX in names:
                problems.append(
                    f"{where}:{node.lineno}: adds {NOMINAL} to {OPEX}. That sum "
                    f"ignores the rent-free months and overstates the landlord's "
                    f"annual cost; use annualised_cost as the landlord half."
                )

    return problems


def python_files() -> list[pathlib.Path]:
    files = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if rel in EXCLUDED or ".git" in rel.parts:
            continue
        files.append(path)
    return files


def main() -> int:
    problems: list[str] = []
    for path in python_files():
        rel = path.relative_to(ROOT)
        problems.extend(check_source(path.read_text(encoding="utf-8"), str(rel)))

    if problems:
        print("The break-even arithmetic has been written out again:\n")
        for problem in problems:
            print(f"  {problem}")
        print(
            "\nOne definition, every caller. See operating_cost.py's docstring and CLAUDE.md on the recurring defect."
        )
        return 1

    print(f"checked {len(python_files())} files: break-even has one definition and no copies")
    return 0


if __name__ == "__main__":
    sys.exit(main())
