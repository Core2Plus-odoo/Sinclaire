"""Fill an acquisition's unit list from counts.

Stage 3 of the Business Development workflow asks for the unit list, and the
list is what the units are created from. On a building of ninety units that
was ninety rows typed one at a time - asked for on the first real building
entered (23 December 2026): "can we make it self-populated when they add the
number of flats, how many studio, 1 BHK".

The wizard takes what Business Development knows at that point - so many of
each type, of about such a size - and writes the rows. It decides nothing the
list did not already allow: every row it writes can be edited or deleted
afterwards, and the list's own rules (one row per unit number, closed once the
units exist) are the list's, not repeated here.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from ..models.unit import COMMERCIAL_UNIT_TYPES
from ..models.unit import KITCHEN_TYPES
from ..models.unit import UNIT_TYPES

# How generated units are numbered when nobody says otherwise. Flats run
# 001, 002 ...; shops and offices run S01, S02 .... A building's real
# numbering follows its floors and is known only to whoever has walked it,
# so each line can give its own prefix and first number instead.
DEFAULT_RESIDENTIAL_WIDTH = 3
DEFAULT_COMMERCIAL_PREFIX = "S"
DEFAULT_COMMERCIAL_WIDTH = 2


def unit_numbers(prefix, first_number, quantity):
    """``quantity`` consecutive unit numbers, keeping the width they were typed in.

    ``("F-", "101", 3)`` gives F-101, F-102, F-103; ``("", "01", 3)`` gives
    01, 02, 03. The padding is read off the first number as written, so a
    building numbered 01 to 12 does not come out as 1 to 12.
    """
    text = (first_number or "").strip()
    if not text.isdigit():
        raise ValueError(first_number)
    start = int(text)
    return [f"{prefix or ''}{start + offset:0{len(text)}d}" for offset in range(quantity)]


class C2pOpportunityUnitGenerate(models.TransientModel):
    _name = "c2p.opportunity.unit.generate"
    _description = "Fill A Unit List From Counts"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, readonly=True, ondelete="cascade")
    stated_apartments = fields.Integer(related="opportunity_id.apartment_count", string="Apartments Stated")
    stated_shops = fields.Integer(related="opportunity_id.shop_count", string="Shops Stated")
    listed_apartments = fields.Integer(related="opportunity_id.listed_apartment_count", string="Already Listed")
    listed_shops = fields.Integer(related="opportunity_id.listed_shop_count", string="Already Listed (shops)")
    line_ids = fields.One2many("c2p.opportunity.unit.generate.line", "wizard_id", string="Units To Add")
    adding_residential = fields.Integer(compute="_compute_adding", string="Apartments To Add")
    adding_commercial = fields.Integer(compute="_compute_adding", string="Shops And Offices To Add")

    @api.model
    def default_get(self, fields_list):
        """One row per unit type, at nothing: a form to fill in, not a blank
        list to build. A type left at zero adds nothing."""
        defaults = super().default_get(fields_list)
        if "line_ids" in fields_list and not defaults.get("line_ids"):
            defaults["line_ids"] = [(0, 0, {"unit_type": key}) for key, _label in UNIT_TYPES]
        return defaults

    @api.depends("line_ids.quantity", "line_ids.unit_type")
    def _compute_adding(self):
        for rec in self:
            commercial = rec.line_ids.filtered(lambda line: line.unit_type in COMMERCIAL_UNIT_TYPES)
            rec.adding_commercial = sum(commercial.mapped("quantity"))
            rec.adding_residential = sum(rec.line_ids.mapped("quantity")) - rec.adding_commercial

    def _rows(self):
        """The unit-list rows this would write, in the order of the lines."""
        self.ensure_one()
        taken = {(line.name or "").strip().casefold() for line in self.opportunity_id.unit_line_ids}
        next_flat = self.opportunity_id.listed_apartment_count + 1
        next_shop = self.opportunity_id.listed_shop_count + 1
        rows, clashes = [], []
        for line in self.line_ids.filtered("quantity"):
            commercial = line.unit_type in COMMERCIAL_UNIT_TYPES
            if line.first_number:
                prefix, first = line.prefix, line.first_number
            elif commercial:
                prefix = line.prefix or DEFAULT_COMMERCIAL_PREFIX
                first = f"{next_shop:0{DEFAULT_COMMERCIAL_WIDTH}d}"
            else:
                prefix, first = line.prefix, f"{next_flat:0{DEFAULT_RESIDENTIAL_WIDTH}d}"
            try:
                names = unit_numbers(prefix, first, line.quantity)
            except ValueError:
                raise UserError(
                    self.env._(
                        "%(type)s: the first number must be digits only, such as 101 or 01. "
                        "Put any letters in the prefix.",
                        type=dict(UNIT_TYPES)[line.unit_type],
                    )
                ) from None
            if commercial:
                next_shop += line.quantity
            else:
                next_flat += line.quantity
            for name in names:
                key = name.casefold()
                if key in taken:
                    clashes.append(name)
                taken.add(key)
                rows.append(
                    {
                        "name": name,
                        "unit_type": line.unit_type,
                        "floor": line.floor,
                        "area_sqft": line.area_sqft,
                        "kitchen": line.kitchen,
                        "bathrooms": line.bathrooms,
                        "balconies": line.balconies,
                    }
                )
        if clashes:
            raise UserError(
                self.env._(
                    "These unit numbers are already on the list or would be written twice: %s. "
                    "Give the line a different prefix or first number.",
                    ", ".join(clashes[:10]),
                )
            )
        return rows

    def action_generate(self):
        self.ensure_one()
        rows = self._rows()
        if not rows:
            raise UserError(self.env._("Enter how many of at least one type."))
        self.opportunity_id.write({"unit_line_ids": [(0, 0, row) for row in rows]})
        return {"type": "ir.actions.act_window_close"}


class C2pOpportunityUnitGenerateLine(models.TransientModel):
    _name = "c2p.opportunity.unit.generate.line"
    _description = "Units Of One Type To Add To A Unit List"

    wizard_id = fields.Many2one("c2p.opportunity.unit.generate", required=True, ondelete="cascade")
    unit_type = fields.Selection(UNIT_TYPES, required=True)
    quantity = fields.Integer(string="How Many")
    area_sqft = fields.Float(string="Area Each (sq ft)")
    floor = fields.Char()
    kitchen = fields.Selection(KITCHEN_TYPES)
    bathrooms = fields.Integer()
    balconies = fields.Integer()
    prefix = fields.Char(help="Letters in front of the number, such as F- or Shop. Optional.")
    first_number = fields.Char(
        help="The number of the first unit, as it is written on the door: 101, or 01. "
        "Empty carries on from the units already listed."
    )

    @api.constrains("quantity", "area_sqft", "bathrooms", "balconies")
    def _check_counts_are_not_negative(self):
        for rec in self:
            if min(rec.quantity, rec.area_sqft, rec.bathrooms, rec.balconies) < 0:
                raise ValidationError(self.env._("Counts and areas cannot be negative."))
