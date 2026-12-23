# Status transition matrix

Source: BRD §3.2, which names the six controlled status models and then says
"the developer shall define allowed transitions, responsible roles, timestamps,
and reversal rights." That definition is this document.

Rules that hold across every model:

- **No status is overwritten without history.** Every transition writes who, when,
  from, to, and reason where one is required (BRD §3.2, §8.4).
- A transition not listed here is **blocked**. The absence of a row is a rule.
- Backward transitions are **reversals**, never ordinary edits: each needs the
  stated role and a reason, and the original row stays in the history.
- Roles are from the twenty in BRD §2.3. Where a role is marked *(proposed)*, the
  approval matrix needed to confirm it is **OD-06**, still outstanding — these are
  this document's recommendation, not an agreed rule.
- The CEO combines Business Owner and General Manager and is not split into
  separate roles (BRD §2.3).

Implementation status is shown against each model so the gap is visible rather
than discovered during build.

---

## 1. Unit — `c2p.unit`

BRD: Draft → Available → Under Marketing → Viewing/On Hold → Reserved →
Contracted → Occupied → Under Notice → Vacant → Under Maintenance/Blocked.

| From | To | Role | Trigger / condition | Reversal |
| --- | --- | --- | --- | --- |
| — | Draft | Property Administrator | Unit created | n/a |
| Draft | Available | Property Administrator | Mandatory master data complete; mandatory compliance cover in date | Available → Draft, Property Administrator, reason |
| Available | Under Marketing | Leasing Agent | Listed for letting | free both ways |
| Under Marketing | Viewing/On Hold | Leasing Agent | Viewing booked, or held for a named prospect with an expiry | free both ways |
| Viewing/On Hold | Reserved | Reservations Officer | Reservation approved and reservation amount received | Reserved → Available, Leasing Manager *(proposed)*, reason |
| Available / Under Marketing | Reserved | Reservations Officer | Direct reservation without viewing | as above |
| Reserved | Contracted | Leasing Agent | Lease reaches Signed | Contracted → Reserved, Leasing Manager *(proposed)*, reason |
| Contracted | Occupied | Property Administrator | Move-in inspection signed | Occupied → Contracted, Leasing Manager *(proposed)*, reason |
| Occupied | Under Notice | Property Administrator | Notice served or received | Under Notice → Occupied, Leasing Manager *(proposed)* — notice withdrawn |
| Under Notice | Vacant | Property Administrator | Move-out inspection signed, keys returned | Vacant → Under Notice, Property Administrator, reason |
| Occupied | Vacant | Leasing Manager *(proposed)* | Termination without notice period | reason mandatory |
| Vacant | Available | Property Administrator | Turnaround complete, compliance in date | free both ways |
| any | Under Maintenance/Blocked | Facilities Manager | Unit withdrawn from availability | returns to the state it left, Facilities Manager |

**Blocked by rule**

- Two units may not hold an active reservation or lease over the same period —
  BRD §1.1 "a unit must never have overlapping active reservations or leases",
  acceptance scenario §9.2. *Leases built (`19.0.1.18.0`):* no two tenancies in
  `COMMITTED_STATES` (Signed onwards, not closed) on one unit for overlapping
  dates, checked by constraint so the data-load path is covered too. A renewal
  is excepted against the tenancy it renews and closes it as Renewed when it
  activates. *Reservations:* to come with the reservation model (BR-051).
- Activation is refused on a Vacant unit (turnaround not complete) and on a
  Blocked unit (withdrawn from letting) — `19.0.1.18.0`.
- Draft → anything beyond Available is blocked.
- Available ← Occupied directly is blocked: a unit passes through Under Notice or
  Vacant so the move-out record exists.
- Activation is blocked where mandatory compliance cover has lapsed.

**Current implementation: all ten states built** (`19.0.1.3.0`). Transitions are
guarded methods on `c2p.unit`, not a writable field, so a move not listed above
raises rather than silently succeeding. Until `19.0.1.17.0` that sentence was
only true of the buttons: a leasing user holds write access to units, so a
direct write could set any state, including Draft → Available without the
release approval. `c2p.unit.write` now refuses a state change that does not come
through a transition, and leaving Draft runs BR-018's manager and mandatory-data
check whatever the caller asserts. `create` stays open for the opening load.

The BRD's split of *Vacant* (just handed back) from *Available* (re-lettable) is
in place, and a migration moved existing rows to Available — see
`migrations/19.0.1.3.0/`. `EARNING_STATES` and `EMPTY_STATES` in
`models/unit.py` are the single definition of "is this unit earning?", shared by
the building stats and the dashboard so the two cannot disagree. Draft and
Blocked are in neither group, which is what the old four-state model did too, so
no reported number moved.

---

## 2. Lease — `c2p.lease`

BRD: Draft → Pending Approval → Offered → Awaiting Signature → Signed →
Registration Pending → Active → Under Notice → Renewed/Expired/Terminated/Cancelled.

| From | To | Role | Trigger / condition | Reversal |
| --- | --- | --- | --- | --- |
| — | Draft | Leasing Agent | Lease created | n/a |
| Draft | Pending Approval | Leasing Agent | Submitted; required where price is off approved pricing, or the cheque schedule is non-standard | Pending Approval → Draft, Leasing Agent |
| Pending Approval | Offered | Leasing Director or Leasing Manager | Approved (BRD §9.2 names both for non-standard schedules) | Offered → Draft, Leasing Manager *(proposed)*, reason |
| Draft | Offered | Leasing Agent | Approved pricing, standard schedule — no approval needed | as above |
| Offered | Awaiting Signature | Leasing Agent | Tenant accepts; contract pack generated | free both ways, reason |
| Awaiting Signature | Signed | Leasing Agent | All parties signed; signed document immutable from here. **Refused until the tenant's mandatory application documents are verified, waived or not applicable** (BR-038, BR-077; `19.0.1.33.0`) | **No reversal.** Correction is an amendment version (BRD §5.1.3) |
| Signed | Registration Pending | Property Administrator | Ejari submission raised | free both ways |
| Registration Pending | Active | Property Administrator | Registration confirmed **and** payment instruments registered **and** mandatory documents verified | Active → Registration Pending, Leasing Manager *(proposed)*, reason |
| Active | Under Notice | Property Administrator | Notice served or received | Under Notice → Active, Leasing Manager *(proposed)* — notice withdrawn |
| Active / Under Notice | Renewed | Leasing Agent | Successor lease activated; links to it | **No reversal** once the successor is Active |
| Active / Under Notice | Expired | *system* | Term end reached with no renewal | Expired → Active, Leasing Manager *(proposed)*, reason |
| Active / Under Notice | Terminated | Leasing Manager *(proposed)* | Early termination; final settlement raised | reason mandatory, CEO *(proposed)* |
| Draft / Pending Approval / Offered / Awaiting Signature | Cancelled | Leasing Agent | Abandoned before signature | Cancelled → Draft, Leasing Manager *(proposed)* |

**Blocked by rule**

- Activation without mandatory documents verified and payment instruments
  registered, **unless** a named Leasing Manager or CEO approval is recorded with
  the outstanding items, conditions, deadline and follow-up (BRD §5.1).
- Activation of a third-party cheque lease without a signed undertaking and
  management approval (BRD §4.2.3, acceptance §9.2).
- A cheque schedule outside 1, 2, 3, 4, 6, 12 until approved by the Leasing
  Director or Leasing Manager (BRD §9.2).
- Any price override outside approved pricing without approval (BRD §9.2).
- Signed → anything backwards. Signed documents are immutable.

**Current implementation: all twelve states built** (`19.0.1.4.0`), with guarded
transition methods. `LIVE_STATES`, `PRE_ACTIVE_STATES` and `CLOSED_STATES` in
`models/lease.py` partition the twelve and are shared with the crons and the
dashboard, replacing the `("active", "notice")` pair that was written out by hand
in five places. A test asserts the partition is exact, so a state added to the
selection but to no group fails rather than quietly disappearing from every
search.

Signed has no transition out of it, per §5.1.2.

**State is not writable** (`19.0.1.17.0`). `c2p.lease.write` refuses any state
change that does not come through a transition method, not only a move into
Active as before. A bare write moved the lease and not its unit: writing
Terminated left the unit Occupied with `current_lease_id` pointing at a finished
tenancy, and Signed → Draft went straight past §5.1.2.

**BR-075 is enforced.** A tenancy cannot move into Active while its cheques are
short — neither through `action_activate` nor by writing `state`, which is what
the form's statusbar does — unless an approved `c2p.lease.cheque.exception`
stands behind it. "Short" means fewer cheques than the agreed schedule *or* less
rent covered than the annual rent; a bounced cheque does not count as received.

The line the gate does not cross is `create`. The migration plan loads running
tenancies (object 14) before their cheques (object 16), so creating a lease
already in Active stays open, and `_activate_as_loaded` exists for the loaders
that move an existing record. BR-075 is therefore a workflow control, not a
permission boundary: whoever may create a lease may create an active one.

**BR-036 and BR-072 are not enforced.** Both are approval gates and both wait on
OD-06, which owes the approver roles and the limits. The states are what make
them implementable; until they land a Draft lease can still be approved and
activated by whoever may edit it, with BR-075 the one thing that short path
cannot skip. BR-075 does not wait on OD-06 only because §8.4's no-self-approval
principle and the existing manager group are enough to hold it — see
`_check_approver`, which says what is provisional about that.

---

## 3. Payment instrument — `account.payment`

BRD: Expected → In Hand → Deposited/Presented → Cleared or Bounced →
Replaced/Cancelled. "No status may be overwritten without history."

| From | To | Role | Trigger / condition | Reversal |
| --- | --- | --- | --- | --- |
| — | Expected | Leasing Agent | Schedule generated from the lease, instrument not yet received | n/a |
| Expected | In Hand | Accounts Receivable | Physical receipt, custody recorded | In Hand → Expected, Accounts Receivable, reason |
| In Hand | Deposited/Presented | Treasury/Banking User | Banked or presented | Deposited → In Hand, Treasury *(proposed)*, reason (recall) |
| Deposited/Presented | Cleared | Treasury/Banking User | Clearing confirmed, usually by statement | **No reversal.** A reversal after clearing is a new accounting event |
| Deposited/Presented | Bounced | Treasury/Banking User | Return advice; reopens the receivable, posts bank charges, raises follow-up | — |
| Bounced | Replaced | Credit Controller | Replacement instrument received and linked both ways | — |
| Expected / In Hand | Cancelled | Credit Controller | Instrument withdrawn | reason mandatory |

**Blocked by rule**

- Undated and held cheques are **never** counted as cleared cash, in any report.
- A landlord-name cheque under Owner Management never reaches company revenue or
  company cash at any status — it posts to the custody control account only
  (BRD §1.1, OD-02, acceptance §9.2).
- Status may not be set directly; each move is its own action with its own
  history row.

**Current implementation:** all seven states, with the transition table above
enforced by `_pdc_move`. Each move is its own action; `write` refuses a direct
`pdc_state` change, so the status bar and a scripted write go through the same
rules as the buttons.

This paragraph described the code before the code did. The table and the guard
were written in `bfcdcfd` and lost in the merge at `70a1948`; from then until
`19.0.1.17.0` any cheque could be set to any state, cleared from In Hand, or
bounced after clearing. They are restored, and `tools/tests/test_pdc_buttons.py`
checks every register button against the table so the screen cannot offer a
move the model refuses.

**What each move does in the accounts** (`20.0.1.45.0`, NS-018), for a tenant's
cheque payable to this company: nothing until Deposited, which posts the receipt
and settles its instalment; Cleared only when a bank statement line matches it;
Bounced reverses the receipt on the day of the return. Odoo's own Confirm,
Cancel, Reset to Draft and Delete are refused on these cheques. A landlord-name
cheque makes no entry at any status.

A cheque this company issues to a landlord follows the same three rules from
`20.0.1.46.0` (NS-019), with the money going the other way: nothing while the
landlord holds it; Deposited, which here means presented, posts the payment and
settles the instalment's bill; Cleared only from the bank statement; Bounced
reverses it and the landlord is unpaid again.

**Not yet as specified:** the reason the table above marks mandatory. A
cancellation takes an optional reason, and the two reversals (In Hand →
Expected, Deposited → In Hand) are allowed by the table but have no action yet.
Both need a reason dialog, which `bfcdcfd` had and the merge dropped with the
rest.

Two rules the state list alone would not carry:

- **`has_bounced` is set on a bounce and never unset.** A replacement is a
  recovery, not a retraction. The dashboard's bounce rate counts instruments
  that bounced at any point, so working through a backlog of returned cheques
  cannot walk the figure to zero while payment behaviour is unchanged.
- **`is_pdc` treats an Expected instrument as part of the register** even
  though it has no cheque number yet — the number arrives with the cheque.
  `pdc_state` cannot carry that alone because it defaults to In Hand on every
  payment in the database, cheque or not; that default predates these states.

Expected instruments are created from the lease by **Generate Expected
Schedule**, which derives the dates and amount from `CHEQUE_PLAN`. They are
**not** cover for BR-075: a schedule is a promise, and the gate counts only
instruments in hand.

**Not yet built:** the landlord-name custody rule (BR-116, blocked on OD-02's
custody control account) and bank-statement reconciliation (BR-118).

---

## 4. Property listing — `c2p.property.listing` (Stage 3, not yet built)

BRD: Draft → Mandate Pending → Approval Pending → Active → Offer in Progress →
Under Transaction → Sold/Leased → Withdrawn/Expired/Cancelled.

| From | To | Role | Trigger / condition |
| --- | --- | --- | --- |
| — | Draft | Property Broker | Listing created |
| Draft | Mandate Pending | Property Broker | Awaiting signed mandate |
| Mandate Pending | Approval Pending | Property Broker | Mandate received |
| Approval Pending | Active | Sales/Brokerage Manager | Listing approved for market |
| Active | Offer in Progress | Property Broker | Offer received |
| Offer in Progress | Under Transaction | Property Broker | Offer accepted; brokerage transaction opened |
| Under Transaction | Sold/Leased | Sales/Brokerage Manager | Transaction completed |
| any | Withdrawn / Expired / Cancelled | Sales/Brokerage Manager | Reason mandatory, history preserved |

**Blocked by rule:** progression past the stage that requires a completed mandate
is blocked unless an authorised, documented exception is approved. **Which stage
that is, is configurable by transaction type, represented party and deal
circumstances** (BRD §3.2) — it is a stage gate, not one fixed rule. The
configuration values are **OD-03/OD-06 territory and not yet supplied**.

**Current implementation:** model does not exist.

---

## 5. Buyer or tenant requirement — `c2p.property.requirement` (Stage 3)

BRD: New → Qualified → Matching → Viewing → Offer/Negotiation → Converted →
Lost/Withdrawn/Expired.

| From | To | Role |
| --- | --- | --- |
| — | New | Property Broker / Leasing Agent |
| New | Qualified | Property Broker | 
| Qualified | Matching | Property Broker |
| Matching | Viewing | Property Broker |
| Viewing | Offer/Negotiation | Property Broker |
| Offer/Negotiation | Converted | Sales/Brokerage Manager |
| any | Lost / Withdrawn / Expired | Property Broker, reason mandatory |

**Current implementation:** model does not exist.

---

## 6. Brokerage transaction — `c2p.brokerage.transaction` (Stage 3)

BRD: Draft → Qualification/Due Diligence → Viewing/Marketing → Offer →
Negotiation → Reserved or Memorandum Pending → Contracted → Completion Pending →
Completed → Commission Billed → Commission Collected → Closed. May instead move
to Lost, Withdrawn, Cancelled or Reversed with an approved reason and preserved
history.

| From | To | Role | Note |
| --- | --- | --- | --- |
| — | Draft | Property Broker | |
| Draft | Qualification/Due Diligence | Property Broker | |
| Qualification/Due Diligence | Viewing/Marketing | Property Broker | |
| Viewing/Marketing | Offer | Property Broker | |
| Offer | Negotiation | Property Broker | |
| Negotiation | Reserved or Memorandum Pending | Sales/Brokerage Manager | |
| Reserved or Memorandum Pending | Contracted | Sales/Brokerage Manager | **Commission is earned here** — on signature with supporting evidence complete, not on collection (BRD §6.3.2) |
| Contracted | Completion Pending | Sales/Brokerage Manager | |
| Completion Pending | Completed | Sales/Brokerage Manager | |
| Completed | Commission Billed | Accounts Receivable | |
| Commission Billed | Commission Collected | Accounts Receivable | |
| Commission Collected | Closed | Sales/Brokerage Manager | Splits settled or provided |
| any | Lost / Withdrawn / Cancelled / Reversed | Sales/Brokerage Manager | Approved reason, history preserved |

**Blocked by rule**

- No commission share becomes payable until its own approved condition is met;
  splits must reconcile to the distributable amount (BRD §6.3.2).
- Client funds — deposits, reservation amounts, sale proceeds — are separately
  identified by client and transaction, restricted, and **never recognised as
  revenue** at any status.

**Current implementation:** model does not exist.

---

## 7. Tenancy event — `c2p.tenancy.event`

BR-098 (§5.3) names what has to be recorded against a running tenancy, and
BR-099 names the limit on what the system may then do about it: warnings,
breach notices, non-renewals and terminations follow an approved workflow with
legal review, and **"the system must not make legal decisions on its own."**

Those two together decide the shape of this model. It is a register, not a
referee. Nothing here blocks an activation, a renewal or a termination; the
`Referred` state routes a matter to a human and stops.

| From | To | Role | Trigger / condition | Reversal |
| --- | --- | --- | --- | --- |
| — | Logged | Property Management User | Event observed and recorded against a tenancy | n/a |
| Logged | Being Actioned | Property Management User | Owner has started work; action and deadline recorded | Being Actioned → Logged, same user, reason |
| Logged / Being Actioned | Referred for Decision | Property Manager *(proposed)* | Needs a management or legal decision. **Evidence mandatory** (BR-099) | Referred → Being Actioned, Property Manager *(proposed)*, reason |
| Logged / Being Actioned / Referred | Resolved | Property Management User | Result recorded | Resolved → Being Actioned, Property Manager *(proposed)*, reason |
| Logged / Being Actioned | Closed Without Action | Property Manager *(proposed)* | No action to take; reason mandatory | Closed → Logged, Property Manager *(proposed)*, reason |

**Blocked by rule**

- **The system takes no legal or contractual action from an event** (BR-099).
  An adverse event does not block activation, does not block renewal and does
  not terminate anything. `renewal_impact` is the recorder's opinion, carried
  to whoever decides; it is not a gate. A test asserts this, because it is the
  kind of helpfulness that would be added later by accident.
- **Referred for Decision requires evidence.** BR-099 requires evidence and
  legal review for the notices that follow, so referring a matter upward with
  nothing attached is refused. This is the one evidence rule the BRD itself
  supplies; any *other* mandatory-evidence threshold is **OD-06**.
- **Resolved requires a result.** BR-098 lists "result" among the attributes
  every event carries, and Resolved is the state that claims there was one.
  Closed Without Action is exempt: it concludes with a reason, which is
  required separately, and has no result by definition.
- **An event may be dated before the tenancy starts.** A missing deposit or
  document is chased between signature and start, so refusing an early date
  would make the commonest pre-start category unrecordable. What is refused is
  an event dated inside a *different* tenancy of the same unit - that belongs
  to whoever had the unit at the time.
- Status may not be set directly; each move is its own action with its own
  history row, as for every other model here.

**What seriousness does not do.** The scale records how serious the recorder
judged the matter. Which seriousness compels which action, and who must sign
off at each level, is **OD-06** — the model deliberately does not infer it.

**Current implementation:** all five states, transitions enforced on `write`
rather than only in the actions, since `state` is a writable field.

---

## 8. Move-out — `c2p.lease.moveout`

BRD §5.7 (BR-108), with §5.1.4.2 (BR-096) and §5.6 (BR-107). The sequence
reconciles Sinclair's onboarding swimlane (stage 5) and accounts workflow (§8):
one approval at each money decision. Approvers are *(proposed)* pending OD-06.

| From | To | Role | Trigger / condition | Reversal |
| --- | --- | --- | --- | --- |
| — | Requested | Property Administrator | Tenant's request logged against a running tenancy; the lease and unit go Under Notice | Cancelled, notice withdrawn |
| Requested | Dues Calculated | Accountant | Outstanding rent read from posted invoices dated on or before the move-out date; any penalty carries its reason | recalculated in place |
| Dues Calculated | Inspection Approved | Leasing Manager *(proposed)* | Not whoever calculated the dues | Cancelled |
| Inspection Approved | Inspected | Maintenance Supervisor | Charges carry the inspection notes that justify them | Cancelled |
| Inspected | Settlement Proposed | Accountant | Deposit less dues, penalty and charges, snapshotted | recalculated in place |
| Settlement Proposed | Settlement Approved | Management *(proposed)* | Not whoever proposed it (§8.4: no self-approved refunds) | none: figures frozen |
| Settlement Approved | Done | Property Administrator / Accountant | Keys, DEWA clearance, accounting posted, refund settled, acknowledgement; no cheque still held for after the move-out date | none |

**Blocked by rule**

- One open move-out per lease.
- A case is created as a request; no other starting state.
- Approval states are checked for the approver on every write, whatever the
  context; every other move needs the transition methods.
- Settlement figures cannot change once approved.
- Closing terminates the tenancy if the tenant left before its end date and
  expires it otherwise, and vacates the unit. **Vacant → Available is refused
  while any move-out on the unit is open.**
- A withdrawn notice (Under Notice → Active) is not an activation, so BR-075's
  cheque gate does not apply to it.

**Current implementation: built** (`19.0.1.20.0`). Credit notes and the refund
payment are confirmed by Accounts, not generated, until OD-05 settles payment
methods.

## Summary of gaps

| Model | BRD states | Built | Missing |
| --- | --- | --- | --- |
| Unit | 10 | **10** | — |
| Lease | 12 | **12** | — |
| Payment instrument | 7 | **7** | — |
| Property listing | 8 | 0 | 8 — model not created |
| Buyer/tenant requirement | 7 | 0 | 7 — model not created |
| Brokerage transaction | 15 | 0 | 15 — model not created |
| Tenancy event | n/a (BR-098) | **5** | — |

Every *(proposed)* role in this document is a recommendation pending **OD-06**,
which asks the client for the approval matrix and segregation-of-duties rules.
Until OD-06 is answered, the transitions can be built but the role assignments
are not agreed.
