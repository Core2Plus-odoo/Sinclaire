"""A tenant's enquiry and the tenancy that comes of it (BRD §4.2, BR-037).

Before this the two knew nothing of each other: the unit asked about was words
in the lead's title, and whoever drafted the tenancy typed the person in again.
"""

from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

from .unit import COMMERCIAL_UNIT_TYPES

PROPERTY_GROUP = "c2p_property_lease.group_property_user"

# NS-046. What the client's Tenant Quotation form states as the starting
# figures: commission at 5% of the annual rent and an Ejari fee of AED 250.
# Both are defaults on the enquiry and can be typed over there.
DEFAULT_COMMISSION_PCT = 5.0
DEFAULT_EJARI_FEE = 250.0
SALES_GROUP = "sales_team.group_sale_salesman"

# NS-035. The Notes field a leasing agent opens to blank; pre-filled with the
# questions the first call should answer and the documents a tenant is verified
# against, so the same things get asked every time and nothing is left to
# memory. Plain prompts with room to type after each; the agent deletes what
# does not apply. Not a model - these are notes, free text, and a field per
# question would be a schema for something that changes with how the team works.
LEASING_DISCOVERY_NOTES = """<p><strong>Tenant discovery — capture on the first call</strong></p>
<ul>
    <li>Budget (annual rent): </li>
    <li>Priorities / must-haves: </li>
    <li>Expected move-in date: </li>
    <li>Unit type &amp; size wanted (studio / 1BR / 2BR; sq ft): </li>
    <li>Preferred building / area / floor: </li>
    <li>Lease term &amp; number of cheques (1 / 4 / 6): </li>
    <li>Furnished or unfurnished: </li>
    <li>Occupants / household (or business type, if commercial): </li>
    <li>How they heard about us: </li>
</ul>
<p><strong>Client verification — collect and check</strong></p>
<ul>
    <li>Emirates ID (EID): </li>
    <li>Visa: </li>
    <li>Passport: </li>
    <li>Bank statement: </li>
</ul>"""

# BRD §4.2, BR-033: the eleven stages an enquiry passes through, in order.
# (name, the stage Odoo ships that becomes it, whether reaching it wins the
# enquiry). Four of Odoo's own are renamed rather than left beside ours: a
# pipeline with New and Enquiry in it has two first columns. Which stage wins
# is the client's to say (OD-39); the last does until they have.
LEASING_STAGES = [
    ("Enquiry", "crm.stage_lead1", False),
    ("Contacted", None, False),
    ("Qualified", "crm.stage_lead2", False),
    ("Viewing Scheduled", None, False),
    ("Viewed", None, False),
    ("Offer Made", "crm.stage_lead3", False),
    ("Negotiation", None, False),
    ("Reserved", None, False),
    ("Contract Signed", None, False),
    ("Registration Pending", None, False),
    ("Moved In", "crm.stage_lead4", True),
]
LEASING_STAGES_SET_UP = "c2p_property_lease.leasing_stages_set_up"


class CrmStage(models.Model):
    _inherit = "crm.stage"

    @api.model
    def _c2p_set_up_leasing_stages(self):
        """Put BR-033's stages on the pipeline, once for each database.

        Set-up of a standard app, which is the first rung: the stages are
        Odoo's own records and nothing here adds a field or a rule to them.

        A stage is found by its name before anything is made, because on the
        client's database these were set by hand on 24 December 2026 and a
        second Enquiry beside the first would be the defect this module keeps
        finding. And it runs once, marked by a parameter: after that the
        pipeline is the client's to rename, reorder or cut, and an upgrade
        that put a removed stage back would be taking that away.
        """
        params = self.env["ir.config_parameter"].sudo()
        if params.get_bool(LEASING_STAGES_SET_UP):
            return
        stages = self.sudo()
        names = {name for name, _standard, _wins in LEASING_STAGES}
        for position, (name, standard, wins) in enumerate(LEASING_STAGES, start=1):
            stage = stages.search([("name", "=", name)], limit=1)
            if not stage and standard:
                shipped = self.env.ref(standard, raise_if_not_found=False)
                if shipped and shipped.name not in names:
                    stage = shipped.sudo()
            values = {"name": name, "sequence": position, "is_won": wins}
            if stage:
                stage.write(values)
            else:
                stages.create(values)
        params.set_bool(LEASING_STAGES_SET_UP, True)


class CrmLead(models.Model):
    _inherit = "crm.lead"

    c2p_unit_id = fields.Many2one("c2p.unit", string="Unit", tracking=True, index=True, groups=PROPERTY_GROUP)
    c2p_lease_ids = fields.One2many("c2p.lease", "lead_id", string="Tenancies", groups=PROPERTY_GROUP)
    c2p_lease_count = fields.Integer(compute="_compute_c2p_lease_count", groups=PROPERTY_GROUP)

    # NS-036. The tenancy offer sent to a prospect: the quoted rent and the
    # terms it is offered on. The deposit and the per-cheque amount follow the
    # rent and the plan, computed in one place, so the quotation PDF and the
    # screen cannot show different numbers.
    c2p_offer_rent = fields.Monetary(
        string="Offered Annual Rent",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
        help="The annual rent quoted to the prospect. Defaults to the unit's market rent; the agent negotiates it.",
    )
    c2p_offer_cheques = fields.Selection(
        [("1", "1 cheque"), ("2", "2 cheques"), ("3", "3 cheques"), ("4", "4 cheques"), ("6", "6 cheques")],
        string="Payment Plan",
        default="4",
        groups=PROPERTY_GROUP,
    )
    c2p_deposit_pct = fields.Float(
        string="Security Deposit %",
        default=5.0,
        groups=PROPERTY_GROUP,
        help="Security cheque as a percentage of the annual rent. 5% for unfurnished residential in the agreement.",
    )
    c2p_offer_term_months = fields.Integer(string="Lease Term (months)", default=12, groups=PROPERTY_GROUP)
    c2p_offer_valid_days = fields.Integer(string="Offer Valid (days)", default=7, groups=PROPERTY_GROUP)
    c2p_offer_deposit = fields.Monetary(
        compute="_compute_offer",
        store=True,
        readonly=False,
        string="Security Deposit",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
    )
    c2p_offer_instalment = fields.Monetary(
        compute="_compute_offer",
        store=True,
        string="Per Cheque",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
    )
    c2p_offer_term_total = fields.Monetary(
        compute="_compute_offer",
        store=True,
        string="Whole-Term Contract Value",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
        help="The annual rent over the whole lease term - the total the tenant commits to. "
        "Equal to the annual rent for a one-year term; the multiple for a longer one.",
    )

    # NS-046. The client's points of 2 Jan 2027 (Leasing 1, 3, 4, 13): the
    # building and the expected move-in date on the enquiry, and the money the
    # Tenant Quotation form lists beside the rent - commission, VAT, the Ejari
    # fee, an admin fee and any advance already paid. The amounts that follow a
    # percentage are computed and can be typed over, as the client asked; a
    # change to the rent or the percentage works them out again.
    c2p_building_id = fields.Many2one(
        related="c2p_unit_id.building_id", string="Building", store=True, groups=PROPERTY_GROUP
    )
    c2p_expected_move_in = fields.Date(string="Expected Move-in Date", tracking=True, groups=PROPERTY_GROUP)
    c2p_is_commercial = fields.Boolean(
        compute="_compute_c2p_is_commercial",
        string="Commercial",
        groups=PROPERTY_GROUP,
        help="A shop or an office. Commercial rent carries VAT; residential rent is exempt.",
    )
    c2p_commission_pct = fields.Float(string="Commission %", default=DEFAULT_COMMISSION_PCT, groups=PROPERTY_GROUP)
    c2p_offer_commission = fields.Monetary(
        compute="_compute_quotation_charges",
        store=True,
        readonly=False,
        string="Commission",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
    )
    c2p_commission_vat = fields.Monetary(
        compute="_compute_quotation_vat",
        store=True,
        string="VAT on Commission",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
        help="At the company's default sales tax.",
    )
    c2p_rent_vat = fields.Monetary(
        compute="_compute_quotation_vat",
        store=True,
        string="VAT on Annual Rent",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
        help="Commercial units only, at the tax on the commercial rent product or the company's default sales tax.",
    )
    c2p_ejari_fee = fields.Monetary(
        string="Ejari Fee", default=DEFAULT_EJARI_FEE, groups=PROPERTY_GROUP, currency_field="company_currency"
    )
    c2p_admin_fee = fields.Monetary(string="Admin Fee", groups=PROPERTY_GROUP, currency_field="company_currency")
    c2p_advance_amount = fields.Monetary(
        string="Advance Received", groups=PROPERTY_GROUP, currency_field="company_currency"
    )
    c2p_advance_date = fields.Date(string="Advance Received On", groups=PROPERTY_GROUP)
    c2p_advance_ref = fields.Char(
        string="Advance Reference", groups=PROPERTY_GROUP, help="Receipt, transfer or cheque."
    )
    c2p_first_payment_total = fields.Monetary(
        compute="_compute_first_payment",
        store=True,
        string="Due With The First Payment",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
        help="First rent cheque and its VAT, security deposit, commission and its VAT, Ejari fee and admin fee.",
    )
    c2p_balance_on_signing = fields.Monetary(
        compute="_compute_first_payment",
        store=True,
        string="Balance After Advance",
        groups=PROPERTY_GROUP,
        currency_field="company_currency",
    )

    @api.depends("c2p_unit_id.unit_type")
    def _compute_c2p_is_commercial(self):
        for rec in self:
            rec.c2p_is_commercial = rec.c2p_unit_id.unit_type in COMMERCIAL_UNIT_TYPES

    @api.depends("c2p_offer_rent", "c2p_commission_pct")
    def _compute_quotation_charges(self):
        for rec in self:
            rec.c2p_offer_commission = rec.c2p_offer_rent * (rec.c2p_commission_pct or 0.0) / 100.0

    def _c2p_sales_tax(self, commercial_rent=False):
        """The tax a quotation line carries. Standard first: the rate is the
        one Accounting already holds, not a number typed here. Rent reads the
        commercial rent product's tax, so the quotation and the invoice that
        follows it cannot disagree; commission, and rent where that product has
        no tax of this company's, read the company's default sales tax."""
        self.ensure_one()
        company = self.company_id or self.env.company
        taxes = self.env["account.tax"]
        if commercial_rent:
            product = self.env.ref("c2p_property_lease.product_commercial_rent", raise_if_not_found=False)
            if product:
                taxes = product.sudo().taxes_id.filtered(lambda t: t.company_id == company)
        return taxes or company.sudo().account_sale_tax_id

    def _c2p_tax_on(self, amount, commercial_rent=False):
        self.ensure_one()
        taxes = self._c2p_sales_tax(commercial_rent=commercial_rent)
        if not taxes or not amount:
            return 0.0
        res = taxes.sudo().compute_all(amount, currency=self.company_currency)
        return res["total_included"] - res["total_excluded"]

    @api.depends("c2p_offer_commission", "c2p_offer_rent", "c2p_unit_id.unit_type", "company_id")
    def _compute_quotation_vat(self):
        for rec in self:
            rec.c2p_commission_vat = rec._c2p_tax_on(rec.c2p_offer_commission)
            rec.c2p_rent_vat = (
                rec._c2p_tax_on(rec.c2p_offer_rent, commercial_rent=True) if rec.c2p_is_commercial else 0.0
            )

    def _c2p_quotation_rows(self):
        """NS-046. The rent cheques of the Tenant Quotation form, each with the
        VAT it carries (commercial only). Built on the offer's own schedule, so
        the two printed documents cannot split the rent differently."""
        self.ensure_one()
        rows = self._c2p_offer_cheque_schedule()
        for row in rows:
            row["vat"] = self._c2p_tax_on(row["amount"], commercial_rent=True) if self.c2p_is_commercial else 0.0
        return rows

    @api.depends(
        "c2p_offer_rent",
        "c2p_offer_cheques",
        "c2p_offer_deposit",
        "c2p_offer_commission",
        "c2p_commission_vat",
        "c2p_rent_vat",
        "c2p_ejari_fee",
        "c2p_admin_fee",
        "c2p_advance_amount",
    )
    def _compute_first_payment(self):
        for rec in self:
            first = rec._c2p_quotation_rows()[0]
            rec.c2p_first_payment_total = (
                first["amount"]
                + first["vat"]
                + rec.c2p_offer_deposit
                + rec.c2p_offer_commission
                + rec.c2p_commission_vat
                + rec.c2p_ejari_fee
                + rec.c2p_admin_fee
            )
            rec.c2p_balance_on_signing = rec.c2p_first_payment_total - rec.c2p_advance_amount

    @api.depends("c2p_offer_rent", "c2p_deposit_pct", "c2p_offer_cheques", "c2p_offer_term_months")
    def _compute_offer(self):
        for rec in self:
            rec.c2p_offer_deposit = rec.c2p_offer_rent * (rec.c2p_deposit_pct or 0.0) / 100.0
            cheques = int(rec.c2p_offer_cheques) if rec.c2p_offer_cheques else 1
            rec.c2p_offer_instalment = rec.c2p_offer_rent / cheques if cheques else 0.0
            # NS-036. The same whole-term view the acquisition costing has, on the
            # offer: the annual rent carried over the agreed term, per unit.
            rec.c2p_offer_term_total = rec.c2p_offer_rent * (rec.c2p_offer_term_months or 0) / 12.0

    def _c2p_offer_cheque_schedule(self):
        """NS-041. The post-dated cheques the tenancy offer itemises: the annual
        rent split into the chosen number of equal cheques, the last carrying
        the rounding so they sum to the rent exactly, timed evenly across the
        year from handover. The single source the printed schedule reads, so the
        page and the Offer tab agree - derive, don't type. The cheque counts
        offered (1, 2, 3, 4, 6) all divide twelve, so the spacing is whole
        months."""
        self.ensure_one()
        cheques = int(self.c2p_offer_cheques) if self.c2p_offer_cheques else 1
        rent = self.c2p_offer_rent or 0.0
        currency = self.company_currency
        step = 12 // cheques if cheques else 12
        rows = []
        allocated = 0.0
        for number in range(1, cheques + 1):
            if number < cheques:
                amount = currency.round(rent / cheques) if currency else round(rent / cheques, 2)
            else:
                # The last cheque takes whatever rounding left, so the cheques
                # sum to the annual rent to the cent (test walks every count).
                amount = rent - allocated
            allocated += amount
            rows.append({"number": number, "amount": amount, "month": (number - 1) * step})
        return rows

    @api.model
    def default_get(self, fields_list):
        """NS-035. A new enquiry opens with the discovery and verification
        questions already in the Notes, so the agent fills answers rather than
        remembering what to ask. Only when the field is otherwise blank - it
        never writes over a note, and a lead created with its own description
        (an import, a merge) keeps it."""
        res = super().default_get(fields_list)
        if "description" in fields_list and not res.get("description"):
            res["description"] = LEASING_DISCOVERY_NOTES
        return res

    @api.depends("c2p_lease_ids")
    def _compute_c2p_lease_count(self):
        for rec in self:
            rec.c2p_lease_count = len(rec.c2p_lease_ids)

    @api.onchange("c2p_unit_id")
    def _onchange_c2p_unit_id_values_the_enquiry(self):
        """NS-033. A tenancy enquiry is worth the unit's rent, so the pipeline
        shows real money instead of the 0 a sale lead starts at - and the
        weighted pipeline and forecast mean something. Business Development can
        still type over it."""
        if self.c2p_unit_id and self.c2p_unit_id.market_rent:
            self.expected_revenue = self.c2p_unit_id.market_rent
            # NS-036. Seed the quoted rent from the unit too, so the quotation
            # starts from the asking rent; the agent negotiates it from there.
            self.c2p_offer_rent = self.c2p_unit_id.market_rent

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
        # NS-046. What was quoted is what the tenancy starts from: the agreed
        # rent, plan, deposit, commission and move-in date, so nothing is typed
        # a second time. An enquiry with no offer on it falls back to the unit.
        start = self.c2p_expected_move_in or fields.Date.context_today(self)
        quoted = bool(self.c2p_offer_rent)
        lease = self.env["c2p.lease"].create(
            {
                "lead_id": self.id,
                "tenant_id": self.partner_id.id,
                "unit_id": self.c2p_unit_id.id,
                "annual_rent": self.c2p_offer_rent or self.c2p_unit_id.market_rent,
                "cheque_count": (quoted and self.c2p_offer_cheques) or "4",
                "security_deposit": self.c2p_offer_deposit if quoted else 0.0,
                "commission": self.c2p_offer_commission if quoted else 0.0,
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
