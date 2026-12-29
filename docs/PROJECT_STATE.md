# Project state — resume point

**As at 2026-12-01.** This is the handover brief: everything a new session
needs in order to pick the build up, with no commercial terms in it.

Read it in this order:

1. **This file** — where things stand.
2. **`CLAUDE.md`** — how to work here. Non-negotiable; it encodes defects that
   have already cost production time.
3. **`docs/project/AUDIT_WAVE0.md`** — the repository audited against C2P's ERP
   delivery standard, with the open blockers and risks.
4. **`docs/requirement_response_matrix.md`** — the contract, as `BR-001`…`BR-186`.

Everything below is evidence from the repository as it stands. Where a figure
is derived rather than observed, it says so.

---

## 1. What this is

Odoo 20 **Enterprise** property-management modules (19 until 2026-12-20;
`docs/project/NS-006_ODOO20_PORT.md`) for New Sinclair Property
Management LLC, on Odoo.sh. Five addons in three layers:

| Module | Layer | Licence | What it is |
| --- | --- | --- | --- |
| `sinclaire_base` | 1 | LGPL-3 | Branding, shared config, the `sin-*` design tokens and components |
| `c2p_property_lease` | 2 | **OPL-1** | Buildings, units, tenancies, head leases, cheque register, bank facilities, tenancy events |
| `c2p_ceo_command_center` | 2 | **OPL-1** | Leadership dashboard over the above |
| `c2p_property_approvals` | 2 | **OPL-1** | Bridge to Odoo's Approvals app (Enterprise): three decisions are taken there, by the people named on three approval types. Not installable in CI |
| `sinclaire_workspace` | 3 | LGPL-3 | Role-aware workspaces, the 360 screens, the lease reports — presentation only |

Versions live in the manifests and are deliberately not repeated here; a
version typed in two places is this codebase's recurring defect.

**The layering is a contract term, not a preference.** Layer 2 is the
supplier's work under OPL-1; layer 3 is client development under LGPL-3. A
business rule that creeps into `sinclaire_workspace` is a licensing problem as
well as an architectural one. Layer 3 gets presentation and derived display
fields, nothing else.

**The settled screen pattern: inherit the form view, add derived fields, use
the `sin-*` components.** Do not reach for an OWL client action. One was
written for Tenant 360 and deleted unmerged — it re-implemented what a form
view already does, grew a second set of design tokens, and sat in the
supplier-licensed module.

## 2. Where the code stands

**Merged to `main` through PR #26, plus #24.** Since the last handover:
BR-018's unit release gate (#15), Tenant 360 and the ever-bounced fact (#14),
the BR-098 tenancy event register (#25), the RPT-017/018/019 lease reports
(#26), and head-lease onboarding (#24).

### Built

- **Buildings, units, tenancies** — the BRD's ten-state unit model (§3.2) and
  twelve-state lease model (§5.1), every transition a guarded method.
- **Head leases** — the underwriting side: coverage ratio, break-even
  occupancy, gross margin, landlord cheque register.
- **Tenant cheque register** — the full seven-state instrument model,
  replacement chains, and a bounce record that survives replacement.
- **BR-075** — a tenancy cannot start with its cheques short without an
  approved `c2p.lease.cheque.exception`.
- **BR-098 tenancy event register (Partial)** — eleven event categories, five
  states, a deadline cron, an evidence rule, and the refusal BR-099 requires:
  the register records events and **does not compute a verdict** on the
  tenant. `docs/status_matrix.md` §7 is its spec.
- **CEO Command Center** — occupancy, contracted rent, vacancy loss, expiry
  profile at 30/60/90, cheque position, bounce rate, deal margin.
- **The workspace layer** — Property Portfolio, Building 360, Unit 360,
  Collections register, Tenant 360.
- **RPT-017/018/019 (Partial)** — rent roll, lease register, renewal pipeline,
  as native list, pivot and graph views. The remaining gap on all three is
  **scheduled delivery**, which Odoo does not give a list or pivot view.
- **Multi-company record rules** — seven `ir.rule` records, with a test that
  walks the registry and fails if a new `c2p.*` model gains `company_id`
  without one.
- **Tooling** — nine checkers in `tools/`, all nine in CI, each written after a
  specific defect got through.
- **Stage 1 documentation** — requirement matrix (186 entries), report
  catalogue (90), generated data dictionary, status matrix, migration plan,
  decisions log, open-decisions register, Wave 0 audit, decision register.

### Counted, not estimated

`tools/check_requirement_matrix.py` reports the coverage, so it cannot drift
from the documents:

- **Requirements:** 12 Built, 33 Partial, 141 not started, of 186.
- **Reports:** 0 Built, 22 Partial, 68 not started, of 90.

Those counts are the honest picture, and they move **down** as often as up —
Built was 16 before #24 landed, and closer work on head-lease onboarding
reclassified four requirements that had been called complete. **Nothing has
been inflated to Built**:
BR-098 and the three lease reports are Partial with their exact gaps named in
`docs/report_catalogue.md` and the matrix.

## 3. Open pull requests — read this before merging anything

| PR | Branch | State | What it needs |
| --- | --- | --- | --- |
| [#24](https://github.com/Core2Plus-odoo/Sinclaire/pull/24) | `head-lease-onboarding` | **Merged**, green on both checks | Done |
| [#27](https://github.com/Core2Plus-odoo/Sinclaire/pull/27) | `claude/intelligent-rubin-oiwzeb` | **Odoo CI failing**, and now version-collided | Two real test failures, both its own, plus the version move below |

**#24's collision is the case worth learning from, and #27 now has it too.**
#24 had claimed
`c2p_property_lease 19.0.1.15.0` with a `migrations/19.0.1.15.0/` directory to
match, and `main` reached that same version while the branch sat open. Merging
it as it stood would have shipped changed Python under a version Odoo.sh has
already recorded: the build restarts with new code against an untouched
schema, and the migration directory never executes. That is hard rule 3 and
the exact shape of the 2026-09-16 outage. The fix was to move the module to
`19.0.1.16.0` **and rename the migration directory with it** — the directory
name is the only thing that decides whether the script runs, so the two are
never renamed separately.

**#27 now needs the same move.** It sets `c2p_property_lease 19.0.1.16.0` with
a `migrations/19.0.1.16.0/post-migrate.py`, and #24 merging took that number.
`main` is at `19.0.1.16.0`, so #27 goes to `19.0.1.17.0` with its migration
directory renamed to match. `tools/check_version_bumps.py` will catch the
manifest; **nothing catches the directory**, which is why it is called out
here.

**#27's two failures**, for whoever owns that branch:

- `sinclaire_workspace/tests/test_collections.py` ::
  `test_an_expected_cheque_cannot_be_bounced` expects the Bounce button's
  `invisible` to read `pdc_state not in ('held','deposited')`, but the view
  offers Bounce only on `('deposited',)`. The view's own comment says Bounce
  belongs to a deposited cheque only, so the **test assertion looks like the
  stale half** — but `PDC_TRANSITIONS` decides, not the comment.
- `c2p_property_lease/tests/test_cheque_exception.py` ::
  `test_writing_the_state_straight_to_active_is_refused` expects the word
  `cheque` in the refusal, and gets the generic lease state-guard message
  instead. The guard order changed; the specific refusal no longer reaches it.

Neither is an infrastructure flake and neither is unrelated to the diff.

## 4. What is deployed, and the gap

Production was last upgraded on **2026-10-06**, to `c2p_property_lease
19.0.1.6.0`. `main` is now at `19.0.1.15.0`. **Nothing merged since has been
deployed** — that is PRs #14 through #26, two modules' worth of UI, and the
multi-company record rules.

**Three migrations have never executed anywhere**, because CI builds fresh
databases and no migration runs there:

- `19.0.1.8.0` `post-migrate`
- `19.0.1.12.0` `post-migrate` — the `has_bounced` backfill. Watch for its
  `flagged N previously bounced cheque(s)` line on the first real upgrade.
- `19.0.1.16.0` `post-migrate` — arrived with #24.

One migration *has* run against real data: `19.0.1.3.0` `pre-migrate`, which
moved **23 units** from Vacant to Available on 2026-10-06. It logged the count
but not the identities, so that edit is **not reversible from the data**. That
is why `tools/tests/test_migration_reversibility.py` now enforces the rule over
every script under `*/migrations/`, including ones not yet written.

The next instance installs all of this at once rather than upgrading through
it. That is the safer direction, but it means the first install is the first
time this combination has ever run outside CI.

## 5. The engineering standard

C2P's ERP delivery standard (the Claude Code ERP Blueprint Pack) governs how
work is planned and reported here.

- **`docs/project/AUDIT_WAVE0.md`** is the Wave 0 audit against it: capability
  inventory, risks **R1–R7**, gates **A–E**, decisions **D1–D8**, and a §9 that
  records what was deliberately *not* done and why.
- **`docs/project/DECISION_REGISTER.md`** maps the twelve mandatory ADRs onto
  this project's evidence and its open `OD-nn` decisions. ADR-005 is recorded
  **N/A** — there is no stock in this build.

**The pack itself is not vendored.** This repository is public and the pack is
C2P's commercial methodology, so it is referenced by section number rather
than copied in. Whether it may be committed is open as **D8**. Do not vendor
it to settle the question.

Report development work in the pack's form: task, repository status, impact,
plan, what was implemented, what was **verified** (or `NOT RUN`),
reconciliation, remaining decisions, next action.

## 6. Open items, in the order I would take them

### Now

1. **#27 is someone else's branch, is red, and is now version-collided.** Its
   two failures are above and are in code the PR touches, so they are its own
   to fix; its manifest and migration directory both need to move to
   `19.0.1.17.0`.
2. **Deploy.** The record-rule fix that closed audit risk R2 — cross-company
   readability of head leases and banking facilities — **only takes effect on
   deploy**. Until then it is a fix in source only.
3. **BR-075 UAT.** `docs/uat/BR-075_cheque_gate.md` has 27 cases and needs a
   staging database restored from production, two logins in different roles,
   and a **named business owner**. Section 4 asks four questions that are not
   tests and matter more than the cases.
4. **Tell the leasing team** about the renewal change before they meet it
   cold. It is the one that will look like a bug: the wizard now drafts the
   successor and leaves the outgoing tenancy running instead of activating it.

### Blocked on the client

| ID | What is missing | What it blocks |
| --- | --- | --- |
| **D1** | **Scope.** Which is undecided at the contractual level, not merely the planning one. The Phase Zero gap analysis in the Dropbox record (`04 Scope`) is the reason and has the recommendation; read it before sequencing anything | The whole roadmap. Nothing else should be sequenced until this is answered |
| **OD-06** | Approval matrix, limits, role-to-permission mapping | BR-036, BR-072, every *(proposed)* role in `status_matrix.md`, sensitive-report visibility, and the real approver for BR-075 |
| **OD-09** | Opening data volumes, cutover date, historical retention | The migration schedule |
| **OD-02** | Custody control account for landlord-name cheques | BR-116 |
| **OD-05, OD-08, OD-10** | See `docs/decisions_required.md` | Various |
| **D7** | Sign-off on dropping the BRD's proposed `x_` field prefix | Recorded with a full proposed→implemented mapping in `docs/decisions.md` |
| **D8** | May the blueprint pack be committed to this public repository? | §5 above |

Where the BRD is silent on a policy, **do not guess it** — log it as an
`OD-nn` and build the mechanism without inventing the value.

**Fourteen requirements are contractually excluded** at the client's request —
HR and payroll: BR-059, BR-062–BR-067, BR-119, BR-143–BR-148. All are not
started, so nothing is lost by leaving them. Do not build them; confirm the
list against the Dropbox `04 Scope` folder before touching that area.

### Next build pieces, unblocked

- **Scheduled report delivery**, the one gap shared by RPT-017/018/019 and the
  thing BRD §8.3 wants that a native view does not give.
- **`cleared` should follow bank reconciliation, not a button.** A correction
  to an earlier design of mine: BR-118 says no cheque is treated as cleared
  before bank or landlord confirmation, and today that is asserted by a user
  action while Odoo's own `account.payment.state` and outstanding-account
  machinery sit unconnected beside it. Configure the PDC journal's outstanding
  account first, then derive `cleared`, keeping the manual path only for the
  landlord-account case the BRD explicitly allows.
- **Payment-term duplication.** `action_generate_expected_cheques` produces a
  forward view that Odoo already produces from invoice due dates under
  instalment payment terms. The *instrument* expectation is justified; the
  *cash forecast* should point at receivables, or the two will drift.
- **The rest of the report catalogue** — 68 of 90 not started.

### Long-standing debts

- Never run on an Odoo.sh **staging** branch — only CI and production.
- VAT is documented but not enforced in code.
- No module icons; no Arabic translations (every upgrade logs
  `no translation for language ar_001`).
- The user-guide PDF documents a superseded fee model and needs rewriting.
- `actions/checkout@v4` and `actions/setup-python@v5` target deprecated Node 20.

## 7. How to not repeat what has already gone wrong

### The local gate has a blind spot, and it is the important one

The nine checks in `CLAUDE.md` are all static. **Nothing local loads a view,
instantiates a model, or runs against the ORM** — there is no Odoo in the dev
container. CI is the first execution of any Odoo test you write. Four commits
passed the local gate and were rejected by CI for exactly that reason. This is
audit risk **R5**.

So: say `NOT RUN` when reporting an Odoo test, rather than implying you ran
it. And when you find a class of failure the static checks could have caught,
add the checker — `tools/check_action_kwargs.py` exists because
`action_resolve` was given a rule its signature could not accept, and five
tests died in CI for want of one keyword.

### The recurring defect

**Two structures that must agree about a set of values, with nothing asserting
that they do.** Seven instances so far: a cheque-schedule map that never gained
the 3-cheque option; a summary dict built from a hand-written key tuple; a
state group that drifted from its selection; counts typed into a markdown
table; a months-per-instalment map duplicated in a wizard; the renewal-alert
bands, which lived as a literal `(90, 60, 30)` in a cron while another screen
decided separately what "expiring soon" meant; and `c2p.lease` having no
`operating_model` at all, so a money pivot summed head-lease revenue into
owner-management rent administered.

The wizard's map is the one to dwell on: it was fixed on a branch and the
defect still reached `main` from a different direction. **The fix is never
"delete the copy". It is delete the copy and add the test that fails if one
comes back.** Derive, don't type. One constant, one place, a test that walks
the whole set.

### Controls

- Put the rule on the **transition, not the button**. `state` fields are
  writable and status-bar widgets write them directly, so a guard that only
  sits in an action guards nothing.
- A **context key is a convention, not a boundary.** Acceptable where the
  underlying write permission is already granted and only the audit trail is
  at stake; never for a privileged act. The cheque-exception approver check
  deliberately ignores its context key, because otherwise the bypass just
  moves one layer down.
- `has_group()` is a **genuine membership check even for the superuser**.
  Neither OdooBot nor admin is in this module's groups, so server-side code
  and test fixtures are not authorised approvers.
- **The test suite runs as superuser, which ignores record rules entirely.**
  A company-scope test that does not use `with_user()` verifies nothing.

### Two process lessons

- When removing a field or renaming one, **grep for the name being removed**,
  not the new one. A `ValueError: Invalid field 'annual_rent'` raised *before*
  a record rule was consulted, so the security test on that run verified
  nothing while appearing to pass its setup.
- Odoo resolves an action xmlid in a view **at load time**, so a view that
  references a wizard action must load *after* it in the manifest.

`CLAUDE.md` carries the v19-specific traps — `models.Constraint` replacing
`_sql_constraints` silently, `ir.ui.view` having no `groups_id` (it raises and
fails the whole install), `widget="percentage"` taking a 0–1 fraction, a
non-stored compute being unusable in a search domain. Read that list before
writing v19 code; each line is a defect that happened here.

## 8. Standing up a new instance

The code does not depend on any instance existing. Odoo.sh pulls *from*
GitHub; it never held the source.

1. Create the Odoo.sh project (or any Odoo 20 Enterprise host) and point it at
   `Core2Plus-odoo/Sinclaire`, branch `main`.
2. Install `sinclaire_base`, `c2p_property_lease`, `c2p_ceo_command_center`,
   `sinclaire_workspace`. **`account` must be configured first** — a chart of
   accounts and a bank journal with an inbound payment method, or the cheque
   register cannot create instruments.
3. Create a **PDC journal with code `PDCR`** if cheques are to be kept on a
   journal of their own. Without one, the tenancy and Register PDCs both use
   the first bank journal (NS-029).
4. For a demo portfolio: *Property → Configuration → Load Sample Portfolio*,
   as an Administrator - nobody else is offered it or may run it (NS-028).
   Idempotent; creates 6 buildings and 100 units with leases, cheques,
   invoices, head leases and facilities.
5. For real data, follow `docs/migration_plan.md` — object order matters, and
   objects 11 to 13 are **hand-entered** before the dependent loads, because
   they are commitments to pay real money and must be transcribed from signed
   agreements: head leases, owner-management contracts, banking facilities.
6. `docs/DEPLOY.md` has the deploy and backfill procedure, in `<placeholder>`
   form. **This repository is public** — do not write a real host or database
   name into it, and use an API key, never the admin password.

### Before a trial instance is deleted

Take an Odoo.sh backup. Everything from the sample loader is regenerable from
code; anything *hand-entered* — head leases, owner-management contracts,
banking facilities, real tenancies, tenants or cheques — exists in the database
only. It is worth five minutes in *Property → Operations → Head Leases* and
*Finance → Banking Facilities* to see which it is.

## 9. Things worth knowing that are not obvious from the code

- **`sale_subscription` is a deliberate soft dependency** — a registry check,
  not an entry in `depends` — because the licence forbids committing Enterprise
  source and CI cannot install it. The subscription actions light up when it is
  present and refuse with a clear message when it is not. Never vendor it.
- **Sample tenant, contact and salary data from the source workbooks must
  appear in no production template and no test export** (BRD §9.2.4).
- **Production was displaying sample-portfolio figures** on 2026-09-16 (6
  buildings, 100 units, AED 7,622,400 contracted rent). Whether that was
  deliberate, and whether it was ever cleared, was never settled — logged as N2
  in `docs/decisions_required.md`. Settle it before any real load.
- **The September outage was caused by an unbumped manifest version**, not by
  bad code. Everything passed lint and installed cleanly into an empty
  database; it broke only when upgrading a database that already held the
  previous version. `tools/check_version_bumps.py` exists for that, and §3
  above is the same failure caught before it shipped.
- Two guidance errors of mine during that incident, recorded so they are not
  repeated: I gave `<db>` as an unmarked placeholder, which bash read as a
  redirect; and I recommended `odoo-bin` where Odoo.sh provides `odoo-update`.
- **Report catalogue rule 1: never aggregate across operating models.**
  Head-lease rental revenue, owner-management gross rent administered and
  brokerage transaction value are not the same kind of number. Rule 2:
  operational counts come from the property models, financial actuals from
  posted accounting.
- `docs/decisions.md` carries the architectural decisions with their reasoning
  (AD-01…AD-05), including why head lease and owner management are two models
  rather than one with a flag: it makes the client-money rule structural
  instead of a conditional branch.
- **Where `CLAUDE.md` and the BRD disagree, the BRD wins and you flag the
  conflict** rather than resolving it silently.

## 10. The record outside this repository

This repository is public, so the governance record cannot live in it. The
agreement, the scope schedules, **the BRD itself**, the delivery plan, the
client's own process documents, UAT and go-live material all live in the C2P
Dropbox under **`/Sinclair`**, whose `00 README.md` is the index and is
maintained.

`docs/project/NEW_SESSION_KICKOFF.md` carries the folder map and says which
documents to read before planning work — above all the Phase Zero gap analysis
in `04 Scope`, which is what D1 in §6 actually rests on.

Two rules about that record:

- **Nothing from it gets committed here**, including its contractual or
  commercial status in summarised form. Cite a document by folder and filename.
  Hard rule 1 and BRD §9.2.4 are the same rule from this side.
- **The BRD may not be uploaded yet.** It is a `.docx` and that connector
  writes plain text, so `01 Client documents` may hold only transcriptions. If
  you need its exact wording, ask for it rather than paraphrasing the matrix
  back — "the BRD wins" is worthless if what you are quoting is a paraphrase.
