"""A record of ours whose decision is taken in Odoo's Approvals app.

NS-025, package 2 of the standard-first review. Three records each carried an
approval step of their own - a cheque exception, a cheque hold and a
third-party undertaking - with an Approve and a Reject button and a security
group deciding who might press them. Who that ought to be is the client's to
say and the BRD does not (OD-11), and Odoo already has the place to say it:
the approvers named on an approval type. So *who approves* and *the decision*
move there. What stays on our record is what Approvals has no notion of: the
evidence a request is judged on, the gates it has to pass, and what approving
it does.

Approvals was written to route requests, not to be a control, and a control
cannot lean on it as it stands. Whoever owns a request can add an approver to
it; a line's status is an ordinary field that the line's owner is not the only
one able to write; and an approval can be taken back after it was given. The
rules that make it one are few and are kept in one place each:

- the approvers of a request raised from one of our records are the people
  named on its approval type when it was raised, the requester left out, and
  cannot be added to or removed afterwards (`approval_request.py`);
- a decision on such a request is recorded by the approver whose line it is,
  and by nobody else, the superuser included (`approval_request.py`);
- the record cannot be decided any other way while a request stands behind
  it, and the link between the two is written by the system only (`write`,
  `_check_approval_allows`, `_link_approval_request` here);
- once the record is decided the request behind it cannot change again
  (`_assert_approval_agrees` here).

The last is the recurring defect of this codebase met head on: two records
that must agree about one decision. `_c2p_approval_statuses` is the single
statement of how they correspond, every rule here reads it, and every path
that changes either record ends by asserting it.
"""

from datetime import date

from markupsafe import Markup

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.tools import format_date

# A request somebody has still to decide. Any other status is an outcome.
OPEN_STATUSES = ("new", "pending")

# What an approver records on their own line.
DECIDED_STATUSES = ("approved", "refused")


class C2pApprovalLinkedMixin(models.AbstractModel):
    _name = "c2p.approval.linked.mixin"
    _description = "Decided through an Approvals request"

    # ------------------------------------------------ what each model declares
    # The approval type its requests are raised on, as an XML id.
    _c2p_approval_category = None
    # The field naming who raised the record. That person is never one of its
    # approvers (BRD §8.4), whatever the approval type says.
    _c2p_approval_requester = None
    # Our state -> the statuses its approval request may hold beside it. A
    # state missing from the map is one no request can stand beside.
    _c2p_approval_statuses = {}
    # Approval status -> the method of ours that brings the record into line
    # with it. A status an open record may meet that is neither beside its
    # state above nor named here is one the request is refused: the record
    # has nowhere to go, so the request does not go there either.
    _c2p_approval_outcomes = {}

    approval_request_id = fields.Many2one(
        "approval.request",
        string="Approval Request",
        readonly=True,
        copy=False,
        index="btree_not_null",
        # Deleting the request would return the record to its own buttons with
        # the trace of who was asked, and what they said, gone.
        ondelete="restrict",
    )
    approval_request_status = fields.Selection(related="approval_request_id.request_status", string="Approval Status")

    # ------------------------------------------------------- create and write
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Forced like the state and the requester on these models: a
            # record is never created already pointing at a request.
            vals.pop("approval_request_id", None)
        return super().create(vals_list)

    def write(self, vals):
        """Keep the record and its approval request telling one story.

        This sits beneath each model's own `write`, so that model's refusals
        have already run; what is added is everything that depends on the
        request. The rule is on the transition because `state` is a writable
        field: a check in an action would be walked round by a write.
        """
        if "approval_request_id" in vals:
            raise UserError(
                self.env._(
                    "The approval request behind a record is set when the request is raised "
                    "and cannot be set, changed or cleared by hand."
                )
            )
        target = vals.get("state")
        moving = self.browse()
        if target:
            moving = self.filtered(lambda rec: rec.state != target and rec.sudo().approval_request_id)
        for rec in moving:
            rec._check_approval_allows(target)
        result = super().write(vals)
        if target:
            moving._settle_approval_request()
            self._raise_approval_request()
            moving._assert_approval_agrees()
        return result

    # ------------------------------------------------------- raising a request
    def _approval_requester(self):
        self.ensure_one()
        return self.sudo()[self._c2p_approval_requester]

    def _approval_is_open(self):
        """Still to be decided: its state is one a pending request stands beside."""
        self.ensure_one()
        return "pending" in self._c2p_approval_statuses.get(self.state, ())

    def _raise_approval_request(self):
        """Ask the people named on the approval type, where any are named.

        Nobody named leaves the record on its own Approve and Reject, decided
        as before by a property manager who did not raise it. So does a type
        whose approvers, the requester apart, are fewer than it asks for - a
        request nobody is able to approve is worse than the rule it replaced -
        and so does a type whose own set-up refuses the request. None of
        these is an error: raising a record is not the privileged act,
        deciding it is, and both routes guard that.
        """
        Request = self.env["approval.request"].sudo()
        for rec in self:
            if rec.sudo().approval_request_id or not rec._approval_is_open():
                continue
            category = self.env.ref(rec._c2p_approval_category, raise_if_not_found=False)
            if not category:
                continue
            category = category.sudo()
            named = category.approver_ids.user_id
            # An approval type belongs to one company. A record of another
            # company is not sent to it: its approvers were named for the
            # first, and nobody has said they speak for the second (BR-004).
            if not named or not category.active or category.company_id != rec.sudo().company_id:
                continue
            requester = rec._approval_requester()
            others = named - requester
            needed = max(category.approval_minimum, 1)
            if len(others) < needed:
                rec._note_left_on_its_own_buttons(
                    self.env._(
                        "%(type)s asks for %(needed)s approver(s) and names %(others)s besides "
                        "%(requester)s, who raised this.",
                        type=category.name,
                        needed=needed,
                        others=len(others),
                        requester=requester.display_name,
                    )
                )
                continue
            try:
                with self.env.cr.savepoint():
                    request = Request.create(rec._approval_request_values(category, requester))
                    # Their own line would wait on the one person who may
                    # never decide it. Removed before the link exists, which
                    # is the last moment an approver can be removed at all.
                    request.approver_ids.filtered_domain([("user_id", "=", requester.id)]).unlink()
                    request.action_confirm()
            except UserError as refusal:
                rec._note_left_on_its_own_buttons(str(refusal))
                continue
            rec._link_approval_request(request)
            rec.sudo().message_post(
                body=self.env._(
                    "Sent for approval in Approvals to %(approvers)s. It is decided there, on the approval request.",
                    approvers=", ".join(request.approver_ids.user_id.mapped("display_name")),
                )
            )

    def _note_left_on_its_own_buttons(self, why):
        self.ensure_one()
        self.sudo().message_post(
            body=self.env._(
                "No approval request was raised in Approvals: %(why)s A property manager who "
                "did not raise this can decide it here.",
                why=why,
            )
        )

    def _approval_request_values(self, category, requester):
        self.ensure_one()
        # `is False`, not `in (False, ...)`: nought is equal to False, and "no
        # cheques received" is the fact an approver most needs to see. Dates are
        # written out, because 01/07 is January to one reader and July to the next.
        facts = [
            (label, format_date(self.env, value, date_format="d MMM yyyy") if isinstance(value, date) else value)
            for label, value in self._approval_facts()
            if value is not False and value is not None and value != ""
        ]
        rows = Markup().join(Markup("<li><strong>%s:</strong> %s</li>") % fact for fact in facts)
        return {
            "name": self._approval_subject(),
            "category_id": category.id,
            "request_owner_id": requester.id,
            "reason": Markup("<ul>%s</ul>") % rows,
            **self._approval_details(),
        }

    def _approval_subject(self):
        """The approval request's title."""
        self.ensure_one()
        return self.display_name

    def _approval_facts(self):
        """(label, value) pairs: what the approver is being asked to judge."""
        return []

    def _approval_details(self):
        """Values for the approval request's own optional fields."""
        return {}

    def _link_approval_request(self, request):
        """The only writer of the link.

        `write` above refuses the field to every caller, the superuser
        included, so this goes underneath it: the ORM's write, reached past
        this model's own. A method whose name begins with an underscore
        cannot be called over RPC, and that is what makes this a boundary
        where a context key would have been a convention anybody could set.
        """
        self.ensure_one()
        super(C2pApprovalLinkedMixin, self.sudo()).write({"approval_request_id": request.id})

    # ----------------------------------------------------------- the decision
    def _check_approval_allows(self, target):
        """Refuse a move the approval request does not stand behind."""
        self.ensure_one()
        request = self.sudo().approval_request_id
        allowed = self._c2p_approval_statuses.get(target, ())
        if request.request_status in allowed:
            return
        # Taking a request back needs nobody's approval; it takes the approval
        # request with it (`_settle_approval_request`).
        if "cancel" in allowed and request.request_status in OPEN_STATUSES:
            return
        raise UserError(
            self.env._(
                "%(record)s is decided in Approvals, by the people named on %(type)s. "
                "Open its approval request, %(request)s, to approve or refuse it.",
                record=self.display_name,
                type=request.category_id.name,
                request=request.name,
            )
        )

    def _check_approval_decider(self):
        """Who is deciding, read from the approval request and nowhere else.

        Replaces the group check for a record with a request behind it:
        whoever the approval type names decides, property manager or not. Two
        things are still asked of the person, because the request's status
        alone is a number somebody else could have arrived at: the decision
        on the request is theirs, and they did not raise the record.
        """
        for rec in self:
            request = rec.sudo().approval_request_id
            if rec._approval_requester() == self.env.user:
                raise UserError(
                    self.env._(
                        "%(user)s raised %(record)s and cannot decide it.",
                        user=self.env.user.display_name,
                        record=rec.display_name,
                    )
                )
            mine = request.approver_ids.filtered(lambda line: line.user_id == self.env.user)
            if not any(line.status in DECIDED_STATUSES for line in mine):
                raise UserError(
                    self.env._(
                        "%(record)s is decided in Approvals, by the people named on %(type)s. "
                        "%(user)s has recorded no decision on %(request)s.",
                        record=rec.display_name,
                        type=request.category_id.name,
                        user=self.env.user.display_name,
                        request=request.name,
                    )
                )

    def _follow_approval_request(self):
        """Bring the record into line with its request, or refuse the change.

        Called when an approver's line has moved. Runs with sudo because the
        approver has been named by the approval type and need hold no rights
        on the property records; the user is unchanged, so the decision is
        still recorded as theirs and still checked against them.
        """
        for rec in self.sudo():
            request = rec.approval_request_id
            status = request.request_status
            if rec._approval_is_open() and status not in rec._c2p_approval_statuses[rec.state]:
                outcome = rec._c2p_approval_outcomes.get(status)
                if not outcome:
                    raise UserError(
                        self.env._(
                            "%(record)s cannot be taken back once it has been raised. It is "
                            "approved or refused by %(approvers)s, on %(request)s.",
                            record=rec.display_name,
                            approvers=", ".join(request.approver_ids.user_id.mapped("display_name")),
                            request=request.name,
                        )
                    )
                getattr(rec, outcome)()
            rec._assert_approval_agrees()

    def _settle_approval_request(self):
        """A record taken back takes its approval request with it."""
        for rec in self.sudo():
            request = rec.approval_request_id
            if request.request_status in OPEN_STATUSES and not rec._approval_is_open():
                request.action_cancel()

    def _assert_approval_agrees(self):
        """The two records say the same thing, or the change is refused."""
        for rec in self.sudo():
            request = rec.approval_request_id
            if not request or request.request_status in rec._c2p_approval_statuses.get(rec.state, ()):
                continue
            state = dict(rec._fields["state"]._description_selection(self.env))[rec.state]
            raise UserError(
                self.env._(
                    "%(record)s is already %(state)s, so the approval request behind it, "
                    "%(request)s, cannot change any more. Raise a new request if the "
                    "decision has to be looked at again.",
                    record=rec.display_name,
                    state=state,
                    request=request.name,
                )
            )
