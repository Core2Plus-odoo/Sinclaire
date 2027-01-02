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

It does hold to the stated counts. The first run on production put twelve
against every type and left a building stated as 80 apartments and 12 shops
with 48 and 24 on its list - and the question "how can listed differ from
stated?". The reconciliation before Finance (BR-016) would have refused that
list anyway; the wizard now refuses it at the point it is made, and says how
many are still to list while the numbers are being typed.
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
# The stated count is of "shops", and counts offices with them. The shops
# still to list arrive against this type; move some to Office if that is
# what they are.
PREFILLED_COMMERCIAL_TYPE = "shop"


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
    stated_shops = fields.Integer(related="opportunity_id.shop_count", string="Shops And Offices Stated")
    listed_apartments = fields.Integer(related="opportunity_id.listed_apartment_count", string="Apartments Listed")
    listed_shops = fields.Integer(related="opportunity_id.listed_shop_count", string="Shops And Offices Listed")
    line_ids = fields.One2many("c2p.opportunity.unit.generate.line", "wizard_id", string="Units To Add")
    adding_residential = fields.Integer(compute="_compute_adding", string="Apartments To Add")
    adding_commercial = fields.Integer(compute="_compute_adding", string="Shops And Offices To Add")
    replace_existing = fields.Boolean(
        string="Start The List Again",
        help="Remove the rows already on the list and write it afresh from the numbers below. "
        "Anything typed on those rows - sizes, DEWA numbers, rents - goes with them.",
    )
    remaining_apartments = fields.Integer(compute="_compute_adding", string="Still To List")
    remaining_shops = fields.Integer(compute="_compute_adding", string="Still To List (shops)")

    @api.model
    def default_get(self, fields_list):
        """One row per unit type, at nothing: a form to fill in, not a blank
        list to build. A type left at zero adds nothing."""
        defaults = super().default_get(fields_list)
        if "line_ids" in fields_list and not defaults.get("line_ids"):
            # The shops still to list are known the moment the wizard opens,
            # so they arrive filled in. The apartments are not: the stated
            # count does not say how many are studios and how many one-beds.
            opp = self.env["c2p.property.opportunity"].browse(defaults.get("opportunity_id"))
            shops = max(opp.shop_count - opp.listed_shop_count, 0) if opp else 0
            defaults["line_ids"] = [
                (0, 0, {"unit_type": key, "quantity": shops if key == PREFILLED_COMMERCIAL_TYPE else 0})
                for key, _label in UNIT_TYPES
            ]
        return defaults

    def _listed(self):
        """(apartments, shops) the list will hold before this run adds to it."""
        self.ensure_one()
        if self.replace_existing:
            return 0, 0
        return self.opportunity_id.listed_apartment_count, self.opportunity_id.listed_shop_count

    @api.depends(
        "line_ids.quantity",
        "line_ids.floors",
        "line_ids.unit_type",
        "replace_existing",
        "opportunity_id.apartment_count",
        "opportunity_id.shop_count",
        "opportunity_id.listed_apartment_count",
        "opportunity_id.listed_shop_count",
    )
    def _compute_adding(self):
        for rec in self:
            commercial = rec.line_ids.filtered(lambda line: line.unit_type in COMMERCIAL_UNIT_TYPES)
            rec.adding_commercial = sum(commercial.mapped("total"))
            rec.adding_residential = sum(rec.line_ids.mapped("total")) - rec.adding_commercial
            apartments, shops = rec._listed() if rec.opportunity_id else (0, 0)
            rec.remaining_apartments = rec.opportunity_id.apartment_count - apartments - rec.adding_residential
            rec.remaining_shops = rec.opportunity_id.shop_count - shops - rec.adding_commercial

    def _refuse_more_than_stated(self):
        """The list may be shorter than the stated counts while it is being
        built, floor by floor. It may not be longer."""
        self.ensure_one()
        if self.remaining_apartments >= 0 and self.remaining_shops >= 0:
            return
        opp = self.opportunity_id
        raise UserError(
            self.env._(
                "%(name)s is stated as %(apartments)s apartments and %(shops)s shops and offices. "
                "With these numbers the list would hold %(would_apartments)s and %(would_shops)s. "
                "Change the numbers here - or, if the stated counts are what is wrong, "
                "correct them on the building first.",
                name=opp.display_name,
                apartments=opp.apartment_count,
                shops=opp.shop_count,
                would_apartments=opp.apartment_count - self.remaining_apartments,
                would_shops=opp.shop_count - self.remaining_shops,
            )
        )

    def _rows(self):
        """The unit-list rows this would write, in the order of the lines."""
        self.ensure_one()
        kept = self.env["c2p.property.opportunity.unit"] if self.replace_existing else self.opportunity_id.unit_line_ids
        taken = {(line.name or "").strip().casefold() for line in kept}
        listed_apartments, listed_shops = self._listed()
        next_flat = listed_apartments + 1
        next_shop = listed_shops + 1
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
            floors = max(line.floors, 1)
            if floors > 1 and not (line.first_number and (line.floor or "").strip().isdigit()):
                raise UserError(
                    self.env._(
                        "%(type)s: to repeat a row over %(floors)s floors, give it a numeric Floor and a "
                        "First Number such as 101.",
                        type=dict(UNIT_TYPES)[line.unit_type],
                        floors=floors,
                    )
                )
            try:
                # (unit number, floor) for every floor the row repeats on.
                names = [
                    (name, str(int(line.floor) + level) if floors > 1 else line.floor)
                    for level in range(floors)
                    for name in unit_numbers(prefix, str(int(first) + 100 * level).zfill(len(first)), line.quantity)
                ]
            except ValueError:
                raise UserError(
                    self.env._(
                        "%(type)s: the first number must be digits only, such as 101 or 01. "
                        "Put any letters in the prefix.",
                        type=dict(UNIT_TYPES)[line.unit_type],
                    )
                ) from None
            if commercial:
                next_shop += line.total
            else:
                next_flat += line.total
            for name, floor in names:
                key = name.casefold()
                if key in taken:
                    clashes.append(name)
                taken.add(key)
                rows.append(
                    {
                        "name": name,
                        "unit_type": line.unit_type,
                        "floor": floor,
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
        self._refuse_more_than_stated()
        # One write, so a refusal by the list leaves the old rows in place.
        removed = [(2, line.id) for line in self.opportunity_id.unit_line_ids] if self.replace_existing else []
        self.opportunity_id.write({"unit_line_ids": removed + [(0, 0, row) for row in rows]})
        return {"type": "ir.actions.act_window_close"}


class C2pOpportunityUnitGenerateLine(models.TransientModel):
    _name = "c2p.opportunity.unit.generate.line"
    _description = "Units Of One Type To Add To A Unit List"

    wizard_id = fields.Many2one("c2p.opportunity.unit.generate", required=True, ondelete="cascade")
    unit_type = fields.Selection(UNIT_TYPES, required=True)
    quantity = fields.Integer(string="How Many", help="On one floor, where Floors is more than one.")
    # NS-049. Client point, Business Development 3: a building with the same
    # units on every floor is typed once. Each further floor takes the next
    # floor number and adds 100 to the first unit number: 101-104, 201-204.
    floors = fields.Integer(
        default=1,
        help="How many floors repeat this row. More than one needs a numeric Floor and a First Number "
        "such as 101; each floor above adds one to the floor and 100 to the unit numbers.",
    )
    total = fields.Integer(compute="_compute_total", string="Units")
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

    @api.depends("quantity", "floors")
    def _compute_total(self):
        for rec in self:
            rec.total = rec.quantity * max(rec.floors, 1)

    @api.constrains("quantity", "area_sqft", "bathrooms", "balconies", "floors")
    def _check_counts_are_not_negative(self):
        for rec in self:
            if min(rec.quantity, rec.area_sqft, rec.bathrooms, rec.balconies, rec.floors) < 0:
                raise ValidationError(self.env._("Counts and areas cannot be negative."))
