# NS-000 — Baseline verification and release readiness

Task: NS-000, controlled delivery reset.
Repository state: `97e1979` on `main`, plus this branch.
Date: 6 December 2026.
Scope executed: the trimmed NS-000 agreed with the Managing Partner — verification
pass, standard-first fit-gap, environment and release plan, and one consolidated
register extending the documents that already exist. The separate `NS_*` registers
in the original task were **not** created; see §7.

No production writes, no configuration changes, no module installations and no
merges to `main` were made in the course of this task.

---

## 1. The 186 / 187 discrepancy — answered and fixed

**Cause.** BR-187 was added to the matrix on 6 December from the client's Accounts
Department workflow (`AW` §7.7) and implemented the same day. A section was added
stating that BR-187 onward are candidates for Schedule 1A rather than agreed
scope. The *counts were not separated*, so the summary table totalled 187 and the
headline sentence read "187 requirements, BR-001 to BR-187".

The prose said candidate; the arithmetic said baseline. The figure anyone reads is
the arithmetic. **An un-agreed requirement had entered the contractual
denominator** — scope extension by accident rather than by decision, in the
document BRD §9.1 makes the evidence of scope agreement.

**Fix, in this branch.** The matrix now carries two tables: a contractual baseline
(BR-001..BR-186) and a separate candidate block. `check_requirement_matrix.py`
derives both from the rows and additionally parses the headline sentence, failing
if the stated total or the stated range reaches above BR-186.
`tools/tests/test_requirement_matrix_baseline.py` reproduces the 6 December state
and fails against the previous checker.

**Corrected position:** 186 contractual requirements — **16 Built, 35 Partial, 135
Not started**. One candidate requirement, BR-187, built and counted apart.

---

## 2. Verification of what is claimed Built or Partial

52 rows claim Built or Partial. Each was checked by deriving evidence from the
tree rather than reading the Status column back.

**Traceability from requirement to code and test:**

| Evidence | Built | Partial |
| --- | --- | --- |
| A — id cited in code **and** named by a test | 11 | 11 |
| B — id cited in code, no test names it | 1 | 1 |
| C — implementation exists, id cited nowhere | 4 | 9 |
| D — no code and no citation | 1 | 14 |

**28 of 52 rows have their BR id cited nowhere in any addon. 30 have no test
naming them.**

### What that does and does not mean

It does **not** mean the work is absent. All four `Cus` rows claiming Built with no
citation were inspected, and every one has a working implementation:

| Row | Implementation found |
| --- | --- |
| BR-015 | `c2p_property_lease/wizard/landlord_cheque_register.py`, `action_issue` (line 58) |
| BR-068 | `c2p_property_lease/models/lease.py`, `_rent_product` (line 676) |
| BR-076 | `models/lease.py`, `action_activate` (line 462) → `unit._set_state("occupied")` (line 545) |
| BR-113 | `wizard/pdc_register.py`, `action_confirm` (line 79) |

So the gap is **traceability, not delivery**. That is a smaller finding than it
first appears and a real one regardless: a Built claim nobody can follow to a test
cannot be re-checked when the code moves, and this repository has already lost a
control in a merge while the documentation still described it.

Two rows deserve separate treatment:

- **BR-008** ("tenants and landlords have no Odoo access") is a negative property
  enforced by creating no portal users. Nothing in a repository can evidence it. It
  needs a configuration export, not a test.
- **BR-183** ("browser-based, mobile-responsive access") is classified `Std` and is
  a property of Odoo. It was never work, and counting it as Built inflates the
  figure.

The `D` bucket is dominated by `Rep` (6) and `Cfg` (4) — reports and configuration,
which correctly leave no custom code. **This is the structural limit of NS-000 §2:
a repository audit cannot verify configuration.** Roughly a quarter of the claimed
rows have their evidence in the Odoo.sh database, and confirming those needs a
configuration export that does not currently exist.

### Control introduced

`tools/check_requirement_traceability.py` now requires every row claiming Built to
be named by a test. The six current gaps are listed explicitly and the list is
ratcheted — `tools/tests/test_requirement_traceability.py` asserts its size against
a recorded high-water mark, so it can shrink and cannot grow without a deliberate
edit in two files.

---

## 3. Standard-first fit-gap

Classification of the 186 contractual requirements, as the matrix currently
records it:

| Class | Count | Built | Partial | Not started |
| --- | --- | --- | --- | --- |
| `Cus` custom | **119** | 13 | 21 | 85 |
| `Cfg` configuration | 31 | 1 | 6 | 24 |
| `Rep` report | 19 | 1 | 6 | 12 |
| `Mig` migration | 5 | 0 | 1 | 4 |
| `Std` standard | 4 | 1 | 1 | 2 |
| `Int` integration | 4 | 0 | 0 | 4 |
| unclassified | 4 | 0 | 0 | 4 |

**64% of the contractual baseline is classified as custom development.** For a
project whose stated discipline is standard-first, that is the single number most
worth challenging, and it has never been challenged: the classification is
hand-entered and no gate tests it.

The matrix defends it, and the defence is partly sound — the BRD's requirements are
disproportionately *refusals* (activation gates, approval gates, overlap
prevention, immutable baselines, client-money segregation), and standard Odoo
supplies records rather than refusals. That holds for the control requirements.

It does not obviously hold for 119 of them. Odoo 19 Enterprise ships Studio
approval rules, automation rules, server and scheduled actions, activities and
approval chains. Some share of the 85 not-started `Cus` rows is very likely
configuration or native automation misclassified as custom, and each one wrongly
classified is custom code written, tested, maintained and supported under OPL-1
for the life of the engagement.

**I am not able to re-classify them in this task without inventing client policy**
— many depend on OD-06 (approval matrix and segregation-of-duties), which decides
whether a given gate is a Studio approval rule or a custom guard. A re-classification
pass is the proposed next task; see §7.

One caution the fit-gap must carry: a guard implemented as a Studio approval rule
sits on the *button*. This codebase learned the hard way that status-bar widgets
write state fields directly, so a button-level approval guards nothing. Where a
requirement is a genuine refusal, native approval tooling is not a substitute.

---

## 4. Environment and release readiness

**Verdict: not ready. One S1 outstanding.**

**S1 — there is no staging tier.** Every branch on the Odoo.sh project sits under
Development, which builds against demo data. The Definition of Done requires a
module to be installed clean *and* upgraded on a fresh copy of production data.
**That has never been done on this project, for any release.** Builds that pass
today prove the modules install into an empty database; they prove nothing about
upgrading the client's.

**Observed, and corrected in the record.** Earlier reporting in this session
attributed two failed production builds to test failures in BR-187. The build
pages say otherwise, verbatim:

> Operation ignored. Another operation is in progress. Please retry after it has
> finished.

Both were **dropped, not run**. Odoo.sh serialises production builds and three
merges landed inside ninety seconds. The same mechanism explains an earlier
"failure" on the BR-001 merge. No production code failure has been observed on
this project at any point today.

**Consequence.** Production is behind `main` and the gap must be read from the
platform, not from GitHub. GitHub CI being green says nothing about whether the
production upgrade ran.

**Required before further volume ships:**

1. A staging branch, rebuilt from production, as the only route to `main`.
2. Branch protection on `main` requiring up-to-date branches — the version
   collision on 6 December was possible because a branch `main` had moved past
   still merged cleanly.
3. One merge to `main` at a time, each build watched to completion. Three merges
   in ninety seconds is what caused the dropped builds.
4. A manual backup with filestore before each production release, with the backup
   id recorded. Odoo.sh takes an automatic pre-update backup; it has never been
   restore-tested.
5. A rollback decision recorded *before* each release. BR-187 added a table, so a
   code revert does not undo it — rollback means restore, which means the backup
   must be real.
6. Post-deploy smoke test per role.

---

## 5. Workstreams

The eleven workstreams in the NS-000 brief map onto the BRD sections cleanly. Ranked
by what the evidence says rather than by the brief's order:

| # | Workstream | Baseline reqs | State | Blocked by |
| --- | --- | --- | --- | --- |
| 1 | Foundation and multi-company | 7 | 1 built, 4 partial | OD-06 |
| 2 | Building acquisition and contracts | 21 | 7 built, 6 partial | OD-04 partly |
| 3 | CRM, leasing and brokerage | 19 | 2 built, 0 partial | OD-03, brokerage mandate gate |
| 4 | Tenant lifecycle | 41 | 3 built, 11 partial | OD-03, OD-08 |
| 5 | Accounting and financial management | 40 | 2 built, 6 partial | **OD-02, OD-05** |
| 6 | Treasury, cheques and recoveries | within §6 | strongest area | OD-02 |
| 7 | Maintenance, procurement, inventory | 13 | **nothing** | O1, D3 |
| 8 | Intercompany | within §4.3 | **nothing** | T2 transfer pricing |
| 9 | Documents and integrations | 4 `Int` | **nothing** | OD-07, D1, D2 |
| 10 | Reporting and command centre | 19 `Rep` + 90 RPT | 1 built, 6 partial, **0 of 90 reports** | OD-06 for visibility |
| 11 | Migration, UAT, go-live | 5 `Mig` | 1 partial | **OD-09** |

**Work that can proceed without any outstanding policy decision:** §4.1 completion
(8 not-started rows, the controlled unit import among them), the reporting
catalogue where the figures come from posted records rather than from an approval
rule, and workstream 7 — maintenance and procurement is untouched, 13 requirements,
and largely standard Odoo Maintenance and Purchase rather than custom.

**Work that only appears blocked:** several §5 and §6 rows wait on OD-06 for *who
approves*, not for *whether a gate exists*. The repository's own convention covers
this — build the mechanism, record the decision, do not invent the value — and
BR-187 is the worked example.

---

## 6. Enterprise test strategy

The constraint is structural and has no clean answer. Enterprise source may not be
vendored into a public repository, so CI cannot install `hr_payroll`,
`account_asset`, `account_followup` or `whatsapp`. Community-only CI passing is
therefore **not** evidence of Enterprise compatibility, and must never be reported
as such.

Practical position:

- Keep the soft-dependency pattern already used for `sale_subscription`: a registry
  check rather than a `depends` entry, with the feature refusing clearly when the
  module is absent. It is the only pattern that keeps CI honest and the repository
  licence-clean.
- Enterprise-dependent behaviour is tested on **Odoo.sh staging**, which is
  licensed, not in GitHub CI. This is a second reason the staging tier is a
  precondition rather than a nicety.
- Report status with the five states exactly: PASS, FAIL, **NOT RUN**, BLOCKED, NOT
  APPLICABLE. Every Odoo test in this repository is NOT RUN until CI executes it;
  there is no Odoo in the development container.
- Asset management has an OCA route (`account_asset_management`, 19.0 branch) that
  would avoid the Enterprise dependency entirely. Payroll does not — UAE WPS and
  gratuity on `hr_payroll` is Enterprise, and that needs a commercial decision
  rather than a technical one.

---

## 7. Deviations from the NS-000 brief, and why

**`NS_OPEN_DECISIONS.md` and `NS_REQUIREMENTS_RECONCILED.xlsx` were not created.**
They would duplicate `docs/decisions_required.md` and
`docs/requirement_response_matrix.md`, which exist, are CI-gated for id integrity,
and are now gated for decision-id resolution and baseline separation. A parallel
register is two structures that must agree with nothing asserting it — the defect
that has produced eight separate faults on this project, including two found today.
The existing registers were extended instead.

**The reporting register and development backlog were likewise not forked.**
`docs/report_catalogue.md` already carries RPT-001..RPT-090 under the same gate.

**The author of the NS-000 brief had the handoff, not the repository**, and said so.
Several of its asks were already answered in the tree, and its register proposal
would have introduced the project's signature defect. That is not a criticism of
the brief; it is the reason this section exists.

---

## 8. Findings, blockers and the next task

**Findings**

1. The contractual denominator had absorbed a candidate requirement. Fixed and
   gated.
2. 28 of 52 claimed rows have no requirement-to-code traceability; spot checks found
   the implementations present. Traceability gap, not a delivery gap. Gated with a
   ratchet.
3. 64% of the contractual baseline is classified custom, and nothing tests that
   classification.
4. No production build has failed today. The two red builds were dropped for
   concurrency, not failed on tests. Earlier reporting in this session said
   otherwise and was wrong.
5. Roughly a quarter of claimed rows have their evidence in configuration, which no
   repository audit can reach.

**Blockers**

- **S1** No staging tier. Nothing has ever been upgrade-tested against production
  data.
- **S1** Scope is undecided at the contractual level. Schedule 1A is blank.
- **S2** OD-02 and OD-05 block the financial spine; OD-06 blocks every role and
  approval gate; OD-09 blocks the migration schedule.
- **S2** Enterprise/CI constraint unresolved for payroll.

**Proposed next task — NS-001: standard-first re-classification of the 85
not-started `Cus` requirements.**

Why this and not development: every row wrongly classified custom is code written,
tested, maintained and supported under OPL-1 for the life of the engagement, and
85 rows is where that cost is still avoidable. The pass produces a defensible
`Std`/`Cfg`/automation/Studio/`Cus` decision per row with a stated reason, and the
rows it cannot decide without OD-06 are named rather than guessed.

It needs no environment, writes no production, and sharpens every estimate that
follows. **Recommended to run before the staging work, in parallel with the client
answering OD-02, OD-05 and OD-06.**

Awaiting approval. No further task has been started.
