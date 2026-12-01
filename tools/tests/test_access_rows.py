"""Every model an addon declares has at least one access row.

Odoo grants nothing by default: a model with no `ir.model.access` row is
readable by the superuser and by nobody else, and that includes transient
wizards. The install succeeds, the button renders, and the first non-admin who
clicks it gets an AccessError.

`c2p.tenancy.event.move` shipped like that. It backs the Refer, Resolve,
Close-No-Action and Reopen buttons on a tenancy event, and no leasing user
could open it. CI did not notice because the Odoo suite runs as the superuser,
which skips ACLs entirely - so this is the one place the gap can be caught
before a user finds it.

Runs without Odoo: model names are read from the source with `ast`, access
rows from each addon's CSV.
"""

import ast
import csv
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ADDONS = sorted(p.parent for p in REPO.glob("*/__manifest__.py"))

# Base classes whose subclasses become database models needing access rows.
# AbstractModel is deliberately absent: it has no table and no records.
CONCRETE = {"Model", "TransientModel"}


def declared_models(addon):
    """(model name, source path) for every concrete model the addon creates.

    A class with `_inherit` and no `_name` extends someone else's model and
    inherits its access rows, so it is not listed.
    """
    for path in sorted(addon.rglob("*.py")):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {b.attr for b in node.bases if isinstance(b, ast.Attribute)}
            if not bases & CONCRETE:
                continue
            for item in node.body:
                if (
                    isinstance(item, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "_name" for t in item.targets)
                    and isinstance(item.value, ast.Constant)
                ):
                    yield item.value.value, path.relative_to(REPO)


def access_model_ids():
    """Every model_id an access row in any addon refers to.

    Any addon, not only the declaring one: a module may legitimately grant
    access to a model another installed addon defines. The xmlid is matched
    without its module prefix, which is how the rows in this repository are
    written.
    """
    ids = set()
    for addon in ADDONS:
        path = addon / "security" / "ir.model.access.csv"
        if not path.exists():
            continue
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                ids.add(row["model_id:id"].split(".")[-1])
    return ids


class TestEveryModelHasAnAccessRow(unittest.TestCase):
    def test_there_are_models_to_check(self):
        """Otherwise a change to the scan would pass vacuously."""
        self.assertGreater(sum(1 for addon in ADDONS for _ in declared_models(addon)), 10)

    def test_every_declared_model_has_an_access_row(self):
        granted = access_model_ids()
        for addon in ADDONS:
            for name, path in declared_models(addon):
                with self.subTest(model=name):
                    self.assertIn(
                        "model_" + name.replace(".", "_"),
                        granted,
                        f"{name} ({path}) has no row in any security/ir.model.access.csv - "
                        "nobody but the superuser can use it",
                    )


if __name__ == "__main__":
    unittest.main()
