from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

from .operating_cost import vacancy_loss

# BRD §3.2: Draft → Available → Under Marketing → Viewing/On Hold → Reserved →
# Contracted → Occupied → Under Notice → Vacant → Under Maintenance/Blocked.
# Allowed transitions, roles and reversal rights are in docs/status_matrix.md.
UNIT_STATES = [
    ("draft", "Draft"),
    ("available", "Available"),
    ("under_marketing", "Under Marketing"),
    ("viewing_hold", "Viewing / On Hold"),
    ("reserved", "Reserved"),
    ("contracted", "Contracted"),
    ("occupied", "Occupied"),
    ("notice", "Under Notice"),
    ("vacant", "Vacant"),
    ("blocked", "Under Maintenance / Blocked"),
]

# The three groups every report and KPI must agree on. Defined once here
# because building stats, the dashboard and the leasing flow all need the same
# answer to "is this unit earning?" - and a disagreement between them is
# invisible until two screens show different occupancy.
#
# EARNING: a lease is running or about to run, so rent is being charged.
# EMPTY: in the portfolio, lettable, earning nothing. This is what vacancy loss
#   is measured over, and it is exactly the set that was a single "vacant"
#   state before the BRD's ten-state model was adopted - so the numbers on the
#   dashboard do not move.
# Draft (not yet in the portfolio) and Blocked (deliberately withdrawn) are in
# neither, which also matches the previous behaviour.
EARNING_STATES = ("contracted", "occupied", "notice")
EMPTY_STATES = ("available", "under_marketing", "viewing_hold", "reserved", "vacant")

# BR-122. Lease states that leave a unit empty behind them. `renewed` is
# excluded because the tenancy continued, and `cancelled` because it never
# started - neither produces a vacancy, and counting them would date the
# vacancy from a tenancy that was never lived in.
VACANCY_END_STATES = ("expired", "terminated")

# Which date a unit's vacancy loss is counted from. Named on the record
# rather than left implicit, because `never_let` units are deliberately
# excluded from the loss figure and a reader needs to see that rather than
# infer it from a zero (OD-20).
VACANCY_BASIS = [
    ("lease_end", "Last tenancy expired"),
    ("never_let", "Never let - no expiry to age from"),
    ("occupied", "Not vacant"),
]

UNIT_TYPES = [
    ("studio", "Studio"),
    ("1br", "1 Bedroom"),
    ("2br", "2 Bedroom"),
    ("3br", "3 Bedroom"),
    ("shop", "Retail Shop"),
    ("office", "Office"),
]

# BRD §4.1 declares a building's units as residential and commercial, and
# §6.4 taxes the two differently. One answer to "is this unit commercial?",
# read by the building reconciliation (BR-016), the lease's VAT treatment and
# the sample portfolio. It used to be the literal ("shop", "office") typed in
# each of them; a test asserts it names only real unit types.
COMMERCIAL_UNIT_TYPES = ("shop", "office")

# The two words Business Development's unit sheet uses. Defined here because
# the acquisition's unit list imports it: a row there becomes a unit here.
KITCHEN_TYPES = [
    ("closed", "Closed"),
    ("open", "Open"),
]

# NS-047. Client point, Business Development 8: which way the apartment looks.
# One list, shared with the acquisition's unit list as the kitchen types are.
VIEW_FACINGS = [
    ("front", "Front Facing"),
    ("side", "Side Facing"),
    ("back", "Back Facing"),
]

# BR-018: a unit is released for letting only once the data a lease depends on
# is actually present. Each entry is (field, label, test). The test is given a
# unit and answers "is this satisfied?" - so a rule that is not met names
# itself in the refusal rather than failing anonymously.
#
# Why each one is here rather than merely desirable:
#   area, type    - the lease quotes rent against them
#   floor         - the unit cannot be found for a viewing or a handover
#   market rent   - BR-017's floor-rent override and every vacancy-loss figure
#                   read it; zero silently reports the unit as worthless
#   DEWA premise  - utilities cannot be transferred at move-in without it
#   analytic a/c  - BR-012 posts all rent and cost for the building against it;
#                   letting a unit on a building without one produces rent that
#                   cannot be attributed to the property that earned it
RELEASE_REQUIREMENTS = [
    ("unit_type", "Unit type", lambda u: bool(u.unit_type)),
    ("floor", "Floor", lambda u: bool(u.floor)),
    ("area_sqft", "Area (sq ft)", lambda u: u.area_sqft > 0),
    ("market_rent", "Market rent", lambda u: u.market_rent > 0),
    ("dewa_no", "DEWA premise number", lambda u: bool(u.dewa_no)),
    (
        "building_id",
        "Analytic account on the building",
        lambda u: bool(u.building_id.analytic_account_id),
    ),
]


class C2pUnit(models.Model):
    _name = "c2p.unit"
    _description = "Property Unit"
    _inherit = ["mail.thread", "image.mixin"]
    _order = "building_id, name"
    _rec_names_search = ["name", "building_id.name"]
    _check_company_auto = True

    name = fields.Char(string="Unit No.", required=True)
    building_id = fields.Many2one("c2p.building", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="building_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    unit_type = fields.Selection(UNIT_TYPES, default="1br", required=True)
    floor = fields.Char()
    area_sqft = fields.Float(string="Area (sq ft)")
    market_rent = fields.Monetary(
        string="Market Rent (Annual)",
        help="Reference rent used when quoting. Compare against the RERA rental index band on renewal.",
    )
    # BR-017: three rate sets. Market rent is what the unit is quoted at; floor
    # rent is the approved minimum below which an offer needs a manager. They
    # are held per term rather than derived from the annual figure, because a
    # monthly let is not an annual rent divided by twelve - short lets carry a
    # premium, and the daily rate is an exception product under BRD 5.
    #
    # market_rent is the annual figure and keeps its name: the dashboard,
    # building statistics and vacancy loss all read it.
    market_rent_monthly = fields.Monetary(string="Market Rent (Monthly)")
    market_rent_daily = fields.Monetary(string="Market Rent (Daily)")
    floor_rent = fields.Monetary(
        string="Floor Rent (Annual)",
        help="Approved minimum annual rent. An offer below this needs Leasing Manager approval.",
    )
    floor_rent_monthly = fields.Monetary(string="Floor Rent (Monthly)")
    floor_rent_daily = fields.Monetary(string="Floor Rent (Daily)")
    rera_index_low = fields.Monetary(string="RERA Index Low")
    rera_index_high = fields.Monetary(string="RERA Index High")
    state = fields.Selection(
        UNIT_STATES,
        # BR-018. BRD §4.1 requires units to be released for marketing only
        # after mandatory data and approval checks pass, so a new unit starts
        # in Draft and reaches Available only through action_release.
        default="draft",
        required=True,
        tracking=True,
    )
    state_before_block = fields.Selection(
        UNIT_STATES,
        copy=False,
        readonly=True,
        help="Where the unit was when it was blocked, so unblocking returns it there.",
    )
    current_lease_id = fields.Many2one("c2p.lease", string="Current Lease", copy=False)
    lease_ids = fields.One2many("c2p.lease", "unit_id", string="Lease History")
    tenant_id = fields.Many2one(related="current_lease_id.tenant_id", string="Tenant", store=True)
    lease_end = fields.Date(related="current_lease_id.date_end", string="Lease Ends", store=True)
    # NS-032. "Lettable" in one place, read by the enquiry's unit picker and the
    # availability filter, so both mean the same thing. Derived from EMPTY_STATES
    # - the set the comment above calls the one every screen must agree on - not
    # a second state list that would drift from it.
    is_lettable = fields.Boolean(
        compute="_compute_is_lettable",
        store=True,
        string="Available To Let",
        help="In the portfolio and earning nothing. A tenant enquiry can be recorded against it.",
    )

    @api.depends("state")
    def _compute_is_lettable(self):
        for rec in self:
            rec.is_lettable = rec.state in EMPTY_STATES

    dewa_no = fields.Char(string="DEWA Premise No.")
    # NS-010. On Business Development's unit sheet from the first costing, and
    # until now dropped when the sheet became units.
    kitchen = fields.Selection(KITCHEN_TYPES)
    bathrooms = fields.Integer()
    balconies = fields.Integer()
    view_facing = fields.Selection(VIEW_FACINGS, string="View")
    release_blockers = fields.Char(
        compute="_compute_release_blockers",
        string="Missing Before Release",
        help="What still has to be filled in before this unit can be released for letting (BR-018).",
    )
    is_releasable = fields.Boolean(compute="_compute_release_blockers")

    # --- BR-122: vacancy loss ---------------------------------------------
    vacancy_start = fields.Date(
        compute="_compute_vacancy",
        store=True,
        string="Vacant Since",
        help="The date the last tenancy ended. The client's vacancy register "
        "ages from tenancy expiry, not from the day the unit was noticed empty.",
    )
    vacancy_basis = fields.Selection(
        VACANCY_BASIS,
        compute="_compute_vacancy",
        store=True,
        string="Vacancy Measured From",
        help="Which date the loss is counted from, named on the record so a "
        "unit excluded from the figure is visible rather than silently zero.",
    )
    vacancy_days = fields.Integer(
        compute="_compute_vacancy",
        store=True,
        help="Days empty, as at the last nightly refresh.",
    )
    vacancy_loss = fields.Monetary(
        compute="_compute_vacancy",
        store=True,
        string="Vacancy Loss",
        help="Market rent / 365 x days empty, the client's own formula. Rent forgone to date, not an annual exposure.",
    )

    _unit_uniq = models.Constraint(
        "UNIQUE (building_id, name)",
        "Unit numbers must be unique per building.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name"):
                vals["name"] = vals["name"].strip()
        return super().create(vals_list)

    @api.constrains("name", "building_id")
    def _check_unit_number_unique_as_written(self):
        """BR-016: duplicate unit numbers are blocked - including the ones the
        database constraint cannot see.

        UNIQUE (building_id, name) compares bytes, so "A101" and "a101" are two
        units to it, and an import from a hand-kept workbook produces exactly
        that. Leading and trailing spaces are stripped on the way in, which
        covers the other half.
        """
        for rec in self.filtered("name"):
            key = rec.name.strip().casefold()
            twins = rec.building_id.unit_ids.filtered(
                lambda u, rec=rec, key=key: u != rec and (u.name or "").strip().casefold() == key
            )
            if twins:
                raise ValidationError(
                    self.env._(
                        "%(building)s already has unit %(other)s. Unit numbers must be unique per "
                        "building, whatever their capitals or spacing.",
                        building=rec.building_id.display_name,
                        other=twins[0].name,
                    )
                )

    @api.depends(
        "unit_type",
        "floor",
        "area_sqft",
        "market_rent",
        "dewa_no",
        "building_id.analytic_account_id",
    )
    def _compute_release_blockers(self):
        for rec in self:
            missing = [label for _f, label, ok in RELEASE_REQUIREMENTS if not ok(rec)]
            rec.release_blockers = ", ".join(missing)
            rec.is_releasable = not missing

    @api.depends("name", "building_id.code")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"{rec.name} – {rec.building_id.name}" if rec.building_id else rec.name

    # ------------------------------------------------------------------- guard
    # Set by _set_state. A convention, not a boundary (CLAUDE.md): it keeps
    # moves going through the transition methods for users who already hold
    # write access. The one privileged move - out of Draft, BR-018's release -
    # is checked in write() whether or not the key is set.
    STATE_CONTEXT_KEY = "c2p_unit_state_recorded"

    def write(self, vals):
        """Refuse a state change that does not come through a transition.

        status_matrix.md §1 says unit state is "not a writable field", and it
        was: a leasing user holds write access to units, so `write({"state":
        "available"})` released a Draft unit without the manager approval or
        the mandatory-data check BR-018 requires, and any other state could be
        set the same way - including the ones the double-let guard reads.

        Leaving Draft is the release, a Leasing Manager's approval, so that
        check ignores the context key: a caller asserting it has recorded the
        move does not make them a manager. `env.su` covers the loader, as in
        `action_release`.
        """
        if vals.get("name"):
            vals = dict(vals, name=vals["name"].strip())
        if "state" in vals:
            for rec in self:
                if rec.state == vals["state"]:
                    continue
                # Blocking a Draft unit is not releasing it, and unblocking
                # returns it to Draft, so neither needs the release check.
                if rec.state == "draft" and vals["state"] != "blocked":
                    rec._check_release()
                elif not self.env.context.get(self.STATE_CONTEXT_KEY):
                    raise UserError(
                        self.env._(
                            "The status of %(unit)s cannot be set directly. Use the unit's "
                            "buttons, or the lease's - each one checks the move is allowed.",
                            unit=rec.display_name,
                        )
                    )
        return super().write(vals)

    def _set_state(self, target, **extra):
        self.with_context(**{self.STATE_CONTEXT_KEY: True}).write({"state": target, **extra})

    def _check_release(self):
        """BR-018: who may release a unit, and what it needs first."""
        # env.su covers the loader and any automated path: those create units
        # with complete data and have no interactive approver to be.
        if not self.env.su and not self.env.user.has_group("c2p_property_lease.group_property_manager"):
            raise UserError(self.env._("Releasing a unit for letting is a Leasing Manager action."))
        for rec in self:
            if rec.state == "draft" and rec.release_blockers:
                raise UserError(
                    self.env._(
                        "%(unit)s cannot be released for letting. Still missing: %(missing)s.",
                        unit=rec.display_name,
                        missing=rec.release_blockers,
                    )
                )

    # ------------------------------------------------------------------ actions
    # One method per transition rather than a writable state field: each is a
    # place to hang the guard and the approval the BRD asks for, and a
    # transition that is not listed here is one the user cannot make.
    # docs/status_matrix.md is the specification.

    def _move_to(self, target, allowed_from):
        for rec in self:
            if rec.state not in allowed_from:
                raise UserError(
                    self.env._(
                        "%(unit)s cannot move from %(current)s to %(target)s.",
                        unit=rec.display_name,
                        current=dict(self._fields["state"].selection)[rec.state],
                        target=dict(self._fields["state"].selection)[target],
                    )
                )
        self._set_state(target)

    def action_release(self):
        """Draft → Available: the unit enters the lettable portfolio.

        BR-018. This is the only way out of Draft, and it is refused while
        anything a lease depends on is still missing. The refusal names every
        gap at once rather than one per attempt, because the person filling
        the record in wants the whole list.

        Releasing is a Leasing Manager action: it is the approval the BRD asks
        for, and the point after which the unit can be marketed and let.
        """
        self._check_release()
        self._move_to("available", ("draft",))

    def action_market(self):
        self._move_to("under_marketing", ("available", "viewing_hold"))

    def action_hold(self):
        self._move_to("viewing_hold", ("available", "under_marketing"))

    def action_reserve(self):
        self._move_to("reserved", ("available", "under_marketing", "viewing_hold"))

    def action_release_reservation(self):
        self._move_to("available", ("reserved",))

    def action_turnaround_complete(self):
        """Vacant → Available: the unit is re-lettable again.

        BR-108: not while a move-out on it is still open. Settlement, keys and
        the DEWA clearance belong to the tenant who left, and a unit marketed
        before they are done is one whose next tenant can inherit the last
        one's utility account or find the keys still out."""
        open_cases = self.env["c2p.lease.moveout"].search(
            [("unit_id", "in", self.ids), ("state", "not in", ("done", "cancelled"))]
        )
        if open_cases:
            raise UserError(
                self.env._(
                    "%(case)s is still open, so the unit cannot be re-let yet. Close the move-out first.",
                    case=open_cases[0].display_name,
                )
            )
        self._move_to("available", ("vacant",))

    def action_block(self):
        """Remember where the unit was: a blocked unit returns to the state it
        left, not to Available. Returning an occupied unit to Available would
        leave a tenant in place on a unit the system believes is lettable, and
        the activation guard reads that state - so a second lease could be
        activated over the sitting tenant (BR-001)."""
        for rec in self:
            if rec.state != "blocked":
                rec.state_before_block = rec.state
        self._move_to("blocked", tuple(s for s, _ in UNIT_STATES if s != "blocked"))

    def action_unblock(self):
        for rec in self:
            if rec.state != "blocked":
                raise UserError(self.env._("%(unit)s is not blocked.", unit=rec.display_name))
            rec._set_state(rec.state_before_block or "available", state_before_block=False)

    # ------------------------------------------------------------- BR-122
    @api.depends("state", "market_rent", "lease_ids.state", "lease_ids.date_end")
    def _compute_vacancy(self):
        """Rent forgone while the unit stands empty.

        The dependency list is the honest part. It names the real stored
        fields this reads - the unit's state, its rent, and the state and end
        date of its own leases - and it cannot name the one input that
        actually moves the number every night, which is today's date.
        `@api.depends` has no way to say "today", so the field is refreshed by
        `_cron_refresh_vacancy` below and is otherwise accurate as at the last
        run. That is the standard trade for an ageing figure, and it is
        written down here because a stored compute that silently goes stale is
        precisely the failure CLAUDE.md warns about; the difference is that
        this one has a cron behind it and says so in the field's help.

        It deliberately does **not** reach through `building_id.head_lease_id`
        for a never-let unit's start date. That field is a non-stored compute,
        and a stored field depending through one serves stale values with no
        error - the lesson from the operating-cost base, where
        `@api.depends` could not traverse a computed One2many at all.
        """
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.state not in EMPTY_STATES:
                rec.vacancy_start = False
                rec.vacancy_basis = "occupied"
                rec.vacancy_days = 0
                rec.vacancy_loss = 0.0
                continue

            ended = rec.lease_ids.filtered(lambda lease: lease.state in VACANCY_END_STATES and lease.date_end)
            start = max(ended.mapped("date_end")) if ended else False
            if not start:
                # No tenancy has ever ended here, so there is no expiry to age
                # from. Reported as never_let rather than as zero days of loss:
                # a newly acquired building's unlet stock does cost money from
                # the day the landlord is first paid, and whether that belongs
                # in this figure is OD-20, not something to decide here.
                rec.vacancy_start = False
                rec.vacancy_basis = "never_let"
                rec.vacancy_days = 0
                rec.vacancy_loss = 0.0
                continue

            rec.vacancy_start = start
            rec.vacancy_basis = "lease_end"
            # The day the tenancy ended is the tenant's, so the clock starts
            # the day after: a unit relet the morning after expiry lost
            # nothing, and counting the expiry date itself would charge the
            # company a day of loss on every clean turnaround.
            rec.vacancy_days = max((today - start).days, 0)
            loss = vacancy_loss(rec.market_rent, rec.vacancy_days)
            rec.vacancy_loss = rec.currency_id.round(loss) if rec.currency_id else loss

    @api.model
    def _cron_refresh_vacancy(self):
        """Re-age the empty units, because the field's real input is the date.

        Only the units that can carry a loss, so the daily write stays
        proportional to the vacancy rather than to the portfolio.
        """
        empty = self.search([("state", "in", EMPTY_STATES)])
        if not empty:
            return
        self.env.add_to_compute(self._fields["vacancy_days"], empty)
        self.env.add_to_compute(self._fields["vacancy_loss"], empty)
