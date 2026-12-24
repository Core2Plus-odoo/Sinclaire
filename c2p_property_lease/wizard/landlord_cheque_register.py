from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

from ..models.head_lease import CHEQUE_PLAN


class LandlordChequeRegister(models.TransientModel):
    _name = "c2p.landlord.cheque.register"
    _description = "Issue Landlord Cheques"

    head_lease_id = fields.Many2one("c2p.head.lease", required=True, readonly=True)
    currency_id = fields.Many2one(related="head_lease_id.currency_id")
    journal_id = fields.Many2one(
        "account.journal",
        required=True,
        domain="[('type', '=', 'bank'), ('company_id', '=', company_id)]",
        help="The bank account these cheques are drawn on.",
    )
    company_id = fields.Many2one(related="head_lease_id.company_id")
    first_maturity = fields.Date(required=True)
    first_cheque_no = fields.Char(string="First Cheque No.")
    line_ids = fields.One2many("c2p.landlord.cheque.line", "wizard_id")

    # As on the tenant's side: say what is already in before offering lines.
    standing_note = fields.Char(compute="_compute_standing_note")

    @api.depends("head_lease_id")
    def _compute_standing_note(self):
        for rec in self:
            held = len(rec.head_lease_id._standing_cheques()) if rec.head_lease_id else 0
            rec.standing_note = (
                rec.env._(
                    "This head lease already has %(held)s cheque(s) issued, so only instalments "
                    "without one are listed below. To replace a cheque, or to add a second one "
                    "for the same instalment, use the head lease's cheque list.",
                    held=held,
                )
                if held
                else False
            )

    @api.onchange("head_lease_id", "first_maturity", "first_cheque_no")
    def _onchange_schedule(self):
        if not self.head_lease_id:
            return
        if not self.first_maturity:
            self.first_maturity = self.head_lease_id.date_start
        self.line_ids = [(5, 0, 0), *self._build_schedule()]

    def _build_schedule(self):
        lease = self.head_lease_id
        count = int(lease.cheque_count)
        step = CHEQUE_PLAN[count]
        base = None
        if self.first_cheque_no and self.first_cheque_no.isdigit():
            base = int(self.first_cheque_no)
        first = self.first_maturity or lease.date_start
        # A year of the signed schedule, less whatever already has a cheque
        # (BR-113). Run again for the second year of a longer term, this
        # offers that year; run again for the same one, it offers nothing.
        schedule = lease._cheques_still_to_write(
            [(first + relativedelta(months=step * i), lease.instalment_amount) for i in range(count)]
        )
        return [
            (
                0,
                0,
                {
                    "maturity_date": due,
                    "amount": amount,
                    "cheque_no": str(base + i) if base is not None else self.first_cheque_no,
                },
            )
            for i, (due, amount) in enumerate(schedule)
        ]

    def action_issue(self):
        self.ensure_one()
        lease = self.head_lease_id
        if not self.line_ids:
            if lease._standing_cheques():
                raise UserError(
                    self.env._(
                        "Every instalment of %(lease)s from that date already has a cheque, so "
                        "there is nothing to issue. Open Landlord Cheques on the head lease to "
                        "replace one or to add another.",
                        lease=lease.display_name,
                    )
                )
            raise UserError(self.env._("Generate the cheque schedule before issuing."))
        # Checked here and not only when the lines are proposed: they can be
        # typed, and the cheques on the head lease can change while this is open.
        lease._refuse_second_schedule(self.line_ids.mapped("maturity_date"))
        method_line = self.journal_id.outbound_payment_method_line_ids[:1]
        if not method_line:
            raise UserError(
                self.env._(
                    "%s has no outbound payment method, so cheques cannot be issued from it.",
                    self.journal_id.display_name,
                )
            )
        Payment = self.env["account.payment"]
        for line in self.line_ids:
            Payment.create(
                {
                    "partner_id": lease.landlord_id.id,
                    "partner_type": "supplier",
                    "payment_type": "outbound",
                    "amount": line.amount,
                    "date": line.maturity_date,
                    "journal_id": self.journal_id.id,
                    "payment_method_line_id": method_line.id,
                    "company_id": lease.company_id.id,
                    "head_lease_id": lease.id,
                    "cheque_no": line.cheque_no,
                    "cheque_bank": self.journal_id.name,
                    "maturity_date": line.maturity_date,
                    "pdc_state": "held",
                }
            )
        return lease.action_view_cheques()


class LandlordChequeLine(models.TransientModel):
    _name = "c2p.landlord.cheque.line"
    _description = "Landlord Cheque Schedule Line"
    _order = "maturity_date"

    wizard_id = fields.Many2one("c2p.landlord.cheque.register", required=True, ondelete="cascade")
    currency_id = fields.Many2one(related="wizard_id.currency_id")
    maturity_date = fields.Date(required=True)
    amount = fields.Monetary(required=True)
    cheque_no = fields.Char(string="Cheque No.")
