"""The rules an approval request keeps once one of our records rests on it.

A request raised by hand in Approvals is untouched by anything here. One
raised from a cheque exception, a cheque hold or a third-party undertaking
decides something, so its approvers are fixed when it is raised, a decision on
it is recorded only by the approver it belongs to, and it stops moving once
the record it decides has been decided.

The rules sit on the approver lines and on `write`, not on the Approve and
Refuse buttons, because the buttons are not the only writers: a line's status
is a field like any other. Every name added to Odoo's own models here carries
a `c2p` prefix, so nothing of ours can meet a method of the app's by accident.
"""

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError

from .approval_linked import DECIDED_STATUSES

LINKED_MIXIN = "c2p.approval.linked.mixin"

# What the request was raised as. `request_status` is computed from the
# approver lines and is here because a computed field is still a writable one.
FROZEN_REQUEST_FIELDS = ("category_id", "request_owner_id", "request_status")

# What makes a line the line of a particular approver on a particular request.
FROZEN_LINE_FIELDS = ("user_id", "required", "request_id")


class ApprovalRequest(models.Model):
    _inherit = "approval.request"

    c2p_linked_label = fields.Char(
        string="Raised From",
        compute="_compute_c2p_linked_label",
        compute_sudo=True,
        help="The property record this request decides, where it was raised from one.",
    )

    def _c2p_linked_records(self):
        """The records whose decision rests on these requests, a recordset per model.

        Found from the models that carry the link rather than from a list of
        them kept here, so a fourth one cannot be added and forgotten. Read
        with sudo: an approver is bound by these rules whether or not they
        hold any right on the property records.
        """
        found = []
        if not self.ids:
            return found
        for name in self.env.registry.descendants([LINKED_MIXIN], "_inherit"):
            model = self.env[name]
            if model._abstract:
                continue
            records = model.sudo().search([("approval_request_id", "in", self.ids)])
            if records:
                found.append(records)
        return found

    def _compute_c2p_linked_label(self):
        for request in self:
            labels = [
                f"{records._description}: {record.display_name}"
                for records in request._c2p_linked_records()
                for record in records
            ]
            request.c2p_linked_label = ", ".join(labels) or False

    def action_c2p_open_linked(self):
        self.ensure_one()
        record = next((records[:1] for records in self._c2p_linked_records()), None)
        if not record:
            return False
        return {
            "type": "ir.actions.act_window",
            "res_model": record._name,
            "res_id": record.id,
            "view_mode": "form",
        }

    def write(self, vals):
        if any(field in vals for field in FROZEN_REQUEST_FIELDS) and self._c2p_linked_records():
            raise UserError(
                self.env._(
                    "This approval request was raised from a property record. Its approval "
                    "type, its requester and its status are not edited by hand: the status "
                    "follows what its approvers decide."
                )
            )
        return super().write(vals)

    def _c2p_refuse_change_of_approvers(self):
        if self._c2p_linked_records():
            raise UserError(
                self.env._(
                    "The approvers of a request raised from a property record are the people "
                    "named on its approval type when it was raised. They cannot be added, "
                    "removed or replaced on the request."
                )
            )

    def _c2p_follow_on_linked_records(self):
        for records in self._c2p_linked_records():
            records._follow_approval_request()


class ApprovalApprover(models.Model):
    _inherit = "approval.approver"

    @api.model_create_multi
    def create(self, vals_list):
        requests = self.env["approval.request"].browse(
            [vals["request_id"] for vals in vals_list if vals.get("request_id")]
        )
        requests._c2p_refuse_change_of_approvers()
        return super().create(vals_list)

    def write(self, vals):
        """Every decision reaches a request through here, whichever button sent it.

        Approve, Refuse, Withdraw, Cancel and Back to Draft all end in a write
        of `status` on approver lines - and so does a call that names somebody
        else's line, which is why the rule is here and not on those buttons.
        """
        if any(field in vals for field in FROZEN_LINE_FIELDS):
            moved_to = self.env["approval.request"].browse(vals.get("request_id") or [])
            (self.request_id | moved_to)._c2p_refuse_change_of_approvers()
        status = vals.get("status")
        if status in DECIDED_STATUSES:
            self.filtered(lambda line: line.status != status)._c2p_check_decision_is_their_own()
        result = super().write(vals)
        if "status" in vals:
            self.request_id._c2p_follow_on_linked_records()
        return result

    def unlink(self):
        self.request_id._c2p_refuse_change_of_approvers()
        return super().unlink()

    def _c2p_check_decision_is_their_own(self):
        """A decision on a linked request is recorded by the approver themselves.

        `self.env.user` and not `self.env.su`: the superuser is not on the
        line either, and a control that root walks through is the mistake
        `has_group` being a real membership check exists to prevent.
        """
        for line in self:
            for records in line.request_id._c2p_linked_records():
                if line.user_id != self.env.user:
                    raise UserError(
                        self.env._(
                            "Only %(approver)s can record %(approver)s's decision on %(request)s.",
                            approver=line.user_id.display_name,
                            request=line.request_id.name,
                        )
                    )
                for record in records:
                    if record._approval_requester() == self.env.user:
                        raise UserError(
                            self.env._(
                                "%(user)s raised %(record)s and cannot decide it.",
                                user=self.env.user.display_name,
                                record=record.display_name,
                            )
                        )
