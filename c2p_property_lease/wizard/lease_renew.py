from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models

from ..models.document_requirement import SATISFIED


class LeaseRenew(models.TransientModel):
    _name = "c2p.lease.renew"
    _description = "Renew Lease"

    lease_id = fields.Many2one("c2p.lease", required=True, readonly=True)
    currency_id = fields.Many2one(related="lease_id.currency_id")
    current_rent = fields.Monetary(related="lease_id.annual_rent", string="Current Rent")
    new_rent = fields.Monetary(required=True)
    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)
    cheque_count = fields.Selection(related="lease_id.cheque_count", readonly=False)
    increase_pct = fields.Float(compute="_compute_increase", string="Increase %")
    rera_warning = fields.Char(compute="_compute_increase")

    @api.onchange("lease_id")
    def _onchange_lease(self):
        if self.lease_id:
            self.date_start = self.lease_id.date_end + relativedelta(days=1)
            self.date_end = self.date_start + relativedelta(years=1, days=-1)
            self.new_rent = self.lease_id.annual_rent

    @api.depends("new_rent", "current_rent")
    def _compute_increase(self):
        """RERA caps renewal increases by how far the current rent sits below the market index."""
        for rec in self:
            cur = rec.current_rent or 0.0
            rec.increase_pct = ((rec.new_rent - cur) / cur * 100.0) if cur else 0.0
            unit = rec.lease_id.unit_id
            msg = ""
            if unit.rera_index_low and cur:
                gap = (unit.rera_index_low - cur) / unit.rera_index_low * 100.0
                if gap <= 10:
                    cap = 0
                elif gap <= 20:
                    cap = 5
                elif gap <= 30:
                    cap = 10
                elif gap <= 40:
                    cap = 15
                else:
                    cap = 20
                if rec.increase_pct > cap:
                    msg = (
                        f"Proposed increase of {rec.increase_pct:.1f}% exceeds the RERA calculator "
                        f"cap of {cap}% for this unit. Review before issuing the renewal notice."
                    )
                else:
                    msg = f"Within the RERA cap of {cap}% for this unit."
            rec.rera_warning = msg

    def _carry_documents(self, old, new):
        """The same tenant's verified application papers, where still in date,
        go onto the renewal. Contract and move-in papers are the new term's.
        Whether an ID must be re-verified at renewal is OD-31."""
        Check = self.env["c2p.document.check"].sudo()
        done = {
            line.requirement_id: line
            for line in old.sudo().document_check_ids
            if line.stage == "tenant_application"
            and line.level == SATISFIED
            and (not line.expires_on or line.expires_on >= new.date_start)
        }
        for line in Check.search([("lease_id", "=", new.id), ("requirement_id", "in", [r.id for r in done])]):
            source = done[line.requirement_id]
            line.write(
                {
                    "state": source.state,
                    "attachment_ids": [(6, 0, source.attachment_ids.ids)],
                    "expires_on": source.expires_on,
                    "received_by_id": source.received_by_id.id,
                    "received_on": source.received_on,
                    "verified_by_id": source.verified_by_id.id,
                    "verified_on": source.verified_on,
                    "waiver_reason": source.waiver_reason,
                    "waiver_approved_by_id": source.waiver_approved_by_id.id,
                }
            )

    def action_renew(self):
        self.ensure_one()
        old = self.lease_id
        new = old.copy(
            {
                "name": "New",
                "date_start": self.date_start,
                "date_end": self.date_end,
                "annual_rent": self.new_rent,
                "cheque_count": self.cheque_count,
                "state": "draft",
                "subscription_id": False,
                "ejari_no": False,
                "ejari_date": False,
                "renewed_from_id": old.id,
            }
        )
        # A renewal is a new tenancy, so BR-075 applies to it: it cannot start
        # with its cheques missing unless an exception is approved. The renewal
        # cheques cannot exist yet - they are written against the new term - so
        # the wizard drafts the successor and leaves activating it to the normal
        # gated path.
        #
        # BRD §3.2 keeps Renewed distinct from Expired: one ended because a
        # successor took over, the other because nobody renewed it. A successor
        # that has not started has not taken over, so the outgoing tenancy stays
        # running until it does - closing it on the strength of a draft renewal
        # would leave the unit occupied by a tenancy the system calls finished.
        self._carry_documents(old, new)
        if new.cheques_complete and not new._tenant_documents_short_of("tenant_application", "tenant_contract"):
            # Activation closes `old` as Renewed: it is the successor taking
            # over, and doing it there covers the later, manual activation of
            # a renewal drafted below as well as this one.
            new.action_activate()
        else:
            new.message_post(
                body=self.env._(
                    "Renewal drafted from %(old)s. Register the renewal cheques (or request a cheque "
                    "exception, BRD §5.1), complete the new contract documents and activate it. "
                    "%(old)s stays running until this "
                    "tenancy starts.",
                    old=old.name,
                )
            )
        return {"type": "ir.actions.act_window", "res_model": "c2p.lease", "res_id": new.id, "view_mode": "form"}
