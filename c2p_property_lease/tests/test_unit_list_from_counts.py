"""NS-011 - the unit list written from counts.

Asked for on the first building entered on production (23 December 2026): the
stated counts were 80 apartments and 12 shops, and the list wanted ninety-two
rows typed one at a time. The numbers below are invented.
"""

from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models.unit import UNIT_TYPES
from ..wizard.opportunity_unit_generate import unit_numbers
from .test_bdm_workflow import BdmWorkflowCase


@tagged("post_install", "-at_install")
class TestUnitListFromCounts(BdmWorkflowCase):
    def _wizard(self, opp, **quantities):
        """The wizard as Business Development opens it, with `type=(how many,
        area)` filled in on the rows it arrives with."""
        wizard = (
            self.env["c2p.opportunity.unit.generate"]
            .with_user(self.bd)
            .with_context(default_opportunity_id=opp.id)
            .create({})
        )
        for line in wizard.line_ids:
            if line.unit_type in quantities:
                quantity, area = quantities[line.unit_type]
                line.write({"quantity": quantity, "area_sqft": area})
        return wizard

    def test_numbers_keep_the_width_they_were_typed_in(self):
        self.assertEqual(unit_numbers("F-", "101", 3), ["F-101", "F-102", "F-103"])
        self.assertEqual(unit_numbers("", "09", 3), ["09", "10", "11"])
        with self.assertRaises(ValueError):
            unit_numbers("", "G01", 2)

    def test_it_opens_with_a_row_for_every_unit_type(self):
        """Derived from the unit's own list of types, so a type added there
        appears here without anybody remembering to add it."""
        wizard = self._wizard(self._inspected())
        self.assertEqual(wizard.line_ids.mapped("unit_type"), [key for key, _label in UNIT_TYPES])
        # Nothing against the apartments, whose split nobody has given yet; the
        # one stated shop is already there.
        self.assertEqual({line.unit_type: line.quantity for line in wizard.line_ids if line.quantity}, {"shop": 1})

    def test_one_row_repeats_over_floors(self):
        """NS-049. Client point, Business Development 3: four flats a floor on
        three floors is one row. 101-104, 201-204, 301-304, each on its floor."""
        opp = self._lead(apartment_count=12, shop_count=0)
        wizard = self._wizard(opp, **{"1br": (4, 700.0)})
        line = wizard.line_ids.filtered(lambda r: r.unit_type == "1br")
        line.write({"floors": 3, "floor": "1", "first_number": "101"})
        self.assertEqual(wizard.adding_residential, 12)
        wizard.action_generate()
        names = opp.unit_line_ids.mapped("name")
        self.assertEqual(names, ["101", "102", "103", "104", "201", "202", "203", "204", "301", "302", "303", "304"])
        self.assertEqual(opp.unit_line_ids.filtered(lambda r: r.name == "203").floor, "2")

    def test_repeating_over_floors_needs_a_floor_and_a_first_number(self):
        opp = self._lead(apartment_count=12, shop_count=0)
        wizard = self._wizard(opp, **{"1br": (4, 700.0)})
        wizard.line_ids.filtered(lambda r: r.unit_type == "1br").write({"floors": 3})
        with self.assertRaisesRegex(UserError, "First Number"):
            wizard.action_generate()

    def test_ninety_two_rows_from_four_numbers(self):
        opp = self._inspected(apartment_count=80, shop_count=12)
        wizard = self._wizard(
            opp, **{"studio": (30, 400.0), "1br": (40, 650.0), "2br": (10, 900.0), "shop": (12, 500.0)}
        )
        self.assertEqual((wizard.adding_residential, wizard.adding_commercial), (80, 12))
        wizard.action_generate()
        lines = opp.unit_line_ids
        self.assertEqual(len(lines), 92)
        self.assertEqual((opp.listed_apartment_count, opp.listed_shop_count), (80, 12))
        self.assertEqual(len(lines.filtered(lambda line: line.unit_type == "studio")), 30)
        self.assertEqual(set(lines.filtered(lambda line: line.unit_type == "2br").mapped("area_sqft")), {900.0})
        # 30 x 400 + 40 x 650 + 10 x 900 + 12 x 500
        self.assertEqual(opp.listed_area_sqft, 53_000.0)
        names = lines.mapped("name")
        self.assertEqual((names[0], names[79], names[80], names[91]), ("001", "080", "S01", "S12"))
        self.assertEqual(len(set(names)), 92)

    def test_the_list_it_writes_passes_the_gate_before_finance(self):
        """The point of the list is the reconciliation with the stated counts
        (BR-016). A generated list has to satisfy it like a typed one."""
        opp = self._inspected(apartment_count=5, shop_count=1)
        self._wizard(opp, **{"1br": (5, 700.0), "shop": (1, 300.0)}).action_generate()
        opp.furnishing = "unfurnished"
        opp._refuse_unless_the_inventory_is_complete()

    def test_a_second_run_carries_on_from_the_first(self):
        opp = self._inspected(apartment_count=5, shop_count=1)
        self._wizard(opp, **{"1br": (3, 700.0), "shop": (0, 0.0)}).action_generate()
        self._wizard(opp, **{"studio": (2, 400.0), "shop": (1, 300.0)}).action_generate()
        self.assertEqual(opp.unit_line_ids.mapped("name"), ["001", "002", "003", "004", "005", "S01"])

    def test_a_building_numbered_by_floor_keeps_its_own_numbers(self):
        opp = self._inspected(shop_count=0)
        wizard = self._wizard(opp, **{"1br": (3, 700.0)})
        wizard.line_ids.filtered(lambda line: line.unit_type == "1br").write({"prefix": "F-", "first_number": "101"})
        wizard.action_generate()
        self.assertEqual(opp.unit_line_ids.mapped("name"), ["F-101", "F-102", "F-103"])

    def test_a_number_already_on_the_list_is_refused_and_nothing_is_written(self):
        opp = self._inspected(apartment_count=5, shop_count=0)
        self._wizard(opp, **{"1br": (3, 700.0)}).action_generate()
        wizard = self._wizard(opp, **{"studio": (2, 400.0)})
        wizard.line_ids.filtered(lambda line: line.unit_type == "studio").first_number = "003"
        with self.assertRaises(UserError):
            wizard.action_generate()
        self.assertEqual(len(opp.unit_line_ids), 3)

    def test_letters_in_the_first_number_are_refused(self):
        wizard = self._wizard(self._inspected(), **{"1br": (2, 700.0)})
        wizard.line_ids.filtered(lambda line: line.unit_type == "1br").first_number = "G01"
        with self.assertRaises(UserError):
            wizard.action_generate()

    def test_nothing_entered_writes_nothing(self):
        with self.assertRaises(UserError):
            self._wizard(self._inspected(shop_count=0)).action_generate()

    def test_it_holds_to_the_stated_counts(self):
        """Catches the first run on production: twelve against every type on a
        building stated as 80 apartments and 12 shops, which left 48 and 24
        on the list. Offices count with shops, as they do on the list."""
        opp = self._inspected(apartment_count=80, shop_count=12)
        every_type = dict.fromkeys(("studio", "1br", "2br", "3br", "shop", "office"), (12, 500.0))
        wizard = self._wizard(opp, **every_type)
        self.assertEqual((wizard.remaining_apartments, wizard.remaining_shops), (32, -12))
        with self.assertRaisesRegex(UserError, "48 and 24"):
            wizard.action_generate()
        self.assertFalse(opp.unit_line_ids)

    def test_it_says_how_many_are_still_to_list(self):
        opp = self._inspected(apartment_count=80, shop_count=12)
        wizard = self._wizard(opp, **{"studio": (30, 400.0)})
        # The twelve shops arrived filled in, so none are left over.
        self.assertEqual((wizard.remaining_apartments, wizard.remaining_shops), (50, 0))
        wizard.action_generate()
        again = self._wizard(opp)
        self.assertEqual((again.remaining_apartments, again.remaining_shops), (50, 0))
        self.assertFalse(again.adding_commercial)

    def test_one_more_than_stated_is_refused_on_a_second_run(self):
        opp = self._inspected(apartment_count=5, shop_count=0)
        self._wizard(opp, **{"1br": (3, 700.0)}).action_generate()
        with self.assertRaises(UserError):
            self._wizard(opp, **{"studio": (3, 400.0)}).action_generate()
        self.assertEqual(len(opp.unit_line_ids), 3)
        self._wizard(opp, **{"studio": (2, 400.0)}).action_generate()
        self.assertEqual(opp.listed_apartment_count, 5)

    def test_starting_again_replaces_the_list_and_its_numbering(self):
        opp = self._inspected(apartment_count=5, shop_count=0)
        self._wizard(opp, **{"1br": (5, 700.0)}).action_generate()
        wizard = self._wizard(opp, **{"studio": (2, 400.0), "2br": (3, 900.0)})
        # Without the tick this is five more on a list that is already full.
        with self.assertRaises(UserError):
            wizard.action_generate()
        wizard.replace_existing = True
        self.assertEqual(wizard.remaining_apartments, 0)
        wizard.action_generate()
        self.assertEqual(opp.unit_line_ids.mapped("name"), ["001", "002", "003", "004", "005"])
        self.assertEqual(opp.unit_line_ids.mapped("unit_type"), ["studio", "studio", "2br", "2br", "2br"])

    def test_starting_again_with_too_many_leaves_the_old_list(self):
        opp = self._inspected(apartment_count=5, shop_count=0)
        self._wizard(opp, **{"1br": (5, 700.0)}).action_generate()
        wizard = self._wizard(opp, **{"studio": (6, 400.0)})
        wizard.replace_existing = True
        with self.assertRaises(UserError):
            wizard.action_generate()
        self.assertEqual(opp.unit_line_ids.mapped("unit_type"), ["1br"] * 5)

    def test_a_negative_count_is_refused(self):
        wizard = self._wizard(self._inspected())
        with self.assertRaises(ValidationError):
            wizard.line_ids[0].quantity = -1

    def test_it_cannot_add_to_a_list_that_has_become_units(self):
        """The list is closed once the units exist. The wizard writes through
        the list, so the list's rule holds here without a second copy of it."""
        opp = self._in_handover()
        # Room for one more by the stated count, so that it is the list that
        # refuses and not the count.
        opp.sudo().apartment_count += 1
        with self.assertRaisesRegex(UserError, "has been converted"):
            self._wizard(opp, **{"1br": (1, 700.0)}).action_generate()
        wizard = self._wizard(opp, **{"1br": (1, 700.0)})
        wizard.replace_existing = True
        with self.assertRaisesRegex(UserError, "has been converted"):
            wizard.action_generate()
