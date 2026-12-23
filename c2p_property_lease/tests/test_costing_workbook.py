"""NS-011 - the costing workbook, downloaded and uploaded.

Invented figures throughout. The template carries a record's own rows and no
sample data, and so do these tests.
"""

import base64
import io

from openpyxl import load_workbook

from odoo.exceptions import AccessError
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models.operating_cost import COST_CATEGORIES
from ..wizard.opportunity_costing_upload import SHEET_EXPENSES
from ..wizard.opportunity_costing_upload import SHEET_TERMS
from ..wizard.opportunity_costing_upload import SHEET_UNITS
from ..wizard.opportunity_costing_upload import unit_type_words
from .test_bdm_workflow import BdmWorkflowCase


@tagged("post_install", "-at_install")
class TestCostingWorkbook(BdmWorkflowCase):
    def _wizard(self, opp, user=None):
        return (
            self.env["c2p.opportunity.costing.upload"]
            .with_user(user or self.bd)
            .with_context(default_opportunity_id=opp.id)
            .create({})
        )

    def _book(self, wizard):
        return load_workbook(io.BytesIO(wizard.template_file.content))

    def _upload(self, wizard, book):
        out = io.BytesIO()
        book.save(out)
        # As the browser sends it: base64 text.
        wizard.write({"upload_file": base64.b64encode(out.getvalue()).decode(), "upload_name": "costing.xlsx"})
        return wizard.action_upload()

    def _row(self, sheet, label):
        return next(row for row in sheet.iter_rows(min_row=2) if row[0].value == label)

    def test_the_template_lists_every_cost_line_the_system_has(self):
        """Written from the same list the screen offers. A line added there
        and missing here would be a cost that can be typed but not uploaded."""
        book = self._book(self._wizard(self._inspected()))
        self.assertEqual(book.sheetnames, [SHEET_TERMS, SHEET_EXPENSES, SHEET_UNITS])
        listed = [row[0].value for row in book[SHEET_EXPENSES].iter_rows(min_row=2)]
        self.assertEqual(listed, [label for _key, label in COST_CATEGORIES])

    def test_a_new_record_downloads_an_empty_template(self):
        """No sample rows: BRD 9.2.4 keeps the client's data out of templates."""
        book = self._book(self._wizard(self._inspected()))
        self.assertEqual(book[SHEET_UNITS].max_row, 1)
        self.assertTrue(all(row[1].value is None for row in book[SHEET_EXPENSES].iter_rows(min_row=2)))

    def test_what_is_typed_in_excel_arrives_on_the_record(self):
        opp = self._inspected()
        # As Finance: the expenses are Finance's to enter, on the screen and
        # in a file alike.
        wizard = self._wizard(opp, self.finance)
        book = self._book(wizard)
        self._row(book[SHEET_TERMS], "Rent-Free Months")[1].value = 3
        self._row(book[SHEET_TERMS], "Contract Years")[1].value = 2
        self._row(book[SHEET_EXPENSES], "DEWA")[1].value = 18_000
        self._row(book[SHEET_EXPENSES], "DEWA")[2].value = "last year's bills"
        self._row(book[SHEET_EXPENSES], "Maintenance & AMC")[1].value = "12,000"
        book[SHEET_UNITS].append([101, "1 BHK", 1, 650, "Closed", 1, 1, 301001, 60_000, None, None])
        book[SHEET_UNITS].append(["S1", "Shop", "G", 900, None, None, None, None, None, 80_000, "corner"])
        self._upload(wizard, book)

        self.assertEqual((opp.contract_years, opp.grace_months), (2.0, 3.0))
        costs = {line.category: (line.annual_amount, line.note) for line in opp.operating_cost_ids}
        self.assertEqual(costs, {"dewa": (18_000.0, "last year's bills"), "maintenance": (12_000.0, False)})
        flat = opp.unit_line_ids.filtered(lambda line: line.name == "101")
        self.assertEqual(
            (flat.unit_type, flat.floor, flat.area_sqft, flat.kitchen, flat.bathrooms, flat.dewa_no, flat.market_rent),
            ("1br", "1", 650.0, "closed", 1, "301001", 60_000.0),
        )
        shop = opp.unit_line_ids.filtered(lambda line: line.name == "S1")
        self.assertEqual((shop.unit_type, shop.typed_annual_cost, shop.note), ("shop", 80_000.0, "corner"))

    def test_a_download_uploaded_unchanged_changes_nothing(self):
        """The file and the reader are written from the same labels. If they
        ever disagreed about a column, this is where it would show.

        Uploaded by Business Development. An unchanged cost line is not a
        change, which mattered when they could not edit cost lines at all and
        still matters once the building is with Finance."""
        opp = self._detailed()
        opp.unit_line_ids[0].write({"kitchen": "open", "market_rent": 55_000.0})
        self.env["c2p.operating.cost.line"].create(
            {"category": "cleaning", "annual_amount": 9_000.0, "opportunity_id": opp.id}
        )
        opp.write({"grace_months": 2.0})
        notes = len(opp.message_ids)
        fields_read = ["name", "unit_type", "floor", "area_sqft", "kitchen", "market_rent"]
        before = (opp.unit_line_ids.read(fields_read), opp.annual_total_cost, opp.grace_months)
        wizard = self._wizard(opp)
        self._upload(wizard, self._book(wizard))
        self.assertEqual((opp.unit_line_ids.read(fields_read), opp.annual_total_cost, opp.grace_months), before)
        self.assertEqual(len(opp.message_ids), notes, "nothing changed, so nothing is logged")

    def test_business_development_uploads_their_costs_before_finance(self):
        """Since OD-30 the costing is open to Business Development until the
        hand-off, on the screen and in a file alike."""
        opp = self._inspected()
        wizard = self._wizard(opp)
        book = self._book(wizard)
        self._row(book[SHEET_EXPENSES], "DEWA")[1].value = 18_000
        self._upload(wizard, book)
        self.assertEqual(opp.operating_cost_ids.mapped("annual_amount"), [18_000.0])

    def test_business_development_cannot_upload_a_cost_they_cannot_type(self):
        """The upload runs as the person uploading. It is not a way to enter
        a figure the screen would not let them enter - which, once the
        building is with Finance, is any cost at all."""
        opp = self._detailed()
        opp.with_user(self.bd).action_send_to_finance()
        wizard = self._wizard(opp)
        book = self._book(wizard)
        self._row(book[SHEET_EXPENSES], "DEWA")[1].value = 18_000
        with self.assertRaises(AccessError):
            self._upload(wizard, book)
        self.assertFalse(opp.operating_cost_ids)

    def test_an_existing_unit_is_updated_and_none_is_removed(self):
        opp = self._detailed()
        count = len(opp.unit_line_ids)
        wizard = self._wizard(opp)
        book = self._book(wizard)
        sheet = book[SHEET_UNITS]
        sheet.delete_rows(3, sheet.max_row)  # keep the heading and the first unit only
        sheet.cell(row=2, column=4).value = 810
        self._upload(wizard, book)
        self.assertEqual(len(opp.unit_line_ids), count, "a unit missing from the file is not deleted")
        self.assertEqual(opp.unit_line_ids[0].area_sqft, 810.0)

    def test_the_clients_words_for_unit_types_are_understood(self):
        words = unit_type_words()
        for written, key in (("1 BHK", "1br"), ("2bhk", "2br"), ("Studio", "studio"), ("Retail Shop", "shop")):
            self.assertEqual(words["".join(written.split()).casefold()], key)

    def test_one_wrong_cell_stops_the_whole_file_and_says_where(self):
        opp = self._inspected()
        wizard = self._wizard(opp, self.finance)
        book = self._book(wizard)
        self._row(book[SHEET_EXPENSES], "DEWA")[1].value = 18_000
        book[SHEET_UNITS].append([101, "Penthouse", 1, 650])
        book[SHEET_UNITS].append([102, "Studio", 1, "large"])
        with self.assertRaises(UserError) as caught:
            self._upload(wizard, book)
        message = str(caught.exception)
        self.assertIn("Units, row 2", message)
        self.assertIn("Penthouse", message)
        self.assertIn("Units, row 3", message)
        self.assertFalse(opp.operating_cost_ids, "the good sheet is not written when another is wrong")
        self.assertFalse(opp.unit_line_ids)

    def test_a_file_that_is_not_a_workbook_is_refused(self):
        wizard = self._wizard(self._inspected())
        wizard.write({"upload_file": base64.b64encode(b"not a workbook").decode(), "upload_name": "notes.txt"})
        with self.assertRaises(UserError):
            wizard.action_upload()

    def test_an_upload_is_not_a_way_round_the_lock_after_costing(self):
        """The screen makes these fields read-only once the record is with
        Management. A file must meet the same refusal."""
        opp = self._with_management()
        wizard = self._wizard(opp, self.finance)
        book = self._book(wizard)
        self._row(book[SHEET_EXPENSES], "DEWA")[1].value = 1
        with self.assertRaises(UserError):
            self._upload(wizard, book)
        self.assertFalse(opp.operating_cost_ids)
