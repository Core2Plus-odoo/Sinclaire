from dateutil.relativedelta import relativedelta

from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError
from odoo.tools.misc import format_date
from odoo.tools.misc import formatLang

from .cheque_undertaking import COVERING_STATES as COVERING_UNDERTAKING_STATES
from .document_requirement import SATISFIED
from .document_requirement import TENANT
from .unit import COMMERCIAL_UNIT_TYPES
from .unit import EARNING_STATES

CHEQUE_PLAN = {1: 12, 2: 6, 3: 4, 4: 3, 6: 2, 12: 1}  # cheques -> months per instalment

# How far ahead a renewal is chased, outermost band first. The expiry cron
# raises an activity on each of these days, and the tenant dossier calls a
# tenancy "expiring soon" inside the outermost one - so the two agree about
# what expiring means by reading the same tuple rather than both having 90
# typed into them.
RENEWAL_ALERT_DAYS = (100, 90, 60, 30)

# BR-072 names the two roles that approve a tenancy. One tuple: action_approve
# refuses by it and the to-do that tells them a tenancy is waiting is addressed
# by it. Two lists would be somebody allowed to approve what they are never
# shown, or shown what they are then refused.
APPROVER_GROUPS = (
    "c2p_property_lease.group_leasing_director",
    "c2p_property_lease.group_property_manager",
)
# Odoo's own activity, of a type of its own so that closing it can never take
# a to-do somebody else left on the tenancy.
APPROVAL_ACTIVITY = "c2p_property_lease.mail_activity_tenancy_approval"
# NS-037. The to-do the Ejari officer is given when a tenancy activates without
# an Ejari number; closed when the number is entered.
EJARI_ACTIVITY = "c2p_property_lease.mail_activity_ejari_registration"
# NS-047. The to-do the utilities officer is given once the Ejari number is in:
# see the tenant through DEWA and Zeenar. Closed when the keys are handed over,
# which the move-in documents already hold until both accounts are confirmed.
UTILITIES_ACTIVITY = "c2p_property_lease.mail_activity_utilities_registration"

# BRD §3.2: Draft → Pending Approval → Offered → Awaiting Signature → Signed →
# Registration Pending → Active → Under Notice → Renewed/Expired/Terminated/
# Cancelled. Allowed transitions and roles are in docs/status_matrix.md.
LEASE_STATES = [
    ("draft", "Draft"),
    ("pending_approval", "Pending Approval"),
    ("offered", "Offered"),
    ("awaiting_signature", "Awaiting Signature"),
    ("signed", "Signed"),
    ("registration_pending", "Registration Pending"),
    ("active", "Active"),
    ("notice", "Under Notice"),
    ("renewed", "Renewed"),
    ("expired", "Expired"),
    ("terminated", "Terminated"),
    ("cancelled", "Cancelled"),
]

# Shared groups, for the same reason the unit has them: every report and cron
# needs one answer to "is this tenancy running?", and two places disagreeing is
# invisible until two screens differ.
#
# LIVE: the tenancy is running and charging rent. Exactly the ("active",
#   "notice") pair that was written out by hand in five places before.
# PRE_ACTIVE: agreed or being agreed, not yet running.
# CLOSED: finished, by any route.
# A cheque counts as received once it is physically in hand, and still counts
# once banked or cleared. A bounced cheque does not: the instrument exists but
# the money never arrived, which is precisely the situation BR-075 is about.
#
# The three states added for BR-114 are all deliberately absent. "expected" is a
# cheque the schedule says is due and nobody has handed over, so counting it as
# received would turn the missing-cheque flag into a tick. "replaced" is a
# bounced instrument that has been made good by another one - the replacement is
# a payment record of its own and is counted there, so counting the original too
# would report the cover twice. "cancelled" was withdrawn before it was ever
# banked, so it is a custody record, not cover.
RECEIVED_CHEQUE_STATES = ("held", "deposited", "cleared")
# Nothing more is coming on these. A bounced cheque is not here: until it is
# replaced, that money is still outstanding.
SETTLED_CHEQUE_STATES = ("cleared", "replaced", "cancelled")

LIVE_STATES = ("active", "notice")
PRE_ACTIVE_STATES = (
    "draft",
    "pending_approval",
    "offered",
    "awaiting_signature",
    "signed",
    "registration_pending",
)
CLOSED_STATES = ("renewed", "expired", "terminated", "cancelled")

# BR-001 / BRD §1.1: "a unit must never have overlapping active reservations or
# leases". A tenancy holds its unit from signature, not from activation: Signed
# has no way back (§5.1.2), so two signed tenancies for the same dates are a
# double let even before either starts. Built from the groups above rather than
# typed out, and a test asserts it is everything after signature that is not
# closed - so a state added later cannot fall out of the overlap check unseen.
SIGNED_STATES = ("signed", "registration_pending")
COMMITTED_STATES = SIGNED_STATES + LIVE_STATES


class C2pLease(models.Model):
    _name = "c2p.lease"
    _description = "Tenancy Lease"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_end desc, id desc"
    _check_company_auto = True

    name = fields.Char(default="New", copy=False, readonly=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    tenant_id = fields.Many2one("res.partner", string="Tenant", required=True, tracking=True)
    # BR-077 asks a company for its trade licence and an individual for a
    # passport, and until Odoo 20 the contact said which it was: `is_company`
    # was a box somebody ticked. In 20 it is computed - a contact is a company
    # only when it carries a Tax ID - and a Dubai company below the VAT
    # threshold has none, so it would be asked for a passport. The tenancy
    # therefore holds the answer itself: proposed from the contact, corrected
    # here by whoever is looking at the trade licence.
    #
    # Depends on `tenant_id` alone, on purpose. This is a default, not a
    # derivation: following `tenant_id.is_company` would overwrite a
    # correction the day somebody adds a TRN to the contact.
    tenant_kind = fields.Selection(
        [("individual", "Individual"), ("company", "Company")],
        string="Tenant Is",
        compute="_compute_tenant_kind",
        store=True,
        readonly=False,
        precompute=True,
        required=True,
        tracking=True,
        help="Decides which documents the tenant file asks for. Proposed from "
        "the contact; change it here when the contact has no Tax ID but the "
        "tenant is a company.",
    )
    unit_id = fields.Many2one("c2p.unit", required=True, tracking=True)
    building_id = fields.Many2one(related="unit_id.building_id", store=True)
    owner_id = fields.Many2one(related="building_id.owner_id", string="Landlord", store=True)
    # The report catalogue's first non-negotiable rule: never aggregate across
    # operating models. Head-lease rental revenue, owner-management gross rent
    # administered and brokerage transaction value are not the same kind of
    # number and must never sum into one "revenue" figure (BRD §8.1).
    #
    # The lease carried no operating model at all, so no lease report could
    # split by one and the pivot summed all three together. Stored, because a
    # non-stored related field cannot be grouped or filtered - and the
    # catalogue makes operating model a mandatory filter on every report.
    # Same declaration as account.payment, which already had it.
    operating_model = fields.Selection(
        related="building_id.operating_model",
        store=True,
        string="Operating Model",
    )

    date_start = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    date_end = fields.Date(required=True, tracking=True)
    annual_rent = fields.Monetary(required=True, tracking=True)
    cheque_count = fields.Selection(
        [
            ("1", "1 Cheque (Annual)"),
            ("2", "2 Cheques"),
            ("3", "3 Cheques"),
            ("4", "4 Cheques (Quarterly)"),
            ("6", "6 Cheques"),
            ("12", "12 Cheques (Monthly)"),
        ],
        default="4",
        required=True,
        string="Payment Cheques",
    )
    instalment_amount = fields.Monetary(compute="_compute_instalment", store=True)
    # BR-017: the override behind a below-floor let. Writable only by a Leasing
    # Manager, so the control cannot be lifted by the person it constrains.
    below_floor_approved = fields.Boolean(
        string="Below-Floor Rent Approved",
        copy=False,
        tracking=True,
        help="A Leasing Manager has approved letting this unit below its approved floor rent.",
    )
    floor_rent = fields.Monetary(related="unit_id.floor_rent", string="Unit Floor Rent")
    security_deposit = fields.Monetary(help="Typically 5% of annual rent for unfurnished residential.")
    commission = fields.Monetary(help="Leasing commission charged to the tenant, usually 5% of annual rent.")

    is_commercial = fields.Boolean(
        compute="_compute_is_commercial",
        store=True,
        readonly=False,
        help="Commercial leases are standard-rated at 5% VAT. Residential rent is exempt.",
    )

    ejari_no = fields.Char(string="Ejari No.", tracking=True)
    ejari_date = fields.Date(string="Ejari Registered On")
    dewa_no = fields.Char(string="DEWA Premise No.")

    subscription_id = fields.Many2one("sale.order", string="Rent Subscription", copy=False, readonly=True)
    # copy=False, which is NOT the One2many default. Without it `copy()` - which
    # is how a renewal is created - duplicates the tenant's cheque register onto
    # the successor lease: fabricated payment records against cheques that were
    # never written, and, since BR-075 reads this register, a renewal that walks
    # through the cheque gate on phantom cover.
    payment_ids = fields.One2many("account.payment", "lease_id", string="Cheques", copy=False)
    # BR-045. copy=False for the same reason as payment_ids: an undertaking is
    # evidence about one tenancy's payer, and carrying it onto a duplicate
    # would hand the copy an entitlement nobody granted.
    undertaking_ids = fields.One2many(
        "c2p.cheque.undertaking", "lease_id", string="Third-Party Undertakings", copy=False
    )
    # BR-108. copy=False: a renewal is a new tenancy and has not been moved out of.
    moveout_ids = fields.One2many("c2p.lease.moveout", "lease_id", string="Move-Outs", copy=False)
    # BR-077. copy=False: a renewal is a new tenancy and collects its own file,
    # since IDs and visas expire between terms.
    document_check_ids = fields.One2many("c2p.document.check", "lease_id", string="Tenant File", copy=False)
    keys_handed_over_on = fields.Date(string="Keys Handed Over", readonly=True, copy=False, tracking=True)
    keys_handed_over_by_id = fields.Many2one("res.users", string="Keys Handed Over By", readonly=True, copy=False)
    documents_outstanding = fields.Char(compute="_compute_documents_outstanding")
    moveout_count = fields.Integer(compute="_compute_moveout_count")
    subscriptions_available = fields.Boolean(compute="_compute_subscriptions_available")
    # Counted as the system, not as the reader. From Odoo 20 a relation into a
    # model the user holds no permission on reads as empty rather than as
    # records they cannot open, so a leasing agent - who has no accounting
    # group, deliberately - saw a tenancy with four cheques as a tenancy with
    # none. A count that depends on who is asking is not a count.
    pdc_count = fields.Integer(compute="_compute_pdc", compute_sudo=True)
    pdc_pending = fields.Monetary(compute="_compute_pdc", compute_sudo=True, string="Cheques Outstanding")

    # --- BR-075: is the cheque set complete? Stored so it can be searched and
    # reported on; a non-stored compute cannot appear in a domain at all.
    cheques_expected = fields.Integer(compute="_compute_cheque_cover", store=True)
    cheques_received = fields.Integer(compute="_compute_cheque_cover", store=True)
    cheque_cover = fields.Monetary(
        compute="_compute_cheque_cover",
        store=True,
        string="Rent Covered by Cheques",
    )
    cheque_shortfall = fields.Monetary(compute="_compute_cheque_cover", store=True)
    cheques_complete = fields.Boolean(compute="_compute_cheque_cover", store=True)
    # copy=False for the same reason as payment_ids, and with sharper teeth: a
    # renewal is made with copy(), and an *approved* exception copied onto the
    # successor would carry the approval for one tenancy over to another.
    cheque_exception_ids = fields.One2many(
        "c2p.lease.cheque.exception",
        "lease_id",
        string="Cheque Exceptions",
        copy=False,
    )
    cheque_exception_count = fields.Integer(compute="_compute_cheque_exceptions")
    has_open_cheque_exception = fields.Boolean(compute="_compute_cheque_exceptions")

    # BR-098. copy=False for the same reason the cheque exceptions are: a
    # renewal is made with copy(), and an incident belongs to the tenancy it
    # happened under. Copied forward, last year's noise complaints would arrive
    # on the new tenancy dated before it began - which the event's own
    # constraint would then refuse, so the renewal would simply fail.
    event_ids = fields.One2many(
        "c2p.tenancy.event",
        "lease_id",
        string="Events",
        copy=False,
    )
    event_count = fields.Integer(compute="_compute_events")
    open_adverse_event_count = fields.Integer(
        compute="_compute_events",
        help="Serious events still open on this tenancy. Advisory: nothing is blocked by it.",
    )

    state = fields.Selection(
        LEASE_STATES,
        default="draft",
        required=True,
        tracking=True,
    )
    days_to_expiry = fields.Integer(compute="_compute_days_to_expiry", search="_search_days_to_expiry")
    renewed_from_id = fields.Many2one("c2p.lease", copy=False, readonly=True)

    @api.constrains("date_start", "date_end")
    def _check_dates(self):
        for rec in self:
            if rec.date_start and rec.date_end and rec.date_end <= rec.date_start:
                raise ValidationError(self.env._("A lease must end after it starts."))

    @api.constrains("date_end", "unit_id", "state")
    def _check_ends_within_the_management_contract(self):
        """NS-047. Client point, Leasing 6 (2 Jan 2027): a tenancy must not end
        after the building's management contract does. A building with no end
        date recorded is not checked; a finished tenancy is history and is left
        alone."""
        for rec in self.filtered(lambda r: r.state not in CLOSED_STATES and r.date_end):
            limit = rec.sudo().unit_id.building_id.management_end_date
            if limit and rec.date_end > limit:
                raise ValidationError(
                    self.env._(
                        "%(lease)s ends on %(end)s, after the management contract for %(building)s ends on "
                        "%(limit)s. Shorten the tenancy, or extend the management contract on the building first.",
                        lease=rec.display_name,
                        end=format_date(self.env, rec.date_end),
                        building=rec.sudo().unit_id.building_id.display_name,
                        limit=format_date(self.env, limit),
                    )
                )

    @api.constrains("state", "unit_id", "date_start", "date_end", "renewed_from_id")
    def _check_no_overlapping_tenancy(self):
        """BR-001: one unit, one committed tenancy for any given day.

        The activation guard reads the unit's state, which answers "is someone
        in it now?" and nothing about dates. So two tenancies could both be
        signed for the same year, and the opening load - which activates
        without that guard - could put two running tenancies on one unit.
        This compares the dates themselves, on every path into a committed
        state.

        A renewal is excepted against the tenancy it renews, as BR-014 does
        for head leases: the successor may be agreed before the outgoing term
        ends, and takes over from it on activation rather than doubling it.
        """
        for rec in self.filtered(lambda r: r.state in COMMITTED_STATES and r.date_start and r.date_end):
            # sudo: a tenancy the user cannot see is still a double let.
            clash = self.sudo().search(
                [
                    ("id", "!=", rec.id),
                    ("unit_id", "=", rec.unit_id.id),
                    ("state", "in", COMMITTED_STATES),
                    ("date_start", "<=", rec.date_end),
                    ("date_end", ">=", rec.date_start),
                    ("id", "not in", rec.renewed_from_id.ids),
                    ("renewed_from_id", "!=", rec.id),
                ],
                limit=1,
            )
            if clash:
                raise ValidationError(
                    self.env._(
                        "Unit %(unit)s is already let from %(start)s to %(end)s under %(other)s "
                        "(%(state)s). A unit cannot hold two signed or running tenancies for the "
                        "same dates.",
                        unit=rec.unit_id.display_name,
                        start=clash.date_start,
                        end=clash.date_end,
                        other=clash.display_name,
                        state=dict(self._fields["state"].selection)[clash.state],
                    )
                )

    @api.constrains("annual_rent", "unit_id", "below_floor_approved")
    def _check_floor_rent(self):
        """BR-017: the approved minimum is a control, not a suggestion.

        A lease under the unit's floor rent is refused unless a Leasing
        Manager has marked it approved. The flag is the override, and it is
        writable only by that group - see `write`. A unit with no floor rent
        set is unconstrained, which is how units behaved before BR-017.
        """
        for rec in self:
            floor = rec.unit_id.floor_rent
            if floor and rec.annual_rent < floor and not rec.below_floor_approved:
                raise ValidationError(
                    self.env._(
                        "%(rent)s is below the approved floor rent of %(floor)s for %(unit)s. "
                        "A Leasing Manager must approve the discount before this lease can "
                        "be saved.",
                        rent=f"{rec.annual_rent:,.2f}",
                        floor=f"{floor:,.2f}",
                        unit=rec.unit_id.display_name,
                    )
                )

    @api.depends("annual_rent", "cheque_count")
    def _compute_instalment(self):
        for rec in self:
            n = int(rec.cheque_count or 1)
            amount = rec.annual_rent / n if n else 0.0
            rec.instalment_amount = rec.currency_id.round(amount) if rec.currency_id else amount

    @api.depends("unit_id.unit_type")
    def _compute_is_commercial(self):
        for rec in self:
            rec.is_commercial = rec.unit_id.unit_type in COMMERCIAL_UNIT_TYPES

    @api.depends("payment_ids.pdc_state", "payment_ids.amount")
    def _compute_pdc(self):
        for rec in self:
            rec.pdc_count = len(rec.payment_ids)
            rec.pdc_pending = sum(
                rec.payment_ids.filtered(lambda p: p.pdc_state not in SETTLED_CHEQUE_STATES).mapped("amount")
            )

    @api.depends(
        "cheque_count",
        "annual_rent",
        "currency_id",
        "payment_ids.pdc_state",
        "payment_ids.amount",
    )
    def _compute_cheque_cover(self):
        """Both halves of "all cheques received" (BR-075).

        The count alone is not enough: four cheques covering half the rent is a
        complete-looking set and an incomplete one. The count alone is not
        redundant either - twelve cheques' worth of value in one instrument is
        not the agreed schedule. So completeness needs both, and the shortfall
        reported to the approver is the money, because that is the exposure.
        """
        for rec in self:
            received = rec.payment_ids.filtered(lambda p: p.pdc_state in RECEIVED_CHEQUE_STATES)
            cover = sum(received.mapped("amount"))
            rec.cheques_expected = int(rec.cheque_count or 0)
            rec.cheques_received = len(received)
            rec.cheque_cover = cover
            shortfall = (rec.annual_rent or 0.0) - cover
            currency = rec.currency_id
            rec.cheque_shortfall = max(currency.round(shortfall) if currency else shortfall, 0.0)
            covered = currency.compare_amounts(cover, rec.annual_rent) >= 0 if currency else cover >= rec.annual_rent
            rec.cheques_complete = bool(rec.cheques_received >= rec.cheques_expected and covered)

    @api.depends("event_ids.is_open", "event_ids.is_adverse")
    def _compute_events(self):
        """Counts only. BR-099 keeps the system out of the decision.

        Deliberately no `has_blocking_event` and no gate anywhere that reads
        these: an adverse event does not stop an activation, a renewal or a
        termination. `tests/test_tenancy_event.py` asserts that, because a
        helpful-looking gate is exactly what gets added here later by somebody
        who has not read BR-099.
        """
        for rec in self:
            rec.event_count = len(rec.event_ids)
            rec.open_adverse_event_count = len(rec.event_ids.filtered(lambda e: e.is_open and e.is_adverse))

    @api.depends("cheque_exception_ids.state")
    def _compute_cheque_exceptions(self):
        for rec in self:
            rec.cheque_exception_count = len(rec.cheque_exception_ids)
            rec.has_open_cheque_exception = any(e.state in ("draft", "approved") for e in rec.cheque_exception_ids)

    def _compute_days_to_expiry(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.days_to_expiry = (rec.date_end - today).days if rec.date_end else 0

    def _search_days_to_expiry(self, operator, value):
        today = fields.Date.context_today(self)
        return [("date_end", operator, today + relativedelta(days=value))]

    @api.onchange("date_start")
    def _onchange_date_start(self):
        if self.date_start and not self.date_end:
            self.date_end = self.date_start + relativedelta(years=1, days=-1)

    @api.onchange("unit_id")
    def _onchange_unit(self):
        if self.unit_id:
            self.annual_rent = self.annual_rent or self.unit_id.market_rent
            self.dewa_no = self.unit_id.dewa_no

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # A tenancy is never born with its keys out: that is action_hand_over_keys.
            vals.pop("keys_handed_over_on", None)
            vals.pop("keys_handed_over_by_id", None)
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("c2p.lease") or "New"
        records = super().create(vals_list)
        # BR-077. Built with the record, as the owner's checklist is, so the
        # signing gate never meets a tenancy nobody asked the documents for.
        records.action_build_tenant_file()
        return records

    TENANT_KINDS = {True: "company", False: "individual"}

    @api.depends("tenant_id")
    def _compute_tenant_kind(self):
        for rec in self:
            rec.tenant_kind = self.TENANT_KINDS[bool(rec.tenant_id.is_company)]

    def action_build_tenant_file(self):
        """Add a line for each active tenant requirement that applies to this
        tenant and that the file lacks, and drop lines that no longer apply
        and were never acted on.

        Additive in the same way as the owner's checklist, so a requirement
        the client adds reaches tenancies in flight. The drop covers a tenant
        corrected from an individual to a company: the passport lines go, the
        trade licence arrives, and anything already received stays put.
        """
        Requirement = self.env["c2p.document.requirement"].sudo()
        Check = self.env["c2p.document.check"].sudo()
        for rec in self:
            kind = rec.tenant_kind
            wanted = Requirement.search(
                [
                    ("company_id", "in", [False, rec.company_id.id]),
                    ("subject", "=", TENANT),
                    ("applies_to", "in", ["all", kind]),
                ]
            )
            lines = rec.document_check_ids.sudo()
            lines.filtered(lambda c, w=wanted: c.requirement_id not in w and c.state == "required").unlink()
            missing = wanted - lines.exists().requirement_id
            Check.create([{"requirement_id": req.id, "lease_id": rec.id} for req in missing])
        return True

    @api.depends("document_check_ids.level", "document_check_ids.mandatory", "document_check_ids.stage")
    def _compute_documents_outstanding(self):
        for rec in self:
            short = rec._tenant_documents_short_of("tenant_application")
            rec.documents_outstanding = ", ".join(short.mapped("requirement_id.name"))

    def _tenant_documents_short_of(self, *stages):
        self.ensure_one()
        return self.document_check_ids.filtered(lambda c: c.mandatory and c.stage in stages and c.level < SATISFIED)

    def _refuse_unless_tenant_documents(self, what, *stages):
        """BR-077's gate, for every step that has documents. Lines are brought
        up to date first, so a requirement added after the tenancy was created
        is asked for rather than silently absent.

        Where the company has switched the hold off (NS-021) the step goes
        through and the tenancy's history says what was outstanding when it
        did - the same rule, and the same reason, as the owner's checklist."""
        for rec in self:
            rec.action_build_tenant_file()
            short = rec._tenant_documents_short_of(*stages)
            if not short:
                continue
            missing = ", ".join(short.mapped("requirement_id.name"))
            if rec.company_id.c2p_documents_hold_steps:
                raise UserError(
                    self.env._(
                        "%(lease)s cannot %(what)s until these documents are verified, waived "
                        "or set aside: %(missing)s.",
                        lease=rec.display_name,
                        what=what,
                        missing=missing,
                    )
                )
            rec.message_post(
                body=self.env._(
                    "Allowed to %(what)s with documents outstanding: %(missing)s. Holding a step "
                    "for its documents is switched off in Settings.",
                    what=what,
                    missing=missing,
                )
            )

    def action_hand_over_keys(self):
        """The swimlane's stage 4: keys go out once the move-in file is complete."""
        for rec in self:
            if rec.state != "active":
                raise UserError(self.env._("Keys are handed over on an active tenancy."))
            if rec.keys_handed_over_on:
                raise UserError(self.env._("The keys for %s have already been handed over.", rec.display_name))
        self.with_context(**{self.KEYS_CONTEXT_KEY: True}).write(
            {"keys_handed_over_on": fields.Date.context_today(self), "keys_handed_over_by_id": self.env.uid}
        )

    # The context key `_activate_as_loaded` sets. Writing it by hand is
    # possible, which is the point of naming it after what it means: a caller
    # that sets this is asserting the tenancy is being loaded, not transacted.
    LOADED_CONTEXT_KEY = "c2p_lease_loaded"

    # Set by _set_state, which every transition method goes through. Like the
    # loaded key it is a convention rather than a boundary: what it protects is
    # the transition table and the unit's consistency with its lease, for users
    # who already hold write access - not a privilege. BR-075 is still checked
    # below on a move into Active whoever sets it.
    STATE_CONTEXT_KEY = "c2p_lease_state_recorded"
    KEYS_CONTEXT_KEY = "c2p_lease_keys_handed_over"

    def write(self, vals):
        """Refuse a state change that does not come through a transition.

        The guard used to cover only a move *into Active*. Every other state
        was an ordinary write, so a script, an import or an RPC call could put
        a Signed lease back to Draft (§5.1.2 says Signed has no way back), or
        mark a running lease Terminated and leave its unit Occupied with a
        `current_lease_id` pointing at a tenancy that had ended. The transition
        methods move the unit with the lease; a bare write moved only the
        lease.

        Then BR-075, which still applies to the key path: `action_activate` is
        where the gate belongs, but it is not the only way to reach Active.

        Deliberately *not* extended to `create`. The migration plan loads
        running tenancies as records (object 14) before their cheques (object
        16), so creating an already-active lease is the import path and has to
        stay open; this is the boundary between loading a tenancy and starting
        one. Which means the gate is a workflow control, not a permission
        boundary - anyone who may create a lease may create an active one.
        """
        # BR-017: the below-floor override is the control, so it cannot be set
        # by the person it constrains. env.su covers the loader and migration.
        if (
            "below_floor_approved" in vals
            and not self.env.su
            and not self.env.user.has_group("c2p_property_lease.group_property_manager")
        ):
            raise UserError(self.env._("Approving a below-floor rent is a Leasing Manager action."))
        if "state" in vals and not (
            self.env.context.get(self.STATE_CONTEXT_KEY) or self.env.context.get(self.LOADED_CONTEXT_KEY)
        ):
            for rec in self:
                if rec.state != vals["state"]:
                    raise UserError(
                        self.env._(
                            "The status of %(lease)s cannot be set directly. Use the lease's "
                            "buttons - each one checks the move is allowed and keeps the unit "
                            "in step with it.",
                            lease=rec.display_name,
                        )
                    )
        if vals.get("state") == "signed" and not self.env.context.get(self.LOADED_CONTEXT_KEY):
            # BR-038 / BR-077: "contracting blocked where mandatory items
            # incomplete". Here, on the transition, not in the Mark Signed
            # button, because `state` is writable.
            self.filtered(lambda r: r.state != "signed")._refuse_unless_tenant_documents(
                self.env._("be signed"), "tenant_application"
            )
        if {"keys_handed_over_on", "keys_handed_over_by_id"} & set(vals):
            if not self.env.context.get(self.KEYS_CONTEXT_KEY):
                raise UserError(self.env._("Use Hand Over Keys, which checks the move-in documents."))
            self._refuse_unless_tenant_documents(self.env._("have its keys handed over"), "tenant_move_in")
        if vals.get("state") == "active":
            for rec in self:
                # Under Notice -> Active is a withdrawn notice: the tenancy
                # never stopped running, so it is not starting and BR-075's
                # activation gate does not apply. Without this, a tenant who
                # changed their mind could not be put back if their cheques
                # had since fallen short.
                if rec.state in ("active", "notice") or self.env.context.get(self.LOADED_CONTEXT_KEY):
                    continue
                if not (rec.cheques_complete or rec._approved_cheque_exception()):
                    raise UserError(
                        self.env._(
                            "%(lease)s cannot be made Active with %(count)s cheque(s) "
                            "outstanding. BRD §5.1 requires an exception approved by the "
                            "Leasing Manager or CEO.",
                            lease=rec.display_name,
                            count=max(rec.cheques_expected - rec.cheques_received, 0),
                        )
                    )
                # BR-046. Here and not only in the button, for the same reason
                # BR-075's check is here: `state` is writable and a status-bar
                # widget writes it directly.
                uncovered = rec._uncovered_third_party_cheques()
                if uncovered:
                    raise UserError(
                        self.env._(
                            "%(lease)s has %(count)s third-party cheque(s) with no approved "
                            "undertaking. §4.2.3 requires one before the cheque is accepted.",
                            lease=rec.display_name,
                            count=len(uncovered),
                        )
                    )
                # A tenancy activated straight from draft never passes the
                # signing gate, so the application documents are asked again.
                rec._refuse_unless_tenant_documents(
                    self.env._("be made Active"), "tenant_application", "tenant_contract"
                )
        # BR-076: billing hangs on the transition, like the gates above. A
        # tenancy loaded from another system is already billed there, and a
        # withdrawn notice is not a new start.
        starting = self.browse()
        if vals.get("state") == "active" and not self.env.context.get(self.LOADED_CONTEXT_KEY):
            starting = self.filtered(lambda r: r.state in PRE_ACTIVE_STATES)
        # BR-072's hand-off, on the write for the reason the gates are: every
        # route into and out of Pending Approval passes through here.
        decided = self.browse()
        if "state" in vals and vals["state"] != "pending_approval":
            decided = self.filtered(lambda r: r.state == "pending_approval")
        result = super().write(vals)
        starting._raise_invoices()
        if vals.get("state") == "pending_approval":
            self._tell_the_approvers()
        decided._close_the_approval_todos()
        if vals.get("state") in CLOSED_STATES:
            self._withdraw_unposted_invoices()
        if "tenant_id" in vals or "tenant_kind" in vals:
            # An individual corrected to a company asks for a different file.
            self.action_build_tenant_file()
        # NS-037. A tenancy that has just become active and has no Ejari number
        # leaves the Ejari officer a to-do; entering the number closes it. On
        # the write, like the gates and hand-offs above, so every route into
        # Active and every way the number is filled passes through here.
        if vals.get("state") == "active":
            self._schedule_ejari_registration()
        if vals.get("ejari_no"):
            self._close_ejari_registration()
            self._schedule_utilities_registration()
        if vals.get("keys_handed_over_on"):
            self._close_utilities_registration()
        return result

    def _c2p_addendum(self):
        """NS-048. The building's addendum wording for this kind of unit."""
        self.ensure_one()
        building = self.sudo().unit_id.building_id
        if self.is_commercial and building.addendum_commercial:
            return building.addendum_commercial
        return building.addendum_residential

    def _schedule_utilities_registration(self):
        """NS-047. Client point, Leasing 8: once Ejari is issued, the person who
        sees tenants through DEWA and Zeenar is told. The company names that
        person. Once per tenancy, and not after the keys have gone out."""
        for rec in self:
            officer = rec.company_id.c2p_utilities_officer_id
            if not officer or rec.keys_handed_over_on or rec.state not in LIVE_STATES:
                continue
            if rec.sudo().activity_search([UTILITIES_ACTIVITY]):
                continue
            rec.activity_schedule(
                UTILITIES_ACTIVITY,
                user_id=officer.id,
                note=self.env._(
                    "%(unit)s, %(tenant)s. Ejari %(ejari)s is issued. Help the tenant open the DEWA and Zeenar "
                    "accounts and record the confirmation in the move-in documents.",
                    unit=rec.unit_id.display_name,
                    tenant=rec.tenant_id.display_name,
                    ejari=rec.ejari_no,
                ),
            )

    def _close_utilities_registration(self):
        self.activity_feedback([UTILITIES_ACTIVITY], user_id=self.env.uid)
        self.sudo().activity_unlink([UTILITIES_ACTIVITY])

    def _schedule_ejari_registration(self):
        """NS-037. The client asked that activating a tenancy notify the person
        who registers it on Ejari. The company names that person; the to-do goes
        to them, once (a re-activation does not stack a second), and only while
        there is no Ejari number yet - a tenancy loaded with its number already
        registered needs none."""
        for rec in self:
            if rec.ejari_no:
                continue
            officer = rec.company_id.c2p_ejari_officer_id
            if not officer:
                continue
            # sudo: whether the to-do is already there, not whether the writer
            # may see the officer's activities.
            if rec.sudo().activity_search([EJARI_ACTIVITY]):
                continue
            rec.activity_schedule(
                EJARI_ACTIVITY,
                user_id=officer.id,
                note=self.env._(
                    "%(unit)s, %(tenant)s. Register the tenancy on Ejari and enter the Ejari number on the tenancy.",
                    unit=rec.unit_id.display_name,
                    tenant=rec.tenant_id.display_name,
                ),
            )

    def _close_ejari_registration(self):
        """The number is in, so the registration to-do is done - marked done for
        whoever entered it if it was theirs, removed otherwise. The same shape as
        the approval and hand-off to-dos."""
        self.activity_feedback([EJARI_ACTIVITY], user_id=self.env.uid)
        self.sudo().activity_unlink([EJARI_ACTIVITY])

    def _set_state(self, target, **extra):
        """The one door the transition methods use. Not a way round BR-075:
        write() still checks a move into Active."""
        self.with_context(**{self.STATE_CONTEXT_KEY: True}).write({"state": target, **extra})

    # ------------------------------------------------------------------ actions
    def action_activate(self):
        """The leasing process's activation, and the gated one.

        A tenancy loaded from a legacy system is already running and is not
        passing through this gate - see `_activate_as_loaded`.
        """
        for rec in self:
            if rec.state not in PRE_ACTIVE_STATES:
                raise UserError(
                    self.env._(
                        "%(lease)s is %(state)s and cannot be activated.",
                        lease=rec.display_name,
                        state=dict(self._fields["state"].selection)[rec.state],
                    )
                )
            # A blocked unit can still have a tenant in it: blocking records
            # where the unit was and does not end the tenancy. Without the
            # second half, Occupied → Blocked let a second lease activate over
            # the sitting tenant and take `current_lease_id` from it (BR-001).
            unit = rec.unit_id
            taken = unit.state in EARNING_STATES or (unit.state == "blocked" and unit.current_lease_id)
            # A renewal takes the unit over from the tenancy it renews: same
            # tenant, same unit, the arrangement continuing. Without this the
            # guard read the outgoing tenancy as somebody else, so a renewal
            # drafted for want of cheques could never be activated at all - the
            # unit was always "taken", by the tenant's own lease (BR-001).
            succeeds = bool(rec.renewed_from_id) and unit.current_lease_id == rec.renewed_from_id
            if taken and unit.current_lease_id != rec and not succeeds:
                raise UserError(
                    self.env._(
                        "Unit %(unit)s is already taken (%(state)s) by %(tenant)s.",
                        unit=rec.unit_id.display_name,
                        state=dict(rec.unit_id._fields["state"].selection)[rec.unit_id.state],
                        tenant=rec.unit_id.current_lease_id.tenant_id.name or "another lease",
                    )
                )
            # BR-001. Vacant is "just handed back", distinct from Available
            # (re-lettable) precisely so the turnaround - cleaning, repairs,
            # compliance - happens before the next tenant moves in. Blocked is
            # withdrawn from letting. Activation set either straight to
            # Occupied, skipping the turnaround or silently undoing the block.
            if unit.state == "vacant":
                raise UserError(
                    self.env._(
                        "Unit %(unit)s has been handed back and its turnaround is not complete. "
                        "Mark the turnaround complete before letting it again.",
                        unit=unit.display_name,
                    )
                )
            if unit.state == "blocked":
                raise UserError(
                    self.env._(
                        "Unit %(unit)s is blocked and withdrawn from letting. Unblock it first.",
                        unit=unit.display_name,
                    )
                )
            # BR-018. A unit still in Draft has never been released for
            # letting, so its mandatory data was never checked. Without this
            # the release gate is decorative: a lease could be written against
            # a unit with no market rent, no DEWA number and no analytic
            # account, and activation would put a tenant in it.
            if rec.unit_id.state == "draft":
                raise UserError(
                    self.env._(
                        "Unit %(unit)s has not been released for letting. Still missing: %(missing)s.",
                        unit=rec.unit_id.display_name,
                        missing=rec.unit_id.release_blockers or self.env._("manager approval"),
                    )
                )
            exception = rec._approved_cheque_exception()
            if not rec.cheques_complete and not exception:
                raise UserError(
                    self.env._(
                        "%(lease)s is %(count)s cheque(s) short, leaving %(amount)s of the "
                        "annual rent uncovered. BRD §5.1 allows activation anyway only under "
                        "an exception approved by the Leasing Manager or CEO. Register the "
                        "missing cheques, or request an exception from this lease.",
                        lease=rec.display_name,
                        count=max(rec.cheques_expected - rec.cheques_received, 0),
                        amount=f"{rec.cheque_shortfall:,.2f}",
                    )
                )
            # BR-046. The write guard refuses this too; this one names the
            # instruments, because "which cheques" is the first thing the
            # person at the screen needs and a count does not tell them.
            uncovered = rec._uncovered_third_party_cheques()
            if uncovered:
                raise UserError(
                    self.env._(
                        "%(lease)s cannot be activated: %(cheques)s %(verb)s signed by somebody "
                        "other than the tenant with no approved undertaking. §4.2.3 requires a "
                        "signed undertaking and management approval before the cheque is "
                        "accepted. Raise one for %(payers)s.",
                        lease=rec.display_name,
                        cheques=", ".join(c.cheque_no or c.display_name for c in uncovered),
                        verb=self.env._("was") if len(uncovered) == 1 else self.env._("were"),
                        payers=", ".join(sorted(set(uncovered.mapped("drawer_partner_id.name")))),
                    )
                )
            rec._set_state("active")
            rec.unit_id._set_state("occupied", current_lease_id=rec.id)
            # BRD §3.2 keeps Renewed distinct from Expired: the outgoing tenancy
            # closes as Renewed at the moment its successor takes over, here,
            # whichever path activated the successor.
            if succeeds:
                rec.renewed_from_id._set_state("renewed")
            if exception and not rec.cheques_complete:
                exception.activation_date = fields.Datetime.now()
                rec.message_post(
                    body=self.env._(
                        "Activated with %(count)s cheque(s) outstanding under the exception "
                        "approved by %(approver)s, due %(deadline)s.",
                        count=exception.missing_cheque_count,
                        approver=exception.approved_by_id.name,
                        deadline=exception.deadline,
                    )
                )

    def _approved_cheque_exception(self):
        """The approved exception standing behind a short activation, if any."""
        self.ensure_one()
        return self.cheque_exception_ids.filtered(lambda e: e.state == "approved")[:1]

    def _uncovered_third_party_cheques(self):
        """BR-046: third-party cheques on this tenancy with no entitlement.

        A cheque is covered when an approved undertaking on the same tenancy
        names the same drawer. Matching on the drawer rather than on the cheque
        is the whole reason the undertaking is held per payer: one signature
        covers every instrument that payer hands over.

        Cancelled and replaced instruments are not held, so they are not the
        activation gate's business - refusing on a cheque we gave back would
        make a tenancy impossible to activate for an arrangement that ended.
        """
        self.ensure_one()
        covered = self.undertaking_ids.filtered(lambda u: u.state in COVERING_UNDERTAKING_STATES)
        payers = covered.mapped("drawer_partner_id")
        # sudo: this is the evidence a control reads, and from Odoo 20 a user
        # with no permission on account.payment reads `payment_ids` as empty.
        # Read as the caller, the check found nothing to object to - it failed
        # open for exactly the people it is there to stop.
        return self.sudo().payment_ids.filtered(
            lambda p: (
                p.is_third_party and p.pdc_state not in ("cancelled", "replaced") and p.drawer_partner_id not in payers
            )
        )

    def _activate_as_loaded(self):
        """Mark an already-running tenancy active without the BR-075 gate.

        This is the data-load path, not the leasing process. The migration plan
        loads active tenancies (object 14) before their cheques (object 16),
        because that is the order the dependencies allow - so a migrated
        tenancy is legitimately short of cheques at the moment it is created,
        and refusing it would make the opening load impossible.

        It is deliberately not a parameter on `action_activate`: a flag that
        skips a control tends to spread to the callers that find the control
        inconvenient. Only the sample loader and the import tooling use this,
        and a test asserts that the user-facing path still refuses.
        """
        for rec in self:
            rec.with_context(**{self.LOADED_CONTEXT_KEY: True}).state = "active"
            rec.unit_id._set_state("occupied", current_lease_id=rec.id)

    def action_request_cheque_exception(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Request Cheque Exception"),
            "res_model": "c2p.lease.cheque.exception",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_lease_id": self.id,
                "default_responsible_user_id": self.env.uid,
            },
        }

    def action_view_cheque_exceptions(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Cheque Exceptions"),
            "res_model": "c2p.lease.cheque.exception",
            "view_mode": "list,form",
            "domain": [("lease_id", "=", self.id)],
            "context": {"default_lease_id": self.id},
        }

    def action_view_events(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Tenancy Events"),
            "res_model": "c2p.tenancy.event",
            "view_mode": "list,form",
            "domain": [("lease_id", "=", self.id)],
            "context": {"default_lease_id": self.id},
        }

    def action_give_notice(self):
        for rec in self:
            if rec.state not in LIVE_STATES:
                raise UserError(
                    self.env._(
                        "Notice can only be served on a running tenancy, not one that is %(state)s.", state=rec.state
                    )
                )
            rec._set_state("notice")
            rec.unit_id._set_state("notice")

    # --- the pre-active path, BRD §3.2 -------------------------------------
    # Transitions are methods so each is a place to hang the gate the BRD asks
    # for. BR-075 now hangs on activation, above. The two that remain are
    # BR-036 (approval before an off-pricing offer is sent) and BR-072 (the
    # leasing approval rule), and both are blocked on OD-06: the BRD gives the
    # principles but not the approvers or the limits, and inventing either
    # would bake a guess into a control. So `action_approve` below records that
    # an approval happened without yet asserting who was entitled to give it.

    def _advance(self, target, allowed_from):
        for rec in self:
            if rec.state not in allowed_from:
                raise UserError(
                    self.env._(
                        "%(lease)s cannot move from %(current)s to %(target)s.",
                        lease=rec.display_name,
                        current=dict(self._fields["state"].selection)[rec.state],
                        target=dict(self._fields["state"].selection)[target],
                    )
                )
        self._set_state(target)

    def action_submit_for_approval(self):
        self._advance("pending_approval", ("draft",))

    def _approvers(self):
        """Everyone BR-072 lets approve this tenancy and who can open it.

        Read from the groups action_approve refuses by, implied groups
        included, so the CEO is here as he is there. The second half is the
        record rules' answer and not a company typed again: a manager of
        another company is not told about a tenancy they cannot see.

        Each is asked in their own companies, named outright. A browser
        session carries the sender's in its context, Odoo refuses to work as a
        user under a company that user is not in, and `with_context` puts the
        key back when it is merely left out - so asking in the sender's context
        raised, and one manager of another company would have stopped anybody
        sending a tenancy for approval at all.
        """
        self.ensure_one()
        groups = self.env["res.groups"]
        for xmlid in APPROVER_GROUPS:
            groups |= self.env.ref(xmlid)
        users = groups.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)
        return users.filtered(
            lambda u: self.with_user(u).with_context(allowed_company_ids=u.company_ids.ids).has_access("read")
        )

    def _tell_the_approvers(self):
        """A tenancy waiting for approval is on the list of everyone who may
        approve it.

        The client's coordinator sent the first tenancy for approval on
        25 December 2026 and it waited. The state changed, nothing was
        scheduled and nobody followed the record, so the Leasing Manager and
        the CEO had no way to know; the CEO was in the system the next day and
        was not shown it. It is the failure `_hand_to` exists to prevent on an
        acquisition: work sitting between two people because each thinks the
        other has it.

        Odoo's own activity, one for each approver, which is how its Approvals
        app tells several approvers: it is in each one's clock menu and
        notification, and each one's to mark done.

        Only tenancies that are waiting, and only approvers not already told,
        so calling it twice tells nobody twice - which is what lets the
        migration that brings waiting tenancies up to date call this and
        nothing else.
        """
        for rec in self.filtered(lambda r: r.state == "pending_approval"):
            # sudo: who has been told, not which of those the sender may see.
            told = rec.sudo().activity_search([APPROVAL_ACTIVITY]).user_id
            for user in rec._approvers() - told:
                rec.activity_schedule(
                    APPROVAL_ACTIVITY,
                    user_id=user.id,
                    note=self.env._(
                        "%(unit)s, %(tenant)s, %(rent)s a year. Approve it or cancel it from the tenancy.",
                        unit=rec.unit_id.display_name,
                        tenant=rec.tenant_id.display_name,
                        rent=formatLang(self.env, rec.annual_rent, currency_obj=rec.currency_id),
                    ),
                )

    def _close_the_approval_todos(self):
        """The tenancy has left Pending Approval, so nobody is waited on.

        Done for whoever moved it, if they were one of the people asked, so the
        history carries their name against the decision. Removed for the rest:
        a to-do left open on a decision already taken is how a list stops
        being read. sudo for that half only - they are other people's, and the
        person who cancels a tenancy is often not an approver.
        """
        if not self:
            return
        self.activity_feedback([APPROVAL_ACTIVITY], user_id=self.env.uid)
        self.sudo().activity_unlink([APPROVAL_ACTIVITY])

    def action_approve(self):
        """BR-072: the Leasing Director or the Leasing Manager, and nobody else.

        This docstring described the control for seven weeks while the body
        enforced nothing: anybody who could edit a lease could approve one and
        send it out. A comment asserting an approval that does not happen is
        worse than silence, because it is read as evidence that the rule
        exists - the same way the payment guard stayed described in CLAUDE.md
        after a merge had removed it.

        BR-072 names the two roles itself, so this is the spec rather than a
        guess, and both groups now exist. What the roles may approve *up to* is
        OD-06's, still open; this is the floor, not the limit.
        """
        if not self.env.su and not any(self.env.user.has_group(xmlid) for xmlid in APPROVER_GROUPS):
            raise UserError(
                self.env._(
                    "Approving a departure from standard terms is a Leasing Director "
                    "or Leasing Manager action (BR-072)."
                )
            )
        self._advance("offered", ("draft", "pending_approval"))

    def action_send_for_signature(self):
        self._advance("awaiting_signature", ("offered",))

    def action_mark_signed(self):
        """Signed is the point of no return: BRD §5.1.2 makes the signed
        document immutable, so there is no transition back out of here."""
        self._advance("signed", ("awaiting_signature",))

    def action_submit_registration(self):
        self._advance("registration_pending", ("signed",))

    def action_cancel(self):
        self._advance("cancelled", ("draft", "pending_approval", "offered", "awaiting_signature"))

    def _rent_product(self):
        """Resolve the rent product by XML ID - `name` is translatable."""
        xmlid = (
            "c2p_property_lease.product_commercial_rent"
            if self.is_commercial
            else "c2p_property_lease.product_residential_rent"
        )
        template = self.env.ref(xmlid, raise_if_not_found=False)
        product = template.product_variant_id if template else False
        if not product:
            raise UserError(
                self.env._(
                    "The rent service product (%s) is missing. Reinstall or repair "
                    "the module data before generating the subscription.",
                    xmlid,
                )
            )
        return product

    @api.model
    def _subscriptions_installed(self):
        """Subscriptions (Enterprise) is a soft dependency - it may be absent."""
        return "sale.subscription.plan" in self.env

    @api.depends_context("uid")
    def _compute_subscriptions_available(self):
        available = self._subscriptions_installed()
        for rec in self:
            rec.subscriptions_available = available

    def _find_subscription_plan(self):
        """Plan whose billing period matches the cheque schedule.

        Prefer a plan named for rent: a database can hold both a generic
        "Monthly" plan and a "Monthly Rent (12 cheques)" plan with the same
        period, and the rent-specific one is the intended match.
        """
        self.ensure_one()
        months = CHEQUE_PLAN[int(self.cheque_count)]
        Plan = self.env["sale.subscription.plan"]
        periods = [("month", months)]
        if months == 12:
            periods.append(("year", 1))
        for unit, value in periods:
            plans = Plan.search([("billing_period_unit", "=", unit), ("billing_period_value", "=", value)])
            if not plans:
                continue
            preferred = plans.filtered(lambda p: "rent" in (p.name or "").lower())
            return (preferred or plans)[0]
        return Plan

    def action_create_subscription(self):
        """Generate the recurring rent subscription matching the cheque schedule."""
        self.ensure_one()
        if not self._subscriptions_installed():
            raise UserError(
                self.env._(
                    "Rent subscriptions need the Subscriptions app, which is not "
                    "installed on this database. Everything else on the lease works "
                    "without it."
                )
            )
        if self.subscription_id:
            raise UserError(self.env._("A rent subscription already exists for this lease."))
        plan = self._find_subscription_plan()
        if not plan:
            raise UserError(self.env._("No subscription plan matches this cheque schedule."))
        product = self._rent_product()
        analytic = self.building_id.analytic_account_id
        # Creating with plan_id and confirming is enough: is_subscription and
        # subscription_state ("3_progress") follow from action_confirm().
        order = self.env["sale.order"].create(
            {
                "partner_id": self.tenant_id.id,
                "company_id": self.company_id.id,
                "plan_id": plan.id,
                "c2p_lease_id": self.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "name": f"{product.name} – Unit {self.unit_id.name}, {self.building_id.name}",
                            "product_uom_qty": 1,
                            "price_unit": self.instalment_amount,
                            "analytic_distribution": {str(analytic.id): 100.0} if analytic else False,
                        },
                    )
                ],
            }
        )
        order.action_confirm()
        self.subscription_id = order.id
        return self._open_record("sale.order", order.id)

    def _cheque_schedule(self, first_maturity=None):
        """The agreed instalment dates and amount, derived from CHEQUE_PLAN.

        One place, because there were two: the PDC register wizard carried its
        own months-per-instalment map, and that copy never gained the 3-cheque
        schedule when Stage 2 added it - so registering cheques on a 3-cheque
        lease raised KeyError. Same shape as four earlier defects here: two
        lists that must agree, with nothing asserting it.
        """
        self.ensure_one()
        count = int(self.cheque_count)
        step = CHEQUE_PLAN[count]
        start = first_maturity or self.date_start
        # The last instalment takes the rounding. Three equal cheques on 100,000
        # come to 99,999.99, and BR-075 then refused the activation for the
        # missing fil.
        amounts = [self.instalment_amount] * (count - 1)
        amounts.append(self.currency_id.round(self.annual_rent - sum(amounts)))
        return [(start + relativedelta(months=step * i), amounts[i]) for i in range(count)]

    def _cheque_journal(self):
        """The journal cheques are registered against: the dedicated PDC journal
        when the database has one, otherwise any bank journal."""
        self.ensure_one()
        Journal = self.env["account.journal"]
        company = [("company_id", "=", self.company_id.id)]
        return Journal.search([*company, ("code", "=", "PDCR")], limit=1) or Journal.search(
            [*company, ("type", "=", "bank")], limit=1
        )

    def action_generate_expected_cheques(self):
        """Create the Expected instruments the agreed schedule implies.

        BRD §3.2 starts the instrument at Expected - the slot the schedule says
        is coming, before anyone has handed a cheque over. Without these records
        a cheque slot and a cheque in the drawer are the same thing, and there
        is no forward cash forecast (BR-114).

        They are deliberately NOT received cheques: BR-075 counts only
        instruments in hand, so generating a schedule does not move a lease any
        closer to being activatable. A test asserts exactly that, because it is
        the mistake this action makes easy.
        """
        self.ensure_one()
        # sudo for the same reason as _uncovered_third_party_cheques: read as
        # a user with no accounting group this is always empty in Odoo 20, and
        # the schedule would be generated a second time on top of the first.
        if self.sudo().payment_ids:
            raise UserError(
                self.env._(
                    "This lease already has instruments registered. Add or receive them "
                    "individually rather than regenerating the schedule."
                )
            )
        journal = self._cheque_journal()
        method_line = journal.inbound_payment_method_line_ids[:1] if journal else None
        if not journal or not method_line:
            raise UserError(
                self.env._(
                    "No bank or PDC journal with an inbound payment method is configured "
                    "for this company, so instruments cannot be created."
                )
            )
        Payment = self.env["account.payment"]
        for maturity, amount in self._cheque_schedule():
            Payment.create(
                {
                    "payment_type": "inbound",
                    "partner_type": "customer",
                    "partner_id": self.tenant_id.id,
                    "amount": amount,
                    "date": maturity,
                    "journal_id": journal.id,
                    "payment_method_line_id": method_line.id,
                    "company_id": self.company_id.id,
                    "lease_id": self.id,
                    "maturity_date": maturity,
                    "pdc_state": "expected",
                }
            )
        self.message_post(
            body=self.env._(
                "Expected cheque schedule generated: %(count)s instrument(s) of %(amount)s.",
                count=self.cheques_expected,
                amount=f"{self.instalment_amount:,.2f}",
            )
        )
        return self.action_view_pdcs()

    def action_register_pdcs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Register Post-Dated Cheques",
            "res_model": "c2p.pdc.register",
            "view_mode": "form",
            "target": "new",
            "context": {"default_lease_id": self.id},
        }

    def action_renew(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Renew Lease",
            "res_model": "c2p.lease.renew",
            "view_mode": "form",
            "target": "new",
            "context": {"default_lease_id": self.id},
        }

    @api.depends("moveout_ids")
    def _compute_moveout_count(self):
        for rec in self:
            rec.moveout_count = len(rec.moveout_ids)

    def action_request_moveout(self):
        """BR-108: start the move-out case. The form opens on a new case."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Request Move-Out"),
            "res_model": "c2p.lease.moveout",
            "view_mode": "form",
            "context": {"default_lease_id": self.id, "default_move_out_date": self.date_end},
        }

    def action_view_moveouts(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Move-Outs"),
            "res_model": "c2p.lease.moveout",
            "view_mode": "list,form",
            "domain": [("lease_id", "=", self.id)],
            "context": {"default_lease_id": self.id},
        }

    def action_terminate(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Terminate Lease",
            "res_model": "c2p.lease.terminate",
            "view_mode": "form",
            "target": "new",
            "context": {"default_lease_id": self.id},
        }

    def action_view_pdcs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Cheques",
            "res_model": "account.payment",
            "view_mode": "list,form",
            # The register's list, which carries Deposit, Cleared and Bounced.
            # Odoo's own payment list has none of them, and offers a Confirm
            # that is refused on a tenant's cheque.
            "views": [(self.env.ref("c2p_property_lease.view_pdc_list").id, "list"), (False, "form")],
            "domain": [("lease_id", "=", self.id)],
            "context": {"default_lease_id": self.id},
        }

    def _open_record(self, model, res_id):
        return {"type": "ir.actions.act_window", "res_model": model, "res_id": res_id, "view_mode": "form"}

    # ------------------------------------------------------------------ cron
    @api.model
    def _cron_lease_expiry_alerts(self):
        """Raise a renewal activity on each of the RENEWAL_ALERT_DAYS bands."""
        today = fields.Date.context_today(self)
        for days in RENEWAL_ALERT_DAYS:
            target = today + relativedelta(days=days)
            leases = self.search([("state", "in", LIVE_STATES), ("date_end", "=", target)])
            if not leases:
                continue
            summary = f"Lease expires in {days} days"
            existing = set(
                self.env["mail.activity"]
                .search(
                    [
                        ("res_model", "=", "c2p.lease"),
                        ("res_id", "in", leases.ids),
                        ("summary", "=", summary),
                    ]
                )
                .mapped("res_id")
            )
            for lease in leases:
                if lease.id in existing:
                    continue
                lease.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=summary,
                    note=(
                        f"{lease.unit_id.display_name} – {lease.tenant_id.name}. "
                        f"Confirm renewal intent and check the RERA rental index before proposing an increase."
                    ),
                    date_deadline=today,
                )

    @api.model
    def _cron_expire_leases(self):
        today = fields.Date.context_today(self)
        expired = self.search([("state", "in", LIVE_STATES), ("date_end", "<", today)])
        expired._set_state("expired")
        for lease in expired:
            if lease.unit_id.current_lease_id == lease:
                lease.unit_id._set_state("vacant", current_lease_id=False)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    c2p_lease_id = fields.Many2one("c2p.lease", string="Lease", copy=False, index=True)
