"""The three records whose decision moves to Approvals.

Each says four things about itself and inherits the rest: which approval type
its requests are raised on, who raised it, how its states correspond to the
statuses of an approval request, and which of its own methods carries an
outcome out. Nothing about *how* each decides has moved: the gates and the
effects are still `action_approve` and `action_reject` in c2p_property_lease,
called here by the approver's decision instead of by a button.

`_check_approver` is the one method replaced rather than extended. With a
request behind the record, who may decide is read from that request; without
one it is the property-manager rule exactly as before.
"""

from odoo import api
from odoo import models


class C2pLeaseChequeException(models.Model):
    _name = "c2p.lease.cheque.exception"
    _inherit = ["c2p.lease.cheque.exception", "c2p.approval.linked.mixin"]

    _c2p_approval_category = "c2p_property_approvals.approval_category_cheque_exception"
    _c2p_approval_requester = "requested_by_id"
    _c2p_approval_statuses = {
        "draft": ("new", "pending"),
        "approved": ("approved",),
        "rejected": ("refused",),
        # The follow-up's two outcomes. Both follow an approval and neither
        # undoes it.
        "fulfilled": ("approved",),
        "breached": ("approved",),
    }
    # No outcome for a cancelled request, on purpose. An exception has no
    # Withdrawn: once asked for it is approved or it is rejected, and the
    # person who asked may do neither. Cancelling its request is therefore
    # refused rather than given a state to land in - the alternative, seen on
    # the Enterprise build, was an exception left Requested behind a request
    # its owner could cancel and then had no right to reopen.
    _c2p_approval_outcomes = {"approved": "action_approve", "refused": "action_reject"}

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._raise_approval_request()
        return records

    def _check_approver(self):
        linked = self.filtered(lambda rec: rec.sudo().approval_request_id)
        linked._check_approval_decider()
        # Not called on an empty set: the group check in it asks about the
        # user before it looks at a single record.
        if self - linked:
            super(C2pLeaseChequeException, self - linked)._check_approver()

    def _approval_subject(self):
        return self.env._("Cheque exception: %s", self.sudo().lease_id.display_name)

    def _approval_facts(self):
        rec = self.sudo()
        return [
            (self.env._("Tenancy"), rec.lease_id.display_name),
            (self.env._("Tenant"), rec.tenant_id.display_name),
            (self.env._("Unit"), rec.unit_id.display_name),
            (self.env._("Cheques expected"), rec.expected_cheque_count),
            (self.env._("Cheques received"), rec.received_cheque_count),
            (self.env._("Cheques missing"), rec.missing_cheque_count),
            (self.env._("Reason"), rec.reason),
            (self.env._("Conditions"), rec.conditions),
            (self.env._("Deadline for the missing cheques"), rec.deadline),
            (self.env._("Responsible for collecting them"), rec.responsible_user_id.display_name),
        ]

    def _approval_details(self):
        rec = self.sudo()
        return {
            "partner_id": rec.tenant_id.id,
            "reference": rec.lease_id.display_name,
            "amount": rec.missing_amount,
        }


class C2pChequeHoldRequest(models.Model):
    _name = "c2p.cheque.hold.request"
    _inherit = ["c2p.cheque.hold.request", "c2p.approval.linked.mixin"]

    _c2p_approval_category = "c2p_property_approvals.approval_category_cheque_hold"
    _c2p_approval_requester = "requested_by_id"
    _c2p_approval_statuses = {
        "requested": ("new", "pending"),
        "approved": ("approved",),
        "rejected": ("refused",),
        "withdrawn": ("cancel",),
    }
    _c2p_approval_outcomes = {
        "approved": "action_approve",
        "refused": "action_reject",
        # Cancelling the request in Approvals is the requester taking it back.
        "cancel": "action_withdraw",
    }

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._raise_approval_request()
        return records

    def _check_approver(self):
        linked = self.filtered(lambda rec: rec.sudo().approval_request_id)
        linked._check_approval_decider()
        if self - linked:
            super(C2pChequeHoldRequest, self - linked)._check_approver()

    def _approval_subject(self):
        return self.env._("Cheque hold: %s", self.sudo().payment_id.cheque_no or self.sudo().payment_id.display_name)

    def _approval_facts(self):
        rec = self.sudo()
        return [
            (self.env._("Cheque"), rec.payment_id.cheque_no or rec.payment_id.display_name),
            (self.env._("Tenancy"), rec.lease_id.display_name),
            (self.env._("Tenant"), rec.payment_id.partner_id.display_name),
            (self.env._("Due on"), rec.original_date),
            (self.env._("Asked to be presented on"), rec.new_date),
            (self.env._("Days postponed"), rec.days_postponed),
            (self.env._("Reason"), rec.reason),
        ]

    def _approval_details(self):
        rec = self.sudo()
        return {
            "partner_id": rec.payment_id.partner_id.id,
            "reference": rec.payment_id.cheque_no or rec.payment_id.display_name,
            "amount": rec.payment_id.amount,
        }


class C2pChequeUndertaking(models.Model):
    _name = "c2p.cheque.undertaking"
    _inherit = ["c2p.cheque.undertaking", "c2p.approval.linked.mixin"]

    _c2p_approval_category = "c2p_property_approvals.approval_category_cheque_undertaking"
    _c2p_approval_requester = "submitted_by_id"
    # Draft is absent: nothing is asked of anybody until Submit, which is the
    # write that raises the request.
    _c2p_approval_statuses = {
        "submitted": ("new", "pending"),
        "approved": ("approved",),
        "rejected": ("refused",),
        # An undertaking can be withdrawn after it was approved as well as
        # before, and the approval that was given then stays on the record.
        "withdrawn": ("cancel", "approved"),
    }
    _c2p_approval_outcomes = {
        "approved": "action_approve",
        "refused": "action_reject",
        "cancel": "action_withdraw",
    }

    def _check_approver(self):
        linked = self.filtered(lambda rec: rec.sudo().approval_request_id)
        linked._check_approval_decider()
        if self - linked:
            super(C2pChequeUndertaking, self - linked)._check_approver()

    def _approval_subject(self):
        rec = self.sudo()
        return self.env._(
            "Third-party cheques: %(payer)s for %(tenancy)s",
            payer=rec.drawer_partner_id.display_name,
            tenancy=rec.lease_id.display_name,
        )

    def _approval_facts(self):
        rec = self.sudo()
        relationship = dict(rec._fields["relationship"]._description_selection(self.env)).get(rec.relationship)
        return [
            (self.env._("Tenancy"), rec.lease_id.display_name),
            (self.env._("Tenant"), rec.tenant_id.display_name),
            (self.env._("Payer"), rec.drawer_partner_id.display_name),
            (self.env._("Relationship to the tenant"), rec.relationship_note or relationship),
            (self.env._("Payer's bank"), rec.drawer_bank),
            (self.env._("Undertaking signed"), self._yes_or_no(rec.undertaking_signed)),
            (self.env._("Responsibility accepted"), self._yes_or_no(rec.responsibility_accepted)),
        ]

    def _yes_or_no(self, value):
        return self.env._("Yes") if value else self.env._("No")

    def _approval_details(self):
        rec = self.sudo()
        return {
            "partner_id": rec.drawer_partner_id.id,
            "reference": rec.lease_id.display_name,
        }
