from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError


class PdcRegister(models.TransientModel):
    _name = "c2p.pdc.register"
    _description = "Register Post-Dated Cheques"

    lease_id = fields.Many2one("c2p.lease", required=True, readonly=True)
    currency_id = fields.Many2one(related="lease_id.currency_id")
    # One rule for the journal, and it is the tenancy's (NS-029). This window
    # looked for a journal coded PDCR and for nothing else, while
    # `c2p.lease._cheque_journal` - which puts the schedule's expected cheques
    # on a journal - falls back to a bank journal where the database has no
    # PDC journal. The client's has none: its expected cheques went on Bank,
    # and this box opened empty on every tenancy for somebody to choose Bank
    # by hand. It also read the session's company where the tenancy's is meant.
    #
    # A proposal, as `tenant_kind` is on the tenancy: made when the tenancy is
    # set, and whoever is taking the cheques in may choose another.
    journal_id = fields.Many2one(
        "account.journal",
        string="PDC Journal",
        required=True,
        domain="[('type','in',('bank','cash'))]",
        compute="_compute_journal_id",
        store=True,
        readonly=False,
        precompute=True,
    )
    first_maturity = fields.Date(required=True, default=fields.Date.context_today)
    bank_name = fields.Char(string="Drawn On", required=True)
    first_cheque_no = fields.Char(required=True, help="Subsequent cheque numbers increment from this one.")
    line_ids = fields.One2many("c2p.pdc.register.line", "wizard_id", string="Cheques")

    # BR-043 / BRD §4.2.2. Whoever is taking cheques in at the counter needs to
    # know whose name to ask for before the tenant writes them, not after. Under
    # Owner Management that is the landlord, and a cheque made out to the wrong
    # party has to go back to the tenant to be rewritten.
    payee_partner_id = fields.Many2one("res.partner", compute="_compute_payee_hint", string="Cheques Payable To")
    payee_is_landlord = fields.Boolean(compute="_compute_payee_hint")

    # Said on the form before anything is typed: opened on a tenancy whose
    # cheques are in, this window used to offer the whole schedule again, and
    # on 24 December 2026 a tenancy of four instalments ended up with eight.
    standing_note = fields.Char(compute="_compute_standing_note")

    @api.depends("lease_id")
    def _compute_journal_id(self):
        for rec in self:
            rec.journal_id = rec.lease_id._cheque_journal() if rec.lease_id else False

    @api.depends("lease_id")
    def _compute_standing_note(self):
        for rec in self:
            held = len(rec.lease_id._standing_cheques()) if rec.lease_id else 0
            rec.standing_note = (
                rec.env._(
                    "This tenancy already has %(held)s cheque(s) registered, so only instalments "
                    "without one are listed below. To replace a cheque, or to add a second one "
                    "for the same instalment, use the tenancy's cheque list.",
                    held=held,
                )
                if held
                else False
            )

    @api.depends("lease_id")
    def _compute_payee_hint(self):
        for rec in self:
            building = rec.lease_id.building_id
            if building._rent_is_collected_for_owner():
                rec.payee_partner_id = building.owner_id
                rec.payee_is_landlord = True
            else:
                rec.payee_partner_id = rec.lease_id.company_id.partner_id
                rec.payee_is_landlord = False

    @api.onchange("lease_id", "first_maturity", "first_cheque_no", "bank_name")
    def _onchange_generate(self):
        if not (self.lease_id and self.first_maturity and self.first_cheque_no):
            return
        # The tenancy's own schedule, not a second copy of it. This wizard
        # carried its own months-per-instalment map, and when the 3-cheque
        # schedule was added to the lease the copy here never gained it - so
        # registering cheques on a 3-cheque lease raised KeyError.
        try:
            base = int("".join(c for c in self.first_cheque_no if c.isdigit()))
        except ValueError:
            base = 0
        # And only the part of it no cheque stands for yet (BR-113).
        schedule = self.lease_id._cheques_still_to_write(self.lease_id._cheque_schedule(self.first_maturity))
        lines = []
        for i, (maturity, amount) in enumerate(schedule):
            lines.append(
                (
                    0,
                    0,
                    {
                        "maturity_date": maturity,
                        "amount": amount,
                        "cheque_no": str(base + i) if base else self.first_cheque_no,
                        "bank_name": self.bank_name,
                        "drawer_partner_id": self.lease_id.tenant_id.id,
                    },
                )
            )
        self.line_ids = [(5, 0, 0), *lines]

    def action_confirm(self):
        self.ensure_one()
        if not self.line_ids:
            if self.lease_id._standing_cheques():
                raise UserError(
                    self.env._(
                        "Every instalment of %(lease)s already has a cheque, so there is nothing "
                        "to register. Open the tenancy's cheque list to replace one or to add another.",
                        lease=self.lease_id.display_name,
                    )
                )
            raise UserError(self.env._("Generate the cheque schedule before confirming."))
        # Checked here and not only when the lines are proposed: they can be
        # typed, and the cheques on the tenancy can change while this is open.
        self.lease_id._refuse_second_schedule(self.line_ids.mapped("maturity_date"))
        method_line = self.journal_id.inbound_payment_method_line_ids[:1]
        payments = self.env["account.payment"]
        for line in self.line_ids:
            payments |= self.env["account.payment"].create(
                {
                    "payment_type": "inbound",
                    "partner_type": "customer",
                    "partner_id": self.lease_id.tenant_id.id,
                    "amount": line.amount,
                    "date": line.maturity_date,
                    "journal_id": self.journal_id.id,
                    "payment_method_line_id": method_line.id if method_line else False,
                    "company_id": self.lease_id.company_id.id,
                    "lease_id": self.lease_id.id,
                    "cheque_no": line.cheque_no,
                    "cheque_bank": line.bank_name,
                    "maturity_date": line.maturity_date,
                    # BR-047: the debtor is the tenant either way - partner_id
                    # above - but the drawer is whoever actually signed, and a
                    # third-party cheque is only visible if that is recorded.
                    "drawer_partner_id": line.drawer_partner_id.id or self.lease_id.tenant_id.id,
                    "pdc_state": "held",
                    "memo": f"PDC {line.cheque_no} {line.bank_name} – {self.lease_id.unit_id.display_name}",
                }
            )
        return self.lease_id.action_view_pdcs()


class PdcRegisterLine(models.TransientModel):
    _name = "c2p.pdc.register.line"
    _description = "PDC Schedule Line"
    _order = "maturity_date"

    wizard_id = fields.Many2one("c2p.pdc.register", ondelete="cascade")
    currency_id = fields.Many2one(related="wizard_id.currency_id")
    maturity_date = fields.Date(required=True)
    amount = fields.Monetary(required=True)
    cheque_no = fields.Char(required=True)
    bank_name = fields.Char(string="Drawn On")
    drawer_partner_id = fields.Many2one(
        "res.partner",
        string="Signed By",
        help="Leave as the tenant unless somebody else signed this cheque on their behalf.",
    )
