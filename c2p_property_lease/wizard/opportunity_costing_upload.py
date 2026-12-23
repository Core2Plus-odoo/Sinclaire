"""A costing workbook that can be downloaded, filled in and uploaded.

The client costs a building in Excel and has for years. Asked for on the day
the unit costing reached production (23 December 2026): "make a template for
costing that can be uploaded". Three sheets, the three things the client's own
workbook has - the terms, the expenses, the unit list - under the same labels
the screen uses.

The template is written from the record and from the models' own field labels
and selections. Nothing here types a heading, a cost line or a unit type a
second time: a cost line added to `COST_CATEGORIES` appears in the next
template downloaded, and the same labels are what the upload looks for, so the
file and the reader cannot disagree about a column. It carries the record's
own rows and no others - there is no sample data in it (BRD 9.2.4).

An upload is all or nothing. Every problem in the file is reported at once,
with its sheet and row, and nothing is written unless there are none.
"""

import io
import re

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes

from ..models.operating_cost import COST_CATEGORIES
from ..models.property_opportunity import COSTING_OPEN_STATES
from ..models.unit import KITCHEN_TYPES
from ..models.unit import UNIT_TYPES

# The sheets, by the names on their tabs.
SHEET_TERMS = "Terms"
SHEET_EXPENSES = "Expenses"
SHEET_UNITS = "Units"

# Which fields each sheet carries. Labels are read off the fields.
TERM_FIELDS = (
    "proposed_annual_cost",
    "contract_years",
    "grace_months",
    "expense_months",
    "term_rent_override",
    "term_expense_adjustment",
    "target_margin_pct",
    "indicative_annual_rent",
)
UNIT_FIELDS = (
    "name",
    "unit_type",
    "floor",
    "area_sqft",
    "kitchen",
    "bathrooms",
    "balconies",
    "dewa_no",
    "market_rent",
    "typed_annual_cost",
    "note",
)
UNIT_NUMBERS = ("area_sqft", "market_rent", "typed_annual_cost")
UNIT_COUNTS = ("bathrooms", "balconies")
EXPENSE_HEADINGS = ("Cost Line", "Per Year", "Note")


def _key(text):
    """A label as somebody might retype it: case, spaces and dashes ignored."""
    return re.sub(r"[\s\-_]+", "", str(text or "")).casefold()


def unit_type_words():
    """Every way a unit type is likely to be written, to its key.

    The client says "1 BHK" and "studio"; the system says "1 Bedroom". Built
    from the unit's own list of types, so a "4br" added there is understood
    here as 4 BHK without this function changing.
    """
    words = {}
    for key, label in UNIT_TYPES:
        words[_key(key)] = key
        words[_key(label)] = key
        bedrooms = re.fullmatch(r"(\d+)br", key)
        if bedrooms:
            for suffix in ("bhk", "bed", "beds", "bedroom", "bedrooms", "b/r"):
                words[_key(f"{bedrooms.group(1)}{suffix}")] = key
    words.setdefault("shop", "shop")
    return words


def _text(value):
    """A cell as text. A unit number typed as 101 arrives as 101.0."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _number(value):
    """A cell as a number, or None when empty. Raises ValueError otherwise."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "").strip())


def read_costing_workbook(content, term_labels, unit_labels):
    """What a filled-in workbook says, and everything wrong with it.

    ``term_labels`` and ``unit_labels`` map field name to the label the
    template was written with. Returns ``(terms, expenses, units, problems)``;
    the first three are only to be used when the last is empty.
    """
    from openpyxl import load_workbook

    try:
        book = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception:
        return {}, {}, [], ["This is not an Excel workbook (.xlsx). Download the template and fill that in."]
    sheets = {_key(name): book[name] for name in book.sheetnames}
    problems = []
    terms, expenses, units = {}, {}, []

    sheet = sheets.get(_key(SHEET_TERMS))
    if sheet is not None:
        wanted = {_key(label): name for name, label in term_labels.items()}
        for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            label, value = [*row, None, None][:2]
            name = wanted.get(_key(label))
            if not name:
                continue
            try:
                amount = _number(value)
            except ValueError:
                problems.append(f"{SHEET_TERMS}, row {number}: {label} is not a number.")
                continue
            if amount is not None:
                terms[name] = amount

    sheet = sheets.get(_key(SHEET_EXPENSES))
    if sheet is not None:
        categories = {_key(label): key for key, label in COST_CATEGORIES}
        for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            label, value, note = [*row, None, None, None][:3]
            if not _text(label):
                continue
            category = categories.get(_key(label))
            if not category:
                problems.append(f"{SHEET_EXPENSES}, row {number}: {label} is not one of the cost lines.")
                continue
            try:
                amount = _number(value)
            except ValueError:
                problems.append(f"{SHEET_EXPENSES}, row {number}: the amount for {label} is not a number.")
                continue
            if amount is None:
                continue
            if amount < 0:
                problems.append(f"{SHEET_EXPENSES}, row {number}: {label} cannot be negative.")
                continue
            if category in expenses:
                problems.append(f"{SHEET_EXPENSES}, row {number}: {label} appears twice.")
                continue
            expenses[category] = {"annual_amount": amount, "note": _text(note) or False}

    sheet = sheets.get(_key(SHEET_UNITS))
    if sheet is not None:
        rows = sheet.iter_rows(values_only=True)
        heading = next(rows, None) or ()
        wanted = {_key(label): name for name, label in unit_labels.items()}
        columns = {index: wanted[_key(cell)] for index, cell in enumerate(heading) if _key(cell) in wanted}
        if "name" not in columns.values():
            problems.append(f"{SHEET_UNITS}: the column {unit_labels['name']} is missing.")
        else:
            types = unit_type_words()
            kitchens = {_key(key): key for key, _label in KITCHEN_TYPES}
            kitchens.update({_key(label): key for key, label in KITCHEN_TYPES})
            seen = set()
            for number, row in enumerate(rows, start=2):
                cells = {name: row[index] for index, name in columns.items() if index < len(row)}
                unit = _text(cells.get("name"))
                if not unit and not any(_text(value) for value in cells.values()):
                    continue
                if not unit:
                    problems.append(f"{SHEET_UNITS}, row {number}: the unit number is missing.")
                    continue
                if unit.casefold() in seen:
                    problems.append(f"{SHEET_UNITS}, row {number}: unit {unit} appears twice.")
                    continue
                seen.add(unit.casefold())
                values = {"name": unit}
                if "unit_type" in cells:
                    word = _text(cells["unit_type"])
                    if word and _key(word) not in types:
                        choices = ", ".join(label for _key_, label in UNIT_TYPES)
                        problems.append(
                            f"{SHEET_UNITS}, row {number}: {word} is not a unit type. Use one of: {choices}."
                        )
                    elif word:
                        values["unit_type"] = types[_key(word)]
                if "kitchen" in cells:
                    word = _text(cells["kitchen"])
                    if word and _key(word) not in kitchens:
                        problems.append(f"{SHEET_UNITS}, row {number}: kitchen is Closed or Open, not {word}.")
                    else:
                        values["kitchen"] = kitchens.get(_key(word), False)
                for name in ("floor", "dewa_no", "note"):
                    if name in cells:
                        values[name] = _text(cells[name]) or False
                for name in UNIT_NUMBERS + UNIT_COUNTS:
                    if name not in cells:
                        continue
                    try:
                        amount = _number(cells[name]) or 0.0
                    except ValueError:
                        problems.append(f"{SHEET_UNITS}, row {number}: {unit_labels[name]} is not a number.")
                        continue
                    if amount < 0:
                        problems.append(f"{SHEET_UNITS}, row {number}: {unit_labels[name]} cannot be negative.")
                        continue
                    values[name] = int(amount) if name in UNIT_COUNTS else amount
                units.append(values)

    if not any((sheets.get(_key(name)) is not None) for name in (SHEET_TERMS, SHEET_EXPENSES, SHEET_UNITS)):
        problems.append(
            f"None of the sheets {SHEET_TERMS}, {SHEET_EXPENSES} or {SHEET_UNITS} is in this workbook. "
            "Download the template and fill that in."
        )
    return terms, expenses, units, problems


class C2pOpportunityCostingUpload(models.TransientModel):
    _name = "c2p.opportunity.costing.upload"
    _description = "Costing Workbook: Download And Upload"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, readonly=True, ondelete="cascade")
    template_file = fields.Binary(compute="_compute_template_file", string="Template")
    template_name = fields.Char(compute="_compute_template_file")
    upload_file = fields.Binary(string="Filled-In Workbook", attachment=False)
    upload_name = fields.Char()

    def _term_labels(self):
        Opportunity = self.env["c2p.property.opportunity"]
        return {name: Opportunity._fields[name].string for name in TERM_FIELDS}

    def _unit_labels(self):
        Line = self.env["c2p.property.opportunity.unit"]
        return {name: Line._fields[name].string for name in UNIT_FIELDS}

    @api.depends("opportunity_id")
    def _compute_template_file(self):
        for rec in self:
            # Odoo 20: a binary field holds a BinaryValue, not bytes and not
            # base64. Assigning bytes raises "use BinaryValue instead of bytes".
            name = f"Costing - {rec.opportunity_id.name or 'template'}.xlsx"
            rec.template_name = name
            rec.template_file = BinaryBytes(rec._workbook(), filename=name) if rec.opportunity_id else False

    def _workbook(self):
        """The three sheets, carrying whatever the record already holds."""
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.styles import PatternFill

        self.ensure_one()
        opp = self.opportunity_id
        book = Workbook()
        bold, fill = Font(bold=True), PatternFill("solid", fgColor="E9ECEF")

        def heading(sheet, labels, widths):
            sheet.append(list(labels))
            for cell in sheet[1]:
                cell.font, cell.fill = bold, fill
            for index, width in enumerate(widths):
                sheet.column_dimensions[chr(ord("A") + index)].width = width
            sheet.freeze_panes = "A2"

        terms = book.active
        terms.title = SHEET_TERMS
        heading(terms, ("Term", "Value"), (42, 18))
        for name, label in self._term_labels().items():
            terms.append([label, opp[name] or None])

        expenses = book.create_sheet(SHEET_EXPENSES)
        heading(expenses, EXPENSE_HEADINGS, (42, 18, 50))
        lines = {line.category: line for line in opp.operating_cost_ids}
        for key, label in COST_CATEGORIES:
            line = lines.get(key)
            expenses.append(
                [label, (line.annual_amount or None) if line else None, (line.note or None) if line else None]
            )

        units = book.create_sheet(SHEET_UNITS)
        labels = self._unit_labels()
        heading(units, labels.values(), (14, 16, 10, 14, 12, 12, 12, 20, 20, 20, 30))
        type_labels, kitchen_labels = dict(UNIT_TYPES), dict(KITCHEN_TYPES)
        for line in opp.unit_line_ids:
            row = []
            for name in labels:
                value = line[name]
                if name == "unit_type":
                    value = type_labels.get(value)
                elif name == "kitchen":
                    value = kitchen_labels.get(value)
                row.append(value or None)
            units.append(row)

        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    def action_download_template(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/template_file/{self.template_name}?download=true",
            "target": "self",
        }

    def action_upload(self):
        self.ensure_one()
        if not self.upload_file:
            raise UserError(self.env._("Choose the filled-in workbook first."))
        opp = self.opportunity_id
        if opp.state not in COSTING_OPEN_STATES:
            # The screen locks these fields from here on; a file must not be
            # a way round the lock.
            raise UserError(
                self.env._("%s has gone past costing. Send it back to Finance to change its figures.", opp.display_name)
            )
        terms, expenses, units, problems = read_costing_workbook(
            self.upload_file.content, self._term_labels(), self._unit_labels()
        )
        if problems:
            raise UserError(
                self.env._(
                    "Nothing was uploaded. Correct these in the workbook and upload it again:\n\n%s",
                    "\n".join(problems[:40]),
                )
            )
        if not (terms or expenses or units):
            raise UserError(self.env._("The workbook has nothing filled in."))

        # Only what differs is written. A workbook downloaded for its unit
        # list still carries the expenses, and somebody who may edit units
        # but not cost lines must be able to upload it: an unchanged row is
        # not a change, and should not need the right to make one.
        def changed(record, new):
            return {name: value for name, value in new.items() if (record[name] or False) != (value or False)}

        values = changed(opp, terms)
        cost_lines = {line.category: line for line in opp.operating_cost_ids}
        cost_commands = []
        for category, line in expenses.items():
            if category not in cost_lines:
                cost_commands.append((0, 0, {"category": category, **line}))
            elif changed(cost_lines[category], line):
                cost_commands.append((1, cost_lines[category].id, changed(cost_lines[category], line)))
        unit_lines = {(line.name or "").strip().casefold(): line for line in opp.unit_line_ids}
        unit_commands, added = [], 0
        for unit in units:
            existing = unit_lines.get(unit["name"].casefold())
            if not existing:
                unit_commands.append((0, 0, unit))
                added += 1
            elif changed(existing, {name: value for name, value in unit.items() if name != "name"}):
                unit_commands.append((1, existing.id, changed(existing, unit)))
        if cost_commands:
            values["operating_cost_ids"] = cost_commands
        if unit_commands:
            values["unit_line_ids"] = unit_commands
        if not values:
            return {"type": "ir.actions.act_window_close"}
        opp.write(values)
        opp.message_post(
            body=self.env._(
                "Costing uploaded from %(file)s: %(units)s unit rows changed (%(added)s new), "
                "%(costs)s cost lines changed, %(terms)s terms changed.",
                file=self.upload_name or self.env._("a workbook"),
                units=len(unit_commands),
                added=added,
                costs=len(cost_commands),
                terms=len([name for name in terms if name in values]),
            )
        )
        return {"type": "ir.actions.act_window_close"}
