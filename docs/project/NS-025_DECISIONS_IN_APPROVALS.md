# NS-025. Three decisions are taken in Approvals, by the people named there

**Task.** Package 2 of the standard-first review of 24 December 2026. Three
records each carried an approval step of their own: a cheque exception
(BR-075), a cheque hold (BR-187) and a third-party cheque undertaking (BR-045).
Each had an Approve and a Reject button, and one security group deciding who
might press them, because who *should* is not something this repository can
answer (OD-11, OD-06). Odoo already has the place where a client answers it:
the approvers named on an approval type. So who approves, and the decision,
move to Odoo's Approvals app. The record keeps what Approvals has no notion of:
the evidence a request is judged on, the gates it must pass, and what approving
it does.

**Standard first.** Rung 2, Odoo's own automation: Approvals owns the approvers,
the request, the to-do on the approver's list and the decision. Rung 4 for the
rest: `approval.request` and `approval.approver` are inherited, never recreated,
to carry the rules below. No model of our own was added, and none was removed:
the three records are rung 5 and stay, because Odoo has no record for a cheque
exception.

**Repository status before.** `main` at `1cfa9dc`, `c2p_property_lease`
`20.0.1.50.0`, deployed.

**Impact.**

- `c2p_property_approvals` `20.0.1.0.0`, new. A bridge module: it depends on
  `c2p_property_lease` and on `approvals`, an Enterprise app, and installs by
  itself where both are present. It adds one column, `approval_request_id`, to
  each of the three tables; three approval types; and inherited views.
- `c2p_property_lease` `20.0.1.51.0`. Two `write` methods, no change of schema.

**Installing it changes nothing by itself.** The three approval types are
delivered with nobody named on them, and a request raised while nobody is named
is decided exactly as before. Nothing moves until an administrator names
approvers on a type, and then only requests raised after that.

## Why a module of its own

Hard rule 2 keeps an Enterprise app a soft dependency, so that the modules here
install and are tested on Community. That holds: `c2p_property_lease` has no
dependency on Approvals and does not know the bridge exists. But the rules below
have to sit on Approvals' own records, and a registry check cannot carry them -
a model that may not exist cannot be inherited. So they are in a module that
names the app in `depends`, the only one in the repository that does.

The price is that **CI cannot install it.** `tools/ci_addons.py` lists it as
skipped and says why. Its tests run on a database that has Approvals, and this
record says below where that was. No stand-in for Approvals is in the
repository and none may be added: Odoo.sh lists this repository ahead of
Enterprise on the addons path.

## What was implemented

**Three approval types** (`data/approval_category_data.xml`, `noupdate`):
*Cheque exception*, *Cheque hold*, *Third-party cheque undertaking*. Each asks
for one approval and names nobody. The approvers and the minimum are fields on
the type, in Approvals' own configuration, and an upgrade does not put them
back.

**Raising the request** (`models/approval_linked.py`). When a cheque exception
or a hold is created, or an undertaking is submitted, and its type names
approvers, an approval request is raised: owned by whoever raised the record,
carrying the tenancy, the tenant or payer, the amount and a summary of what is
being asked, and submitted to the people named. The record shows the request
and its status in place of its own Approve and Reject.

Three cases leave a record on its own buttons instead, with a note on the
record saying why. None is refused, because raising a record is not the
privileged act:

- the type names nobody;
- the type, with the requester left out, names fewer people than it asks for;
- the type's own set-up refuses the request, for instance by requiring a
  document.

A type also belongs to one company, and a record of another company is not sent
to it.

**The decision.** When the approvers' decisions make the request Approved or
Refused, the record's own `action_approve` or `action_reject` runs, as the
approver, in the same transaction. Everything those methods already did still
happens and nothing was copied out of them: the follow-up activity on an
exception, the cheque's new date on a hold, the note on the tenancy for an
undertaking. Their gates still hold too. An approver who approves an undertaking
that lacks its signed undertaking is refused in Approvals, with the lease
module's own message, and the request stays where it was.

`_check_approver` is the one method replaced rather than extended. With a
request behind the record, who may decide is read from that request; without
one it is the property-manager rule as before.

**One map per model** (`models/cheque_requests.py`). Each of the three says how
its states correspond to the statuses of an approval request, and which of its
methods carries an outcome out. Every rule reads that map, and
`test_every_linked_model_is_declared_whole` walks it against the two selections
for every model that carries the link, including ones not yet written.

**In `c2p_property_lease`.** The approver check on a cheque hold and on an
undertaking ran only in the Approve and Reject actions. The context key those
actions set on their own write was therefore the whole of the control: a user
holding write access who set it could approve a hold or an undertaking they had
raised themselves by writing `state`, and name anyone as having decided it.
`_check_approver` in both models has always said the key is no boundary. The
check now runs on the write, the decider is stamped from the user who passed
it, and only on the records being decided. The cheque exception already worked
this way.

## What is refused, and what is not

Approvals routes requests. It was not written as a control, and on the
Enterprise build it does three things a control cannot allow: an Approvals
Officer can record a decision on another approver's line, a request can be
given a further approver after it is raised, and an approval can be taken back
after it was given. Each was run on a request raised by hand, to see it happen,
before the rule against it was trusted.

On a request raised from one of the three records:

- **the requester is never among their own approvers.** Their line is left off
  when the request is raised (BRD §8.4);
- **a decision is recorded by the approver whose line it is,** and by nobody
  else - not an Approvals Officer, and not the superuser;
- **the approvers are fixed when the request is raised.** Lines cannot be
  added, removed or pointed at another user, and the request keeps its type
  and its requester;
- **the request's status is not written by hand.** It is computed from the
  lines, and a computed field is still a writable one;
- **the record cannot be decided any other way.** Its own Approve and Reject,
  and a write of `state` with or without the context key, are refused while a
  request stands behind it;
- **the link is written by the system only,** when the request is raised. It
  cannot be set on create, changed or cleared, and a request that a record
  points at cannot be deleted;
- **neither record moves without the other once the decision is made.** An
  approval cannot be withdrawn, and the request cannot be cancelled or sent
  back to draft, after the record has been approved or rejected.

Withdrawing is not a decision and is not refused. A hold or an undertaking that
is withdrawn cancels its request, and a request cancelled in Approvals
withdraws the hold or the undertaking. An undertaking withdrawn after it was
approved keeps its approved request.

**A cheque exception's request cannot be cancelled.** An exception has no
Withdrawn state: once asked for it is approved or rejected, and the person who
asked may do neither. The first version let the cancellation through and left
the exception Requested. Run on the Enterprise build, that was a dead end: the
owner could cancel the request and then held no right in Approvals to take it
back to draft. A status a record has no outcome for is now one its request is
refused, with a message naming who decides.

Not refused, and not changed: a request raised by hand in Approvals, on any
type, behaves as the app ships it. Each refusal above is paired with a test of
that.

## Verified

**Locally**, on Odoo 20 Community built from source for this session beside a
PostgreSQL 16, with a stand-in for the Approvals app kept outside the
repository. The stand-in declares the models, fields and methods of Approvals
that the bridge touches; it is a fast loop, not the proof.

- The bridge's own tests: 42, all passing.
- The full suite of the five modules, on a database upgraded from
  `20.0.1.50.0` with the bridge installed fresh: 882 tests, 0 failed, 0 errors,
  6 skipped (three need Subscriptions, three need Enterprise deferrals).
- What the merge does to a database without Approvals, and what installing
  Approvals then does: upgrading `c2p_property_lease` alone left the bridge
  uninstalled, and installing the stand-in afterwards installed the bridge
  with it.
- **Seen to fail.** The seven new tests of the lease-module fix were run
  against the two models as they are on `main`: 7 of 43 failed, every one by
  assertion. The bridge's tests were run against a copy with every guard taken
  out: 14 of 42 failed, every one by assertion, and they are the fourteen that
  test a refusal.

**On the Enterprise staging build**, against the real Approvals app.

- The upgrade to `20.0.1.51.0` and the install of the bridge from Apps both
  completed; the install took six seconds. Approvals was already installed
  there, so the bridge installing by itself alongside it is **NOT RUN** on
  Enterprise. The build that carried the upgrade ended with Odoo.sh's
  *Warning*, as every build that upgrades the lease module has; its log had
  been dropped before it was read, so what the warning was is not confirmed.
  The two builds after it, which changed only the bridge, ended *Success*.
- 54 checks on the code as it is here, run as six users - a requester, a
  property manager, two named approvers holding no property role, a requester
  who is also named, and an Approvals Officer - inside savepoints that were all
  rolled back. 54 of 54 as expected, and the counts of users, partners,
  approval requests, approval types and the three records were the same after
  as before.
- Eight of the 54 are the app by itself on a request raised by hand: it is
  pending once its owner submits it; an officer decides another approver's
  line; an approval is taken back; the request gains an approver, and gains
  one from an officer who does not own it; the owner cancels; the owner cannot
  take it back to draft; an officer can.
- The first run, of an earlier version, was 53 of 58. All five traced to one
  fact about the app, the owner's missing right to reopen a cancelled request,
  and two of them were on an exception's request. That is the origin of the
  rule above.
- The two screens were opened and looked at: the exception with its request
  shown and no Approve or Reject, and the approval request with its owner,
  type, contact, amount, reference, summary, the to-do for the approver and the
  way back to the record. Looking found three things the tests had not, all
  fixed, and looked at again afterwards: a count of nought was dropped from
  the summary, because it was tested against `False`; the deadline was printed
  as `01/07/2027`; and the button's icon was an `fa-` name, which Odoo 20
  draws as a placeholder.

**In CI**: the eleven gates, and the Odoo tests on the four modules CI can
install - 845 tests, 0 failed, 0 errors, with `c2p_property_approvals` reported
as skipped. **NOT RUN in CI:** every test of `c2p_property_approvals`.

## Reconciliation

Built to the design recorded on 24 December, with three differences.

- The lease-module fix was not in the design. It is here because the bridge
  replaces `_check_approver` and that check was not reached on every path into
  the decision; shipping the bridge on top of it would have left the old route
  open for any record without a request.
- "An approval type with no approvers named leaves requests on the old
  buttons" became three cases, not one, once the requester is left off.
- Refusing the cancellation of an exception's request was not in the design.
  It came from the staging run.

Requirement matrix: no status changes. BR-045, BR-075 and BR-187 were Built and
are; their responses now say where the decision is taken.

## Remaining decisions

- **OD-40, new:** who is named on each of the three approval types, and whether
  one approval is enough. Until it is answered the module is installed and
  idle.
- **OD-11** now points at OD-40 for the hold. **OD-06** still owes the roles
  behind the names.

Noticed and not changed here:

- The undertaking's evidence gate - the signed undertaking, the acceptance of
  responsibility, the payer's papers - is still only in `action_approve`. A
  manager who did not raise the undertaking can skip it by writing `state` with
  the context key. The approver check is closed; this is the same shape one
  layer on.
- Stat buttons in `c2p_property_lease` name `fa-` icons, which Odoo 20 draws as
  a placeholder.
- The second company (BR-004) needs approval types of its own before its
  records are sent anywhere.
- Requests already open when approvers are first named stay on their own
  buttons. There is no action that sends them to Approvals afterwards.
- Cancel still shows on an exception's approval request, and answers with the
  refusal.

## Next action

Merge on C2P's word. On production that upgrades `c2p_property_lease` and
changes nothing else: Approvals is not installed there, so the bridge is not
either. Installing Approvals, which brings the bridge with it, and naming
approvers on a type are each a separate decision for C2P and the client.
