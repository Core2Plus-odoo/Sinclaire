from odoo import api
from odoo import fields
from odoo import models
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError

# BR-114 / BRD §6.2. The register has to answer "where is every instrument"
# every day, and two of these states were missing:
#
#   expected  - the schedule says a cheque is due and none has been handed over
#               yet. Without it a missing cheque is indistinguishable from a
#               cheque nobody has entered, which is the difference between a
#               collection problem and a data-entry one.
#   replaced  - this instrument bounced and a replacement has been linked.
#               Leaving it Bounced forever makes the bounce register grow
#               without ever showing which bounces were made good.
#   cancelled - withdrawn before it was ever banked: the lease terminated
#               early, the terms were renegotiated, or the cheque was handed
#               back. Distinct from Bounced, which is a cheque that failed,
#               and from Replaced, which is a bounce made good. Without it
#               those cheques either sit In Hand forever, overstating the
#               cover, or get deleted, destroying the custody trail.
PDC_STATES = [
    ("expected", "Expected"),
    ("held", "In Hand"),
    ("deposited", "Deposited"),
    ("cleared", "Cleared"),
    ("bounced", "Bounced"),
    ("replaced", "Replaced"),
    ("cancelled", "Cancelled"),
]

# The instrument is in our custody: handed over, and not yet resolved either
# way. "Custody" is a judgement about each state rather than something
# derivable from the list, so this is a subset written by hand - and therefore
# exactly the shape that has caused five defects here. The guard is a test that
# walks every member of PDC_STATES and fails on any state this tuple has not
# classified, so adding a state to the model forces a decision about it instead
# of silently dropping those cheques out of the held figure.
CUSTODY_STATES = ("held", "deposited")

# Allowed moves, from docs/status_matrix.md §3, read as "to: from which".
#
# This table was on main once (bfcdcfd) and was lost in the merge at 70a1948,
# which kept "only what main does not already have" and so dropped the guard
# while status_matrix.md and CLAUDE.md went on describing it. For seven weeks
# a cheque could be cleared without being presented, bounced after it had
# cleared, and set to any state by a direct write. The test that walks this
# table against the register's buttons (tools/tests/test_pdc_buttons.py) and
# the refusal tests in test_cheque_payee.py exist so that cannot recur quietly.
#
# Cleared has nothing pointing out of it on purpose: a reversal after clearing
# is a new accounting event, not a status change. Only Deposited reaches
# Cleared or Bounced - a cheque cannot clear or be returned without having
# been presented, and BR-118 wants bank confirmation before anything counts as
# cleared.
# BR-187: the states from which a tenant's cheque can still be postponed. A
# deposited cheque is already with the bank, and a cleared, bounced, replaced or
# cancelled one is finished, so a hold on any of them would describe something
# that did not happen. Derived from PDC_STATES rather than retyped beside it,
# and `tools/tests/test_pdc_buttons.py` asserts it stays a subset.
HOLDABLE_STATES = ("expected", "held")

PDC_TRANSITIONS = {
    "expected": ("held",),
    "held": ("expected", "deposited"),
    "deposited": ("held",),
    "cleared": ("deposited",),
    "bounced": ("deposited",),
    "replaced": ("bounced",),
    "cancelled": ("expected", "held"),
}


class AccountPayment(models.Model):
    _inherit = "account.payment"

    # Set by _pdc_move. Named for what it asserts rather than for the check it
    # passes: a caller setting this is saying it has recorded the move. That
    # is a convention, not a boundary (CLAUDE.md) - acceptable here because
    # the write permission is already granted and what the guard protects is
    # the transition table and the history, not a privilege.
    PDC_MOVE_CONTEXT_KEY = "c2p_pdc_move_recorded"

    lease_id = fields.Many2one("c2p.lease", string="Lease", index=True, copy=False)
    head_lease_id = fields.Many2one(
        "c2p.head.lease",
        string="Head Lease",
        index="btree_not_null",
        copy=False,
        help="Set on cheques we issue to a landlord under an underwriting agreement.",
    )
    is_landlord_cheque = fields.Boolean(
        compute="_compute_is_landlord_cheque",
        store=True,
        help="Money out to a landlord, as opposed to rent in from a tenant.",
    )
    unit_id = fields.Many2one(related="lease_id.unit_id", store=True)

    # ------------------------------------------------------------ BR-187, holds
    # A hold is a dated record, not a status: see `cheque_hold_request.py` for
    # why. `pdc_state` is untouched by one, so the register and §3 still agree.
    hold_request_ids = fields.One2many("c2p.cheque.hold.request", "payment_id", string="Hold Requests")
    is_on_hold = fields.Boolean(
        compute="_compute_is_on_hold",
        store=True,
        help="An approved hold has moved this cheque's presentation date.",
    )
    original_due_date = fields.Date(
        compute="_compute_is_on_hold",
        store=True,
        help="The date the cheque was due before the first approved hold. Blank when never held.",
    )

    @api.depends("hold_request_ids.state", "hold_request_ids.original_date")
    def _compute_is_on_hold(self):
        """BR-187 wants the original due date to stay visible after a hold.

        Taken from the EARLIEST approved request, so a cheque postponed twice
        still reports the date it was first due rather than the date it was
        due before the most recent postponement.
        """
        for rec in self:
            approved = rec.hold_request_ids.filtered(lambda h: h.state == "approved")
            rec.is_on_hold = bool(approved)
            rec.original_due_date = min(approved.mapped("original_date")) if approved else False

    # BR-112 asks for the schedule line, its invoice and its payment to be
    # linked. The instrument IS the payment in this model, so the missing leg
    # was the invoice. One2many rather than a second Many2one: the inverse of
    # `account.move.c2p_instrument_id`, so there is one relation and not two
    # fields that can disagree about it. More than one row here means a
    # cancelled invoice and its re-issue, which is the case BR-112's rule
    # deliberately allows.
    instalment_invoice_ids = fields.One2many(
        "account.move",
        "c2p_instrument_id",
        string="Instalment Invoices",
        help="Invoices raised against this instalment. Normally one; a second "
        "appears only where the first was cancelled and re-issued.",
    )

    building_id = fields.Many2one(related="lease_id.building_id", store=True)
    operating_model = fields.Selection(related="building_id.operating_model", store=True, string="Operating Model")
    cheque_no = fields.Char(string="Cheque No.", copy=False)
    cheque_bank = fields.Char(string="Drawn On")
    maturity_date = fields.Date(help="Date the cheque may be banked.")
    is_pdc = fields.Boolean(string="Post-Dated Cheque", compute="_compute_is_pdc", store=True)
    # Named, because the default label for this field is "Pdc State", and that
    # is what headed the column on every cheque list and every tracked change.
    pdc_state = fields.Selection(PDC_STATES, string="Cheque Status", default="held", copy=False, tracking=True)

    # ---------------------------------------------------------- BR-047, payer
    drawer_partner_id = fields.Many2one(
        "res.partner",
        string="Drawer",
        copy=False,
        help="Whoever signed the instrument. Usually the tenant; a third-party cheque "
        "is one signed by somebody else on the tenant's behalf (BRD §4.2.3).",
    )
    is_third_party = fields.Boolean(
        compute="_compute_third_party",
        store=True,
        help="The drawer is not the tenant who owes the money.",
    )

    # -------------------------------------------------- BR-043, BR-116, payee
    payee_partner_id = fields.Many2one(
        "res.partner",
        string="Payee",
        compute="_compute_payee",
        store=True,
        readonly=False,
        copy=False,
        help="Who the instrument is payable to. Derived from the building's operating "
        "model (BRD §4.2.2) and overridable where the contract says otherwise.",
    )
    is_owner_funds = fields.Boolean(
        compute="_compute_payee",
        store=True,
        string="Owner Funds",
        help="Payable to the landlord, held by this company. Never this company's cash or rental income (BRD §6.1).",
    )
    # BR-116 wants "deposit evidence", and this deliberately does NOT reuse
    # account.payment.partner_bank_id. On an inbound payment Odoo already uses
    # that field for the account the money is received INTO, and computes it
    # from the journal - so it arrives pre-filled and would silently satisfy a
    # guard written against it. The landlord's account is a different fact and
    # needs a field of its own.
    owner_deposit_bank_id = fields.Many2one(
        "res.partner.bank",
        string="Deposited Into",
        copy=False,
        help="The landlord's own bank account this instrument was banked into on the due date (BRD §4.2.1).",
    )

    # ------------------------------------------------------------ BR-117, bounce
    bounce_reason = fields.Char(copy=False)
    bounce_charge = fields.Monetary(copy=False, help="Bank charge incurred on the return, recoverable from the tenant.")
    replacement_payment_id = fields.Many2one(
        "account.payment",
        string="Replaced By",
        copy=False,
        index="btree_not_null",
        help="The instrument given to make good this one after it bounced.",
    )
    # Set on a bounce and never unset. `pdc_state` cannot answer "has this
    # instrument ever failed?", because Replaced overwrites Bounced the moment
    # the tenant makes it good - so a bounce rate read off the state walks down
    # to zero as the backlog is worked through, while the payment behaviour it
    # claims to measure stays exactly as bad. BRD §3.2 requires status history
    # to survive; this is that requirement applied to the reporting.
    has_bounced = fields.Boolean(
        string="Ever Bounced",
        copy=False,
        index="btree_not_null",
        readonly=True,
        help="This instrument was returned unpaid at least once, even if it was later replaced.",
    )
    bounced_date = fields.Date(copy=False, readonly=True, help="When the instrument was first returned unpaid.")

    @api.depends("head_lease_id")
    def _compute_is_landlord_cheque(self):
        for rec in self:
            rec.is_landlord_cheque = bool(rec.head_lease_id)

    @api.depends("cheque_no", "pdc_state", "lease_id", "head_lease_id")
    def _compute_is_pdc(self):
        """A cheque number is the usual marker, but an Expected instrument does
        not have one yet - it is a slot in the agreed schedule, and the number
        arrives with the cheque.

        `pdc_state` cannot carry this alone because it defaults to "held" on
        every payment in the database, cheque or not. So Expected additionally
        requires a lease or head lease behind it.

        Keyed off the number alone, every instrument Generate Expected Schedule
        created was invisible: never in the register, never in Collections,
        and counted as zero by the dashboard's expected figures.
        """
        for rec in self:
            rec.is_pdc = bool(rec.cheque_no) or (
                rec.pdc_state == "expected" and bool(rec.lease_id or rec.head_lease_id)
            )

    @api.depends("drawer_partner_id", "lease_id.tenant_id")
    def _compute_third_party(self):
        """BR-047: the legal payer and the debtor are different questions.

        The receivable stays against the tenant whatever happens - somebody
        else paying does not move the obligation. What changes is who the bank
        will chase if the instrument is returned, and that is the person the
        undertaking has to name.
        """
        for rec in self:
            tenant = rec.lease_id.tenant_id
            rec.is_third_party = bool(rec.drawer_partner_id and tenant and rec.drawer_partner_id != tenant)

    @api.depends(
        "building_id.operating_model",
        "building_id.owner_id",
        # The STORED one2many, not building_id.head_lease_id: that one is a
        # non-stored compute, and a depends routed through it cannot build a
        # reliable trigger. The payee would then go stale whenever a landlord
        # agreement's collection authority was corrected - silently, and on
        # the field that decides whose money a cheque is.
        "building_id.head_lease_ids.collection_party",
        "building_id.head_lease_ids.state",
        "company_id",
        "head_lease_id",
    )
    def _compute_payee(self):
        """BR-043 / BRD §4.2.2: "Payee names shall be derived from the operating model".

        Under a head lease this company has bought the income, so tenant rent
        is payable to it. Under Owner Management the landlord owns the income
        and the cheque is written in the landlord's name - this company holds
        it and banks it into the landlord's account on the due date. Those are
        other people's funds passing through our hands, and the BRD says in
        terms they "must not be presented as company funds".

        A cheque this company issues to a landlord under a head lease is money
        out, so its payee is the landlord but the funds were always ours.
        """
        for rec in self:
            if rec.head_lease_id:
                rec.payee_partner_id = rec.head_lease_id.landlord_id
                rec.is_owner_funds = False
                continue
            # BR-022 / BRD §4.2.2: "...derived from the operating model AND
            # contract authority". The operating model was only ever half of
            # it. A head-lease agreement can authorise this company to sign
            # tenancy contracts while still requiring rent to be collected in
            # the landlord's name, and where it does, those cheques are the
            # landlord's money passing through our hands exactly as under
            # Owner Management - whatever the building's operating model says.
            #
            # The building answers it, because the rent invoice asks the same
            # question: whoever a cheque is payable to is whose income it is.
            if rec.building_id._rent_is_collected_for_owner():
                rec.payee_partner_id = rec.building_id.owner_id
                rec.is_owner_funds = True
                continue

            rec.payee_partner_id = rec.company_id.partner_id
            rec.is_owner_funds = False

    @api.constrains("owner_deposit_bank_id", "payee_partner_id")
    def _check_owner_deposit_account(self):
        """The account recorded has to be the payee's own.

        Otherwise "deposited to the landlord's account" can be satisfied by
        naming any account at all, including one of this company's, which is
        the thing BR-116 exists to rule out.
        """
        for rec in self:
            account = rec.owner_deposit_bank_id
            if not account or not rec.payee_partner_id:
                continue
            if account.partner_id != rec.payee_partner_id:
                raise ValidationError(
                    self.env._(
                        "%(account)s belongs to %(holder)s, not to %(payee)s. Owner funds "
                        "must be banked into the payee's own account.",
                        account=account.display_name,
                        holder=account.partner_id.display_name,
                        payee=rec.payee_partner_id.display_name,
                    )
                )

    @api.constrains("replacement_payment_id")
    def _check_replacement(self):
        for rec in self:
            link = rec.replacement_payment_id
            if not link:
                continue
            if link == rec:
                raise ValidationError(self.env._("An instrument cannot replace itself."))
            if link.lease_id != rec.lease_id:
                raise ValidationError(
                    self.env._("A replacement must sit on the same lease as the instrument it replaces.")
                )

    # --------------------------------------------------------------- reporting
    @api.model
    def _c2p_bounce_rate(self, ever_bounced, cleared):
        """One definition of the bounce rate, for every screen that shows one.

        Denominator is *concluded* instruments - ones that reached an outcome,
        by clearing or by failing. Cheques still in hand are excluded
        deliberately: counting them would make the rate improve every time a
        tenant hands over a new cheque, before anybody knows whether it is
        good.

        A module-level function rather than a figure each screen computes,
        because the Command Center and the tenant dossier both report this
        number and two copies of a ratio is how a client comes to be shown two
        different bounce rates for the same tenant on the same morning.
        """
        concluded = ever_bounced + cleared
        return (ever_bounced / concluded * 100.0) if concluded else 0.0

    # ------------------------------------------------------------------- guard
    def write(self, vals):
        """§3's standing rule: status may not be set directly.

        Each move is its own action, which is where the transition check and
        the chatter entry come from. A status field anyone can write makes
        both optional - an RPC call or an import could set a bounced cheque
        back to In Hand, or an Expected one to In Hand and so tick BR-075's
        cover with no cheque in the drawer.

        `create` is left open: an import or the sample loader builds
        instruments whose outcome is already known, and the register creates
        cheques that are already in hand.
        """
        if "pdc_state" in vals and not self.env.context.get(self.PDC_MOVE_CONTEXT_KEY):
            for rec in self:
                if rec.pdc_state != vals["pdc_state"]:
                    raise UserError(
                        self.env._(
                            "The status of cheque %(cheque)s cannot be changed directly. "
                            "Use the buttons on the cheque - each move is checked against "
                            "the register's rules and recorded.",
                            cheque=rec.cheque_no or rec.display_name,
                        )
                    )
        return super().write(vals)

    def _pdc_move(self, target, note=None, **extra):
        """Apply one transition, after checking it is one §3 allows.

        Checks every record before moving any, so a multi-record action either
        moves the whole selection or refuses with nothing changed.
        """
        allowed_from = PDC_TRANSITIONS[target]
        labels = dict(PDC_STATES)
        for rec in self:
            if rec.pdc_state not in allowed_from:
                raise UserError(
                    self.env._(
                        "Cheque %(cheque)s is %(current)s and cannot move to %(target)s.",
                        cheque=rec.cheque_no or rec.display_name,
                        current=labels.get(rec.pdc_state, rec.pdc_state),
                        target=labels[target],
                    )
                )
        for rec in self:
            previous = rec.pdc_state
            rec.with_context(**{self.PDC_MOVE_CONTEXT_KEY: True}).write({"pdc_state": target, **extra})
            # BR-115. Here rather than in the buttons, because this is the one
            # door every transition goes through: a custody change cannot
            # happen without the trail recording it. Derived from
            # CUSTODY_STATES, which a test already walks against PDC_STATES,
            # so there is no second list of what counts as custody.
            rec._record_custody_change(previous, target)
            body = (note(rec) if callable(note) else note) or self.env._(
                "Instrument status: %(old)s → %(new)s.",
                old=labels.get(previous, previous),
                new=labels[target],
            )
            rec.message_post(body=body)

    def _record_custody_change(self, previous, target):
        """Log a crossing of the custody boundary, and nothing else.

        A move inside custody - In Hand to Deposited - is not a handover: the
        instrument never left us, it went to the bank on our behalf. Logging
        those too would fill the trail with events nobody handed anything over
        for, and the question §6.2 asks is who held it.
        """
        self.ensure_one()
        was, now = previous in CUSTODY_STATES, target in CUSTODY_STATES
        if was == now:
            return
        self.env["c2p.cheque.custody.event"].sudo().create(
            {
                "payment_id": self.id,
                # sudo: the trail is written by the transition the user has
                # already been allowed to make. Property roles are not granted
                # create on this model, so without it recording the evidence
                # would fail after the move it describes had happened.
                "event": "received" if now else "released",
                "from_state": previous,
                "to_state": target,
                "user_id": self.env.uid,
                "counterparty_id": (self.drawer_partner_id or self.partner_id).id or False,
            }
        )

    # ------------------------------------------------------------------ actions
    def action_pdc_receive(self):
        """Expected → In Hand: the cheque has physically arrived.

        Its number is required here, and not only because a cheque in hand
        without one is not much of a record: an In Hand instrument with no
        number is not a PDC as far as `is_pdc` is concerned, so it would drop
        straight out of the register the moment it was received.
        """
        missing = self.filtered(lambda p: not (p.cheque_no or "").strip())
        if missing:
            raise UserError(
                self.env._(
                    "Enter the cheque number before recording it as received. %s instrument(s) have none.",
                    len(missing),
                )
            )
        self._pdc_move("held")

    def action_pdc_deposit(self):
        """In Hand → Deposited, and the point a tenant's cheque is posted."""
        self._pdc_move("deposited")
        self._post_deposit()

    def action_pdc_clear(self):
        """BR-116: owner funds clear into the landlord's account, not ours.

        Without the bank account on the record there is nothing showing where
        the money went, and an owner-funds cheque marked Cleared with no
        destination is indistinguishable from one this company banked for
        itself. That is the exact confusion BRD §6.1 exists to prevent.
        """
        for rec in self:
            if rec.is_owner_funds and not rec.owner_deposit_bank_id:
                raise UserError(
                    rec.env._(
                        "%(ref)s is payable to %(payee)s and is owner funds. Record the "
                        "landlord's bank account it was deposited into before clearing it.",
                        ref=rec.cheque_no or rec.display_name,
                        payee=rec.payee_partner_id.name or "the landlord",
                    )
                )
        self._check_bank_confirmation()
        self._pdc_move("cleared")

    def action_pdc_bounce(self):
        """Deposited → Bounced. Only a presented cheque can be returned unpaid.

        The bounce date is written only when the instrument has none, so an
        imported instrument that arrives already flagged keeps the date it
        failed on.
        """
        today = fields.Date.context_today(self)
        self._pdc_move(
            "bounced",
            # Per cheque, and still one call: _pdc_move checks the whole
            # selection before it moves any of it.
            note=lambda rec: (
                rec.env._("Our cheque was returned unpaid. The landlord is unpaid: follow up with the bank.")
                if rec.head_lease_id
                else rec.env._("Cheque returned unpaid. Follow up with the tenant.")
            ),
        )
        for rec in self:
            if not rec.has_bounced:
                rec.write({"has_bounced": True, "bounced_date": today})
        self._reverse_deposit()

    def action_pdc_cancel(self, reason=None):
        """Withdraw an instrument that was never banked (BR-114).

        A cleared cheque cannot be cancelled - the money moved, and undoing
        that is a credit note or a refund, not a change of status on the
        register. A bounced one cannot either: it failed, which is a fact
        about what happened and not something to erase.
        """
        if reason:
            note = self.env._("Cheque cancelled: %(reason)s", reason=reason)
        else:
            note = self.env._("Cheque cancelled before presentation.")
        self._pdc_move("cancelled", note=note)

    def action_link_replacement(self, replacement):
        """BR-117: a bounce is closed by the instrument that makes it good.

        The bounced cheque moves to Replaced rather than staying Bounced, so
        the bounce register shows what is still outstanding instead of every
        bounce that ever happened.
        """
        self._pdc_move(
            "replaced",
            note=self.env._("Replaced by %(ref)s.", ref=replacement.cheque_no or replacement.display_name),
            replacement_payment_id=replacement.id,
        )
