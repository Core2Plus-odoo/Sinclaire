from odoo import api
from odoo import fields
from odoo import models


class LeaseTerminate(models.TransientModel):
    _name = "c2p.lease.terminate"
    _description = "Terminate Lease"

    lease_id = fields.Many2one("c2p.lease", required=True, readonly=True)
    currency_id = fields.Many2one(related="lease_id.currency_id")
    date_termination = fields.Date(required=True, default=fields.Date.context_today)
    deposit_held = fields.Monetary(related="lease_id.deposit_received", string="Deposit Held")
    deduction = fields.Monetary(string="Deductions", help="Damages, unpaid utilities or cleaning charges.")
    deduction_reason = fields.Char()
    refund_amount = fields.Monetary(compute="_compute_refund")

    @api.depends("deposit_held", "deduction")
    def _compute_refund(self):
        for rec in self:
            rec.refund_amount = max(rec.deposit_held - rec.deduction, 0.0)

    def action_terminate(self):
        self.ensure_one()
        lease = self.lease_id
        lease._set_state("terminated", date_end=self.date_termination)
        # Soft dependency: the field only exists when Subscriptions is installed.
        if lease.subscription_id and "subscription_state" in lease.subscription_id._fields:
            lease.subscription_id.write({"subscription_state": "6_churn"})
        lease.unit_id._set_state("vacant", current_lease_id=False)
        # A move-out case cannot be opened on a tenancy that has ended, so this
        # is the only chance to give the deposit back through the system.
        if lease._release_deposit() and self.deduction:
            lease.message_post(
                body=self.env._("The deductions still need an invoice. The credit note releases the whole deposit.")
            )
        lease.message_post(
            body=(
                f"Lease terminated on {self.date_termination}. Deposit held "
                f"{self.deposit_held:,.2f}, deductions {self.deduction:,.2f} "
                f"({self.deduction_reason or 'none'}), refund due {self.refund_amount:,.2f}."
            )
        )
        return {"type": "ir.actions.act_window_close"}
