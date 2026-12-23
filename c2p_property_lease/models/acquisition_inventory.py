"""What is in the building, and what was wrong with it on the day it was handed over.

Two lists that hang off `c2p.property.opportunity`, both asked for by the
client's Business Development workflow (received 22 December 2026):

- Stage 3, "Unit List & Unit Sizes". Until now an opportunity carried two
  counts - so many apartments, so many shops - and nothing said which. The
  units were typed in for the first time after conversion, by somebody reading
  the same floor plan a second time.
- Stage 7, with the note written beside it by hand: "Also add snag list".

Neither is a second source of truth for anything. The unit list becomes the
`c2p.unit` records at conversion and is closed from then on; a snag is about a
building that already exists and points at it.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .unit import COMMERCIAL_UNIT_TYPES
from .unit import UNIT_TYPES

SNAG_STATES = [
    ("open", "Open"),
    ("resolved", "Resolved"),
]

# Set by the two snag buttons. A convention for the audit trail, as on the
# opportunity itself: nothing privileged rests on it.
SNAG_MOVE_CONTEXT_KEY = "c2p_snag_state_recorded"


class C2pPropertyOpportunityUnit(models.Model):
    _name = "c2p.property.opportunity.unit"
    _description = "Unit Listed On A Property Opportunity"
    _order = "sequence, id"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="opportunity_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Unit No.", required=True)
    # The unit's own vocabulary, imported rather than repeated: the line turns
    # into a `c2p.unit` and a type that exists here and not there could not.
    unit_type = fields.Selection(UNIT_TYPES, default="1br", required=True)
    floor = fields.Char()
    area_sqft = fields.Float(string="Area (sq ft)")
    is_commercial = fields.Boolean(compute="_compute_is_commercial", store=True)
    note = fields.Char()

    @api.depends("unit_type")
    def _compute_is_commercial(self):
        for rec in self:
            rec.is_commercial = rec.unit_type in COMMERCIAL_UNIT_TYPES

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name"):
                vals["name"] = vals["name"].strip()
        records = super().create(vals_list)
        records._refuse_once_the_units_exist()
        return records

    def write(self, vals):
        self._refuse_once_the_units_exist()
        return super().write(vals)

    def unlink(self):
        self._refuse_once_the_units_exist()
        return super().unlink()

    def _refuse_once_the_units_exist(self):
        """The list is how the units come to exist. After that it is history.

        Left editable, it would be a second unit register that agrees with the
        real one on the day of conversion and on no day after it.
        """
        for rec in self:
            if rec.opportunity_id.building_id:
                raise UserError(
                    self.env._(
                        "%(name)s has been converted and its units now exist on the building. "
                        "Change them there; this list records what was agreed before.",
                        name=rec.opportunity_id.display_name,
                    )
                )

    @api.constrains("name", "opportunity_id")
    def _check_unit_number_unique_as_written(self):
        """The same rule `c2p.unit` applies (BR-016), a stage earlier.

        Two lines that differ only in case would pass here and then fail the
        unit's own check in the middle of conversion, after the building had
        been created.
        """
        for rec in self.filtered("name"):
            key = rec.name.strip().casefold()
            twins = rec.opportunity_id.unit_line_ids.filtered(
                lambda line, k=key: (line.name or "").strip().casefold() == k
            )
            if len(twins) > 1:
                raise ValidationError(
                    self.env._(
                        "Unit %(unit)s is listed more than once on %(name)s.",
                        unit=rec.name,
                        name=rec.opportunity_id.display_name,
                    )
                )

    @api.constrains("area_sqft")
    def _check_area_is_not_negative(self):
        for rec in self:
            if rec.area_sqft < 0:
                raise ValidationError(self.env._("A unit's area cannot be negative."))


class C2pHandoverSnag(models.Model):
    _name = "c2p.handover.snag"
    _description = "Snag Found At Building Handover"
    _inherit = ["mail.thread"]
    _order = "state, id"

    opportunity_id = fields.Many2one("c2p.property.opportunity", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="opportunity_id.company_id", store=True, index=True)
    building_id = fields.Many2one(related="opportunity_id.building_id", store=True, index=True)
    unit_id = fields.Many2one(
        "c2p.unit",
        string="Unit",
        domain="[('building_id', '=', building_id)]",
        help="Leave empty for something in the common areas or the building as a whole.",
    )
    name = fields.Char(string="What Is Wrong", required=True, tracking=True)
    location = fields.Char(string="Where", help="Lobby, roof, the kitchen of 204 - enough for somebody to find it.")
    state = fields.Selection(SNAG_STATES, default="open", required=True, tracking=True)
    raised_by_id = fields.Many2one("res.users", string="Raised By", readonly=True)
    raised_on = fields.Date(readonly=True)
    resolved_by_id = fields.Many2one("res.users", string="Resolved By", readonly=True, copy=False)
    resolved_on = fields.Date(readonly=True, copy=False)
    resolution_note = fields.Char(string="How It Was Put Right")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["state"] = "open"
            vals["raised_by_id"] = self.env.uid
            vals["raised_on"] = fields.Date.context_today(self)
        records = super().create(vals_list)
        for rec in records:
            if not rec.opportunity_id.building_id:
                raise UserError(
                    self.env._(
                        "A snag is something wrong with a building that has been handed to us. "
                        "%(name)s has not reached its handover yet.",
                        name=rec.opportunity_id.display_name,
                    )
                )
        return records

    def write(self, vals):
        if "state" in vals and not self.env.context.get(SNAG_MOVE_CONTEXT_KEY):
            raise UserError(self.env._("A snag is resolved or reopened with its buttons, which record who did it."))
        return super().write(vals)

    @api.constrains("unit_id", "opportunity_id")
    def _check_unit_is_in_this_building(self):
        for rec in self.filtered("unit_id"):
            if rec.unit_id.building_id != rec.building_id:
                raise ValidationError(
                    self.env._(
                        "Unit %(unit)s is not in %(building)s.",
                        unit=rec.unit_id.display_name,
                        building=rec.building_id.display_name,
                    )
                )

    def action_resolve(self):
        for rec in self:
            if rec.state != "open":
                raise UserError(self.env._("%s is already resolved.", rec.name))
        self.with_context(**{SNAG_MOVE_CONTEXT_KEY: True}).write(
            {"state": "resolved", "resolved_by_id": self.env.uid, "resolved_on": fields.Date.context_today(self)}
        )

    def action_reopen(self):
        for rec in self:
            if rec.state != "resolved":
                raise UserError(self.env._("%s is still open.", rec.name))
        self.with_context(**{SNAG_MOVE_CONTEXT_KEY: True}).write(
            {"state": "open", "resolved_by_id": False, "resolved_on": False}
        )
