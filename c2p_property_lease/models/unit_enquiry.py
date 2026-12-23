"""A tenant's enquiry and the tenancy that comes of it (BRD §4.2, BR-037).

Before this the two knew nothing of each other: the unit asked about was words
in the lead's title, and whoever drafted the tenancy typed the person in again.
"""

from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

PROPERTY_GROUP = "c2p_property_lease.group_property_user"
SALES_GROUP = "sales_team.group_sale_salesman"


class CrmLead(models.Model):
    _inherit = "crm.lead"

    c2p_unit_id = fields.Many2one("c2p.unit", string="Unit", tracking=True, index=True, groups=PROPERTY_GROUP)
    c2p_lease_ids = fields.One2many("c2p.lease", "lead_id", string="Tenancies", groups=PROPERTY_GROUP)
    c2p_lease_count = fields.Integer(compute="_compute_c2p_lease_count", groups=PROPERTY_GROUP)

    @api.depends("c2p_lease_ids")
    def _compute_c2p_lease_count(self):
        for rec in self:
            rec.c2p_lease_count = len(rec.c2p_lease_ids)

    def action_create_tenancy(self):
        """Draft the tenancy from the enquiry. Only a draft: every check on
        signing and activation still applies to it."""
        self.ensure_one()
        if not self.c2p_unit_id:
            raise UserError(self.env._("Choose the unit the enquiry is for first."))
        if self.c2p_lease_ids.filtered(lambda r: r.state != "cancelled"):
            raise UserError(self.env._("This enquiry already has a tenancy."))
        if not self.partner_id:
            if not (self.contact_name or self.partner_name or self.email_from):
                raise UserError(self.env._("Set the Contact, or the person's name, first."))
            self._handle_partner_assignment(create_missing=True)
        start = fields.Date.context_today(self)
        lease = self.env["c2p.lease"].create(
            {
                "lead_id": self.id,
                "tenant_id": self.partner_id.id,
                "unit_id": self.c2p_unit_id.id,
                "annual_rent": self.c2p_unit_id.market_rent,
                "dewa_no": self.c2p_unit_id.dewa_no,
                # A starting point to edit, as the unit's rent is.
                "date_start": start,
                "date_end": start + relativedelta(years=1, days=-1),
            }
        )
        return lease._get_records_action()

    def action_view_tenancies(self):
        self.ensure_one()
        return self.c2p_lease_ids._get_records_action(name=self.env._("Tenancy"))


class C2pLease(models.Model):
    _inherit = "c2p.lease"

    lead_id = fields.Many2one("crm.lead", string="Enquiry", copy=False, index=True, groups=SALES_GROUP)

    def action_view_enquiry(self):
        self.ensure_one()
        return self.lead_id._get_records_action(name=self.env._("Enquiry"))


class C2pUnit(models.Model):
    _inherit = "c2p.unit"

    enquiry_count = fields.Integer(string="Open Enquiries", compute="_compute_enquiry_count", groups=SALES_GROUP)

    def _open_enquiry_domain(self):
        """Live leads for these units that have not become a tenancy. A lost
        lead is archived, so the ordinary search already leaves it out."""
        return [("c2p_unit_id", "in", self.ids), ("c2p_lease_ids", "=", False)]

    def _compute_enquiry_count(self):
        for rec in self:
            rec.enquiry_count = self.env["crm.lead"].search_count(rec._open_enquiry_domain())

    def action_view_enquiries(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Enquiries"),
            "res_model": "crm.lead",
            "view_mode": "list,form",
            "domain": self._open_enquiry_domain(),
            "context": {"default_c2p_unit_id": self.id, "default_type": "opportunity"},
        }
