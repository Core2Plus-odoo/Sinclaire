# CLAUDE.md

Working notes for anyone — person or agent — picking this repository up.
`docs/PROJECT_STATE.md` is the resume point: read it first for *where things
stand*. This file is *how to work here*.

## What this is

Odoo 20 Enterprise property-management modules for **New Sinclair Property
Management LLC**, built by C2P Consultants. Five addons, in three layers:

| Module | Layer | What it is |
| --- | --- | --- |
| `sinclaire_base` | 1 | Company branding, shared config, and the `sin-*` design tokens and components |
| `c2p_property_lease` | 2 | Buildings, units, tenancies, head leases, cheque register, bank facilities |
| `c2p_ceo_command_center` | 2 | Leadership dashboard over the above |
| `c2p_property_approvals` | 2 | The rules that let three decisions be taken in Odoo's Approvals app — a bridge, installed only where Approvals is |
| `sinclaire_workspace` | 3 | Role-aware workspaces and the 360 screens — presentation only |

Versions are in the manifests; this table deliberately does not repeat them,
because a version typed in two places is the defect described below.

**The layering is a contract term, not a preference.** `c2p_property_lease` is
the supplier's work under OPL-1; `sinclaire_workspace` is client development
under LGPL-3. So business rules go in layer 2 and *only* presentation plus
derived display fields go in layer 3. A rule that creeps into the workspace
module is a licensing problem as well as an architectural one.

New screens follow the existing 360s: **inherit the form view** and add
derived fields, with the `sin-*` components from `sinclaire_base`. Do not reach
for an OWL client action — one was written for Tenant 360 and thrown away,
because a bespoke component re-implements what a form view already does and
drops every field the underlying module adds later.

The **BRD is the contract.** Requirements are catalogued in
`docs/requirement_response_matrix.md` as `BR-001`…`BR-186`; reports in
`docs/report_catalogue.md` as `RPT-001`…`RPT-090`. State machines are specified
in `docs/status_matrix.md` — that file is the spec, the code follows it.

Where this file and the BRD disagree, **the BRD wins and you flag the
conflict** rather than resolving it silently. Where the BRD is silent on a
policy, **do not guess it** — log it in `docs/decisions_required.md` as an
`OD-nn` and build the mechanism without inventing the value.

## Standard first

**Standard Odoo first, always** — C2P's direction of 24 December 2026, and it
governs every task here. Before a model, a field, a wizard or a scheduled job
is written, find the lowest rung of this ladder that does the job, and say in
the task record which one it was:

1. set-up of a standard app: a product, an account, a setting, a payment term;
2. Odoo's own automation: activities, scheduled actions, Automation Rules,
   Approvals;
3. Studio;
4. code on top of a standard record — inherit, never recreate;
5. a model of our own, only where Odoo has no record for the thing: a
   building, a head lease, the custody of a cheque.

NS-019 is the case to remember. It charged landlord rent to the accounts with
monthly entries of its own, three settings and two balances, when Odoo's
deferred expenses do the same from two dates on a bill line. It was merged,
found the next day, and withdrawn in NS-020. Looking for the standard field
before writing the compute costs a minute; the withdrawal cost a release.

An Enterprise app stays a soft dependency (hard rule 2), so the standard answer
is often *fill in Odoo's own field where it exists* and behave as an ordinary
record where it does not. And a standard feature that has not been run on the
Enterprise build is a plan, not a finding: say `NOT RUN` until it has.

One case cannot be soft. Where our rules have to sit **on the Enterprise app's
own records**, a registry check cannot carry them, because a model that may not
exist cannot be inherited. Those rules go in a bridge module of their own that
names the app in `depends` - `c2p_property_approvals` is the only one (NS-025) -
so the modules beneath it still install and are tested on Community. The price
is that CI cannot install the bridge: `tools/ci_addons.py` reports it as
skipped, its tests run only on a database that has the app, and the task record
says where that was. Never put a stand-in for an Enterprise app anywhere in this
repository to get round that. Odoo.sh lists this repository ahead of Enterprise
on the addons path, so a folder here named for the app is the one it would load.

## Engineering standard

C2P's ERP delivery standard (the Claude Code ERP Blueprint Pack) governs how work
is planned and reported here. `docs/project/AUDIT_WAVE0.md` is the Wave 0 audit of
this repository against it — read it for where the project stands against the
standard, the open blockers and the next task. `docs/project/DECISION_REGISTER.md`
maps the blueprint's twelve mandatory ADRs onto this project's evidence and its
open `OD-nn` decisions.

The pack itself is **not vendored**: this repository is public and the pack is
C2P's commercial methodology. Whether it may be committed is an open decision
(audit §8, D8), so the blueprint is referenced by section number rather than
copied in.

Report development work in the pack's form: task, repository status, impact,
plan, what was actually implemented, what was **verified** (or `NOT RUN`, which
is the honest answer for any Odoo test in this container), reconciliation,
remaining decisions, next action.

## Hard rules

1. **This repository is public.** Never commit a live hostname, database name,
   Odoo.sh build name, API key or password. `docs/DEPLOY.md` uses
   `<placeholder>` form; keep it that way. Credentials come from environment
   variables (`ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_PASSWORD`) and an
   **API key, never the admin password**.
2. **Never vendor Odoo Enterprise source.** `sale_subscription` is a
   deliberate *soft* dependency — a registry check, not an entry in `depends`
   — because the licence forbids committing it and CI cannot install it. The
   subscription actions light up when it is present and refuse with a clear
   message when it is not.
3. **Bump the manifest version on every change that must reach a database.**
   Odoo.sh upgrades a module on deploy only when the manifest version is
   higher than the one recorded in the database. Shipping changed code under
   an unchanged version restarts the build with new Python and an untouched
   schema — fields exist in the registry with no column behind them, and the
   first read raises `UndefinedColumn`. That is exactly what took production
   down on 2026-09-16. `tools/check_version_bumps.py` enforces it.
4. **Sample tenant, contact and salary data from the source workbooks must
   appear in no production template and no test export** (BRD §9.2.4).

## Before you push

```bash
ruff check . && ruff format --check .
python tools/validate_manifests.py
python tools/check_test_hygiene.py
python tools/check_action_kwargs.py
python tools/check_contrast.py
python tools/check_version_bumps.py
python tools/check_requirement_matrix.py
python tools/check_decision_ids.py
python tools/check_requirement_traceability.py
python tools/gen_data_dictionary.py --check
python -m unittest discover -s tools/tests
```

All eleven run in CI (`.github/workflows/ci.yml`). The Odoo tests
(`.github/workflows/odoo-tests.yml`) install the addons into a real database
and are the **only** gate that catches an install failure — there is no Odoo in
the dev container, so CI is the first execution of any Odoo test you write.
Say so when you report, rather than implying you ran them.

It is possible to stand one up for a session - Odoo Community from
`github.com/odoo/odoo` beside a PostgreSQL taken from npm
(`@embedded-postgres/linux-x64`, run as a non-root user) - and the 20.0 port
was done that way, against a 19.0 baseline built the same way. It is not part
of the container and does not survive it. If you did that, say that; if you
did not, the answer is still `NOT RUN`.

## Odoo 20 specifics that have bitten here

The series moved from 19.0 to 20.0 on 2026-12-20
(`docs/project/NS-006_ODOO20_PORT.md`). Every line below is a failure a real
Odoo 20 produced against this code, in the order it produced them. The first
two stop an install. Four of them stop nothing, which is why they are here.

- **`ir.model.access` and `ir.rule` are gone; both are `ir.access`.** One
  model, one file: `security/ir.access.csv` with `id, name, model_id,
  group_id/id, operation, domain`, where `operation` is a subset of `crud` and
  `model_id` is the model's *name*. A row **with** a group is a permission; a
  row **without** one is a restriction on everybody, which is what a global
  record rule was. So a company scope must have no group - put one on it and
  it scopes that group and nobody else.
- **`res.bank` is gone.** The bank's name and BIC are fields on
  `res.partner.bank` (`bank_name`, `bank_bic`), and `acc_number` is
  `account_number`. Where the bank is a counterparty - a facility's lender -
  it is a `res.partner`.
- **`res.partner.is_company` is computed from the Tax ID** and can no longer
  be set: `create({"is_company": True})` is discarded without an error. A Dubai
  company below the VAT threshold therefore reads as a person. Anything that
  must know what a party *is* holds that itself - `c2p.lease.tenant_kind` -
  and takes the contact only as a proposal.
- **An x2many into a model the user has no permission on reads as empty.** On
  19 it returned records the user could not open; on 20 it returns nothing. A
  leasing user has no accounting group on purpose, so `lease.payment_ids` was
  empty for them, and every check that read it - uncovered third-party
  cheques, cheques dated after a move-out, "a schedule already exists" -
  **found nothing to object to and passed**. A control reads its evidence
  with `sudo()`; a count shown on a form is `compute_sudo=True`. A many2one
  is unchanged. One test caught this, and only because it happened to run as
  an agent: the suite runs as the superuser, who sees everything.
- **`ir.attachment` refuses `datas` together with `mimetype`.** Pass `raw`.
- **A binary field holds a `BinaryValue`, not bytes and not base64.** Read
  the bytes with `.content`; assign `BinaryBytes(data, filename=...)` from
  `odoo.tools.binary`. Assigning bytes raises `use BinaryValue instead of
  bytes`. Base64 **text** is still accepted on write, because that is what
  the browser sends - so a test that uploads a file passes `.decode()`d
  base64, as RPC would.
- **`ir.actions.report` has no `report_file`.** Setting it raises
  `Invalid field 'report_file'` while the data loads and fails the install,
  as `groups_id` on a view does.
- **`t-esc` renders nothing.** The first printed report here had two blank
  cells where percentages belonged; the only trace is a warning in the log,
  "Unknown directives or unused attributes: {'t-esc'}". Use
  `t-out`, and make the report's test assert a *value* that only an
  expression could have produced - asserting the headings passes on a page
  with every figure missing.
- **`ir.config_parameter` has no `get_param` or `set_param`.** The calls are
  typed: `get_bool`, `get_int`, `get_float`, `get_str`, and a `set_` for
  each. The old name raises `AttributeError`, and from a `<function>` in a
  data file that stops the upgrade as the file loads.
- **Font Awesome is gone.** An icon is the name of a Material Symbol:
  `icon="payments"` on a button, `<i class="oi" data-icon="payments"/>` in a
  page. Nothing fails on an `fa-` name. The button draws a dash, the label
  draws nothing, the view loads and every test passes - so forty-eight of
  them went through the port and were found on a screen four days later
  (NS-026). The names that exist are the ones in Odoo's own icon font; take
  one that Odoo's views already use, and look at the button once.

`tools/validate_manifests.py` refuses the first three and the last two by name.

## Odoo 19 specifics that have bitten here

Still true on 20 unless a line above replaces it.

- `models.Constraint` replaces `_sql_constraints` — **v19 ignores the latter
  silently**, so a uniqueness rule written the old way lets duplicates through.
- **`ir.ui.view` has no `groups_id` in v19.** Setting it on a view record does
  not degrade — it raises `ValueError: Invalid field 'groups_id'` while the
  module's data loads and **fails the whole install**, leaving the database
  half-upgraded. Restrict view *content* with a `groups=` attribute on the
  elements inside the arch, which also strips them from the arch the reader
  is sent. `tools/validate_manifests.py` now refuses the field.
- `res.groups.privilege_id`, `res.users.group_ids`, `<list>` not `<tree>`, no
  `attrs`/`states`, and `<group>` inside a search view takes neither `expand`
  nor `string`.
- `widget="percentage"` expects a **0–1 fraction**; `widget="progressbar"`
  expects 0–100. Fifteen fields were showing `8200%` because of this.
  `tools/validate_manifests.py` now bans `widget="percentage"`.
- `fields.Selection([...])` passes its list **positionally**, not by keyword.
- A **non-stored compute cannot appear in a search domain** at all, and a
  stored compute with an incomplete `@api.depends` serves stale values with no
  error — the screen just quietly shows the wrong number.
- `has_group()` is a **genuine membership check even for the superuser**.
  Neither OdooBot nor admin is in this module's groups, so server-side code and
  test fixtures are not authorised approvers. Design for that rather than
  assuming root passes.
- Odoo demo data is off by default in v19 (`--with-demo`), so CI databases have
  a chart of accounts but no demo records.
- **`with_user(somebody_else)` keeps the session's companies.** A browser
  session carries `allowed_company_ids` in its context, Odoo raises `Access to
  unauthorized or invalid companies` the moment it works as a user who is not
  in them, and `with_context` puts the key back if it is merely left out. So
  asking "can this other user open the record" inside a user's action must name
  that user's own companies outright. The suite's context names no company, so
  nothing here meets this unless a test sets the key itself (NS-027: it would
  have stopped anybody sending a tenancy for approval once a manager of another
  company existed).

## The recurring defect in this codebase

**Two structures that must agree about a set of values, with nothing asserting
that they do.** It has caused twelve separate defects here: a cheque-schedule map
that never gained the 3-cheque option; a summary dict built from a hand-written
key tuple; a state group that drifted from the state selection; counts typed
into a markdown table; a months-per-instalment map duplicated in a wizard; and
the renewal-alert bands, which existed as a literal `(90, 60, 30)` inside the
cron while a second screen decided separately what "expiring soon" meant.

The seventh and eighth both landed on 2026-12-06 and are worth reading
together, because they show the defect is not confined to code. BR-187 cited
two open-decision ids in the model and the requirement matrix that were four
higher than the ones actually registered for it — four citations leading
nowhere, every one of them reading as deliberate. (The dead ids are named in
`tools/check_decision_ids.py`, which is excluded from its own scan; writing
them here would be a dangling citation, and the gate says so.) And two
branches
independently moved `c2p_property_lease` to `19.0.1.20.0`; the first merged,
and `check_version_bumps.py` still passed the second, because it compared
against the merge base rather than the head of `main`. Both are now gated:
`tools/check_decision_ids.py`, and the base-head comparison in
`check_version_bumps.py`. Neither gate existed before the defect it catches,
and in both cases the first version of the gate was itself wrong in a way only
a test against the old behaviour exposed.

The ninth and tenth landed on 2026-12-07 and are the sharpest reading of it,
because in both cases a gate was already watching and watching one way only.

`check_requirement_traceability.py` asserted that every requirement claiming
**Built** has a test naming it. Nothing asserted the reverse, and BR-045,
BR-046, BR-072 and BR-115 were implemented, tested and merged while all four
rows still read *Not started* — the Status column, which is the column the
client reads, understating delivery with a green gate above it. The check now
runs both directions off one parse of the matrix, in the same file, because two
files reading those rows would be the same defect again.

And NS-001 sorted 85 requirements into *extend a module we own* versus *new
custom* by reading the requirement **text**, while the matrix carried a Model
column already stating what each row attaches to. Ten of seventeen were wrong.
Two were wrong the other way: the Model cell held prose (`renewal`,
`termination workflow`) where a model name belongs, so even the derivation had
nothing to match. A column that is sometimes a fact and sometimes a sentence
cannot be derived from, and anything downstream of it gets classified by hand.

The eleventh was found on 2026-12-28 by writing the client's handbook, and it
had been on a menu the whole time. Two windows list the tenants' cheques: the
register in `c2p_property_lease` and Collections in `sinclaire_workspace`, each
with a filter of its own. Collections asked what is on the register and is not
a landlord's. The register asked what has a cheque number, so it listed the
landlords' cheques and could not list one the schedule expects (NS-028). The
licence boundary runs between the two modules, so neither view can read the
other's constant; a test in the workspace asserts the two filters are equal.

The twelfth came out of the same walk. Which journal a tenant's cheque goes on
was decided twice: by the tenancy, for the cheques its schedule expects, and by
the window that takes the cheques in. Each looked for a PDC journal and only
the tenancy fell back to a bank journal, so on a database with no PDC journal
the window proposed nothing (NS-029). The window now asks the tenancy.

The wizard's map is worth dwelling on, because it was fixed on a branch and the
defect still reached `main` from a different direction. Two people removing the
same duplication independently is not redundant work — whichever copy survives
is the one that drifts next. The fix is never "delete the copy"; it is *delete
the copy and add the test that fails if one comes back.*

So: **derive, don't type.** One constant, one place, and a test that walks the
whole set. `tools/check_requirement_matrix.py` and
`tools/gen_data_dictionary.py --check` exist because docs drift the same way.

## Migration scripts

A script that changes rows must capture them with `RETURNING` and log the
statement that puts them back — Odoo keeps no undo, and after an in-place edit
the set of affected rows exists nowhere else. Primary keys only, the whole
list, `_logger` not `print()`. `tools/tests/test_migration_reversibility.py`
enforces it over every script under `*/migrations/`, including ones not yet
written. `docs/migration_plan.md` §8 has the reasoning and the register of
scripts already applied to production.

## Controls, and what they are worth

Several requirements are **refusals** rather than features — activation gates,
overlap prevention, immutable baselines, client-money segregation. Two things
learned the hard way:

- Put the rule on the **transition, not the button**. `state` fields are
  writable and status-bar widgets write them directly, so a guard that only
  sits in an action guards nothing. `c2p.lease.write`, `c2p.unit.write` and
  `account.payment.write` refuse state moves for this reason. The payment
  guard was once lost in a merge while this file still described it; only a
  negative test notices a control that has gone, so every guard needs one.
- A **context key is a convention, not a boundary.** `c2p_lease_loaded` and
  `c2p_pdc_move_recorded` mark the data-load path; anyone can set them. That is
  acceptable where the underlying write permission is already granted and only
  the audit trail is at stake. It is **not** acceptable for a privileged act:
  the cheque-exception approver check deliberately ignores its context key,
  because otherwise the bypass just moves one layer down.

- **A standard app that routes is not yet a control.** NS-025 moved three
  decisions into Approvals, and Approvals by itself lets an officer decide on
  anybody's line, lets a request gain an approver, and lets an approval be
  taken back. The rules that close those sit on the approver lines and on
  `write`, each paired with a test of what the app does on a request of its
  own - a refusal proves nothing about our rule if the app would have refused
  anyway. Two records then hold one decision, so one map says how their states
  correspond and every path that changes either ends by asserting it.

- **A control that has to be relaxed becomes a setting that ships on.** It is
  not deleted and not commented out. NS-021 is the pattern: the document hold
  and the second-person rule were in the way of a one-person walk-through
  before go-live, so each became a company setting whose default is the
  BRD's. A step that passes with the rule off writes what it passed without
  on its own record, switching the setting is itself recorded, and an `OD-nn`
  marked as blocking go-live holds the question of when it goes back on. The
  tests then run both ways - and include one that the switch does only what
  its name says. NS-027 added the copy a document is received with on the same
  footing, after the client's first reviewer was stopped by it.

- **A to-do that code opens, code closes.** NS-007 gave each step of an
  acquisition a to-do for the next person, and nothing took the last one away:
  when the lists were read on production, ten of the eleven open were for a
  step already taken (NS-028). Open and close in the same change, both on
  `write`, under an activity type of the module's own. Odoo closes by type, and
  by default only what code scheduled, so a reminder a person added is left
  alone. And an upgrade that moves existing to-dos to a new type does it in
  SQL: through the ORM an activity's summary, date and person are recomputed
  from its type.

## Style

Match the surrounding code: same comment density, same naming, same idiom.
Comments here explain **why**, and often cite the BRD section or the defect
that motivated the line. Tests are named as sentences describing the property
under test. Keep that.

When a test exists to catch a specific past defect, say so in its docstring —
and make sure it actually fails against the old behaviour before trusting it.
A test written against a bug makes the bug permanent; that has happened here.

A test that a rule is *still* there needs the same proof the other way: take
that one rule out and see the test fail. One written for NS-027 passed with its
rule removed, because a second rule refused the same act first; the fixture
has to leave the rule under test as the only thing that can refuse.
