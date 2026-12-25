#!/usr/bin/env python3
"""Static checks for the Odoo addons in this repository.

Runs without an Odoo installation, so it is cheap enough for every push:

* every addon has a parseable ``__manifest__.py`` with the required keys;
* the manifest ``version`` carries the expected Odoo series prefix;
* every path listed under ``data`` / ``demo`` / ``assets`` exists;
* every tracked XML file is well formed.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
# Odoo.sh puts the repository root on the addons path, so modules live at the
# top level. Everything else at that level is tooling, not an addon.
ADDONS_DIR = REPO_ROOT
NON_ADDON_DIRS = {".git", ".github", "conf", "docs", "tools", ".ruff_cache"}
ODOO_SERIES = "20.0"
REQUIRED_KEYS = ("name", "version", "license", "depends")
PATH_KEYS = ("data", "demo", "qweb")


def iter_addons() -> list[Path]:
    return sorted(
        p
        for p in ADDONS_DIR.iterdir()
        if p.is_dir() and p.name not in NON_ADDON_DIRS and (p / "__manifest__.py").is_file()
    )


def check_manifest(addon: Path, errors: list[str]) -> None:
    manifest_path = addon / "__manifest__.py"
    try:
        manifest = ast.literal_eval(manifest_path.read_text(encoding="utf-8"))
    except (SyntaxError, ValueError) as exc:
        errors.append(f"{manifest_path}: not a literal dict ({exc})")
        return

    if not isinstance(manifest, dict):
        errors.append(f"{manifest_path}: manifest must evaluate to a dict")
        return

    for key in REQUIRED_KEYS:
        if not manifest.get(key):
            errors.append(f"{manifest_path}: missing required key {key!r}")

    version = str(manifest.get("version", ""))
    if not version.startswith(f"{ODOO_SERIES}."):
        errors.append(
            f"{manifest_path}: version {version!r} should start with {ODOO_SERIES!r} (<series>.<major>.<minor>.<patch>)"
        )

    for key in PATH_KEYS:
        for relative in manifest.get(key, []) or []:
            if not (addon / relative).is_file():
                errors.append(f"{manifest_path}: {key} entry {relative!r} does not exist")

    for bundle, entries in (manifest.get("assets") or {}).items():
        for entry in entries:
            target = entry[1] if isinstance(entry, (list, tuple)) else entry
            if "*" in target:
                continue
            module, _, relative = str(target).partition("/")
            asset = addon / relative if module == addon.name else ADDONS_DIR / module / relative
            if not asset.is_file() and module == addon.name:
                errors.append(f"{manifest_path}: asset {bundle} entry {target!r} does not exist")


def check_xml(errors: list[str]) -> None:
    for xml_file in sorted(ADDONS_DIR.rglob("*.xml")):
        try:
            tree = ElementTree.parse(xml_file)
        except ElementTree.ParseError as exc:
            errors.append(f"{xml_file}: malformed XML ({exc})")
            continue
        check_percentage_widget(xml_file, tree, errors)
        check_removed_v19_fields(xml_file, tree, errors)
        check_search_view_groups(xml_file, tree, errors)
        check_renamed_v19_domain_fields(xml_file, tree, errors)
        check_removed_v20_models(xml_file, tree, errors)
        check_v20_icons(xml_file, tree, errors)


# Models Odoo 20 removed outright, with what replaced them. Unlike a removed
# field, a removed model fails at the first file that names it: the access CSV
# is loaded with `env["ir.model.access"]`, which is a KeyError, and the install
# stops on the first addon in the graph.
REMOVED_V20_MODELS = {
    "ir.model.access": (
        "declare the row in security/ir.access.csv - columns id, name, model_id, "
        "group_id/id, operation, domain - where operation is a subset of 'crud'"
    ),
    "ir.rule": (
        'make it an <record model="ir.access"> with `operation` and `domain`; with '
        "no group it is a restriction on everybody, which is what a global rule was"
    ),
    "res.bank": (
        "the bank's name now lives on res.partner.bank (`bank_name`, `bank_bic`); "
        "where the bank is a counterparty, point at res.partner"
    ),
}

# Names a core model lost in 20, as they appear in Python - a dict key, a
# comodel string or a method call. Nothing parses these until Odoo does.
REMOVED_V20_PYTHON = {
    r"""["']res\.bank["']""": REMOVED_V20_MODELS["res.bank"],
    r"""["']ir\.rule["']""": "ir.rule no longer exists; search ir.access with group_id = False",
    r"""["']ir\.model\.access["']""": "ir.model.access no longer exists; the model is ir.access",
    r"""["']acc_number["']""": "res.partner.bank.acc_number was renamed account_number",
    r"""["']is_company["']\s*:""": (
        "res.partner.is_company is computed from the Tax ID in Odoo 20 and a value "
        "passed to create() or write() is discarded without a word - give the "
        "contact a `vat`, or say what the record is on your own model"
    ),
    # Found on 2026-12-24 (NS-024), from a <function> in a data file: the
    # AttributeError is raised as the file loads and the upgrade stops there.
    r"""\.(?:get|set)_param\(""": (
        "ir.config_parameter has no get_param or set_param in Odoo 20; they are typed - "
        "get_bool, get_int, get_float, get_str, and a set_ for each"
    ),
}


def check_removed_v20_models(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    for record in tree.iter("record"):
        remedy = REMOVED_V20_MODELS.get(record.get("model", ""))
        if remedy:
            errors.append(
                f'{xml_file}: <record model="{record.get("model")}"> - Odoo 20 removed this model and '
                f"the install fails on it. Instead: {remedy}."
            )


def check_v20_icons(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    """Refuse Font Awesome names, which Odoo 20 no longer draws.

    Odoo 20 ships no Font Awesome stylesheet. An icon is the name of a
    Material Symbol, written into the page as `data-icon` and drawn by a
    ligature font: `icon="payments"` on a button, `<i class="oi"
    data-icon="payments"/>` in a page.

    Nothing fails on the old names. A button with `icon="fa-money"` draws a
    dash; one with `icon="fa-flag"` draws a dash and then a flag, because the
    old name happens to end in a new one; `<i class="fa fa-building-o"/>`
    draws nothing at all. Thirty-six buttons and twelve labels went through
    the 20.0 port that way and were found by looking at the screen on
    2026-12-24 (NS-026). No test notices: the arch is valid, the view loads
    and every button still works.

    The name itself is not checked here, because the set that exists is the
    font's and the font is Odoo's. A name that is not in it draws its own
    letters, which at least is visible - so look at the button once.
    """
    for element in tree.iter():
        if not isinstance(element.tag, str):
            continue  # a comment or a processing instruction
        icon = element.get("icon", "")
        if icon.startswith("fa-") or icon.startswith("fa "):
            errors.append(
                f'{xml_file}: <{element.tag} icon="{icon}"> - Odoo 20 has no Font Awesome and draws '
                f'this as a dash. Use the name of a Material Symbol, as Odoo\'s own views do: icon="check".'
            )
        classes = element.get("class", "").split()
        if "fa" in classes or any(name.startswith("fa-") for name in classes):
            errors.append(
                f'{xml_file}: <{element.tag} class="{element.get("class")}"> - Odoo 20 has no Font Awesome '
                f'and draws nothing here. Write <i class="oi" data-icon="..."/> with the name of a '
                f"Material Symbol."
            )


def check_v20_python(addon: Path, errors: list[str]) -> None:
    """Ban what Odoo 20 removed or silently stopped honouring, in Python.

    Written during the 19 -> 20 port on 2026-12-20, from the failures a real
    Odoo 20 produced rather than from a changelog: the access CSV stopped the
    install at the first addon, `res.bank` stopped it at the registry, and
    `is_company` stopped nothing at all - a company tenant was simply asked
    for a passport. That last kind is why this is a gate and not a note.
    """
    legacy = addon / "security" / "ir.model.access.csv"
    if legacy.exists():
        errors.append(f"{legacy}: Odoo 20 has no ir.model.access. {REMOVED_V20_MODELS['ir.model.access']}.")
    for path in sorted(addon.rglob("*.py")):
        if "migrations" in path.parts:
            continue  # a migration script names the old schema by definition
        text = path.read_text(encoding="utf-8")
        for pattern, remedy in REMOVED_V20_PYTHON.items():
            for match in re.finditer(pattern, text):
                line = text.count("\n", 0, match.start()) + 1
                errors.append(f"{path}:{line}: {match.group(0)} - {remedy}.")


# Fields that v19 removed or renamed on a core model, with what to do instead.
# Keyed by the model an `ir.ui.view`-style record declares, because the same
# field name is still perfectly valid on other models - `groups_id` lives on
# plenty of them, just not on a view.
REMOVED_V19_RECORD_FIELDS = {
    "ir.ui.view": {
        "groups_id": (
            'put groups="module.group_xmlid" on the elements inside the arch '
            "instead, which also strips them from the arch the user is sent"
        ),
    },
}


def check_removed_v19_fields(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    """Ban fields v19 removed from core models in data records.

    `ir.ui.view.groups_id` no longer exists in v19, and setting it does not
    degrade - it raises `ValueError: Invalid field 'groups_id' in 'ir.ui.view'`
    while the module's data loads, which **fails the whole install**. The
    module before it in the graph is already committed, so the database is left
    half-upgraded.

    Nothing else here catches it. The XML is well formed, the xmlid resolves,
    and there is no Odoo in the dev container - so CI is the first thing that
    executes it, and it costs a full run to find out. This check is static and
    takes no Odoo at all.

    Written after exactly that happened on the Tenant 360 view: the line was
    copied from an earlier file that had never been installed.
    """
    for record in tree.iter("record"):
        banned = REMOVED_V19_RECORD_FIELDS.get(record.get("model", ""))
        if not banned:
            continue
        for field in record.iter("field"):
            remedy = banned.get(field.get("name", ""))
            if remedy:
                errors.append(
                    f'{xml_file}: <record model="{record.get("model")}"> sets '
                    f'"{field.get("name")}", which Odoo 19 removed - this fails the '
                    f"install rather than being ignored. Instead: {remedy}."
                )


# Fields v19 renamed on a core model, as they appear inside a *domain* rather
# than as a record field. A domain is a string, so nothing parses it until
# Odoo validates the view at install - and then it aborts the install, exactly
# like the two traps above.
RENAMED_V19_DOMAIN_FIELDS = {
    "groups_id": (
        "res.users.groups_id",
        "group_ids",
    ),
}


def check_renamed_v19_domain_fields(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    """Ban v19's renamed user-group field inside a domain attribute.

    `domain="[(\'groups_id\',\'in\',[...])]"` on a res.users field raises

        Unknown field "res.users.groups_id" in domain of <field ...>

    at install, which is a ParseError and takes the whole module down with it -
    the same half-upgraded database as the other two v19 traps.

    CLAUDE.md lists this rename explicitly, and it still reached CI on the
    acquisition pipeline, because the earlier checks look at record *fields*
    and this one hides inside a string attribute nothing parses. A note in a
    document is not a gate; that is the third time this lesson has been paid
    for here.

    Deliberately narrow: it fires on the bare field name at the start of a
    domain tuple, so a model that legitimately has its own `groups_id` is not
    caught by a substring match on unrelated text.
    """
    pattern = re.compile(r"""\(\s*["'](groups_id)["']\s*,""")
    for element in tree.iter():
        for attr in ("domain", "context"):
            value = element.get(attr)
            if not value:
                continue
            for match in pattern.finditer(value):
                old = match.group(1)
                full, remedy = RENAMED_V19_DOMAIN_FIELDS[old]
                errors.append(
                    f'{xml_file}: <{element.tag} {attr}=...> refers to "{old}", which v19 '
                    f"renamed ({full} is now {remedy}). A domain is a string, so this is not "
                    f"caught until Odoo validates the view and aborts the install. Use "
                    f'"{remedy}".'
                )


def check_search_view_groups(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    """Ban `string` and `expand` on a <group> inside a <search> view.

    v19's RelaxNG schema for a search view does not allow either attribute, and
    the failure is not a warning: the view is rejected at install, the registry
    fails to load and the whole module install aborts with a ParseError. The
    same half-upgraded database as the `groups_id` trap.

    CLAUDE.md has warned about this since before this checker existed, and it
    still reached CI on BR-187 - a note in a document is not a gate. Only the
    search view is affected; `<group string="...">` in a form is correct and
    used throughout.
    """
    for search in tree.iter("search"):
        for group in search.iter("group"):
            for attr in ("string", "expand"):
                if group.get(attr) is not None:
                    errors.append(
                        f"{xml_file}: <group {attr}=...> inside a search view. v19 allows "
                        f"neither attribute there and rejects the view at install, which "
                        f"fails the whole module. Drop the attribute."
                    )


def check_percentage_widget(xml_file: Path, tree: ElementTree.ElementTree, errors: list[str]) -> None:
    """Ban widget="percentage", which silently multiplies by 100 again.

    Every percentage in this repo is computed and stored on a 0-100 scale
    (`occupied / total * 100`), which is what `widget="progressbar"` expects.
    `widget="percentage"` expects a 0-1 fraction and multiplies by 100 itself,
    so the same field rendered both ways shows "8200%" above a bar reading 82%
    - which is exactly what production showed on 2026-09-16.

    No test catches this: the stored value is correct and every assertion on it
    passes. Only the rendering is wrong. Render these with `digits="[16,1]"`
    and let the field label or literal `%` carry the sign; rescaling the fields
    to 0-1 instead would need a migration, since several are stored.
    """
    for field in tree.iter("field"):
        if field.get("widget") == "percentage":
            name = field.get("name", "?")
            errors.append(
                f'{xml_file}: field "{name}" uses widget="percentage", but this repo '
                f"stores percentages on a 0-100 scale, so it would render 100x too "
                f'large. Use digits="[16,1]" and carry the % in the label or markup.'
            )


def main() -> int:
    addons = iter_addons()
    if not addons:
        print("No addons found at the repository root - nothing to validate.")
        return 0

    errors: list[str] = []
    for addon in addons:
        check_manifest(addon, errors)
        check_v20_python(addon, errors)
    check_xml(errors)

    if errors:
        print("Manifest validation failed:\n")
        for error in errors:
            print(f"  - {error}")
        return 1

    print(f"Validated {len(addons)} addon(s): {', '.join(a.name for a in addons)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
