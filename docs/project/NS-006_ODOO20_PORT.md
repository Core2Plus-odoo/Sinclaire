# NS-006 — The series moves from 19.0 to 20.0

Task: NS-006, port the four addons to Odoo 20.0.
Repository state: `b9f1fe2` (`main` at `ead4c6a` plus #49, #50, #51 and #52), plus this branch.
Date: 20 December 2026.
Decision: the Managing Partner chose 20.0 for the Odoo.sh project on 20 December 2026
(`DECISION_REGISTER.md`, ADR-012).

No production writes, no configuration changes and no merges to `main` were made.
**This branch must not reach `main` while the Odoo.sh project runs 19.0** — see §6.

---

## 1. Why

The system was demonstrated on an Odoo Online trial, and Odoo Online runs an
intermediate release that Odoo.sh does not accept. A trial database cannot be
moved to Odoo.sh; what it holds has to be rebuilt from this repository. 20.0 is
the major release nearest to what was demonstrated and the one a new Odoo.sh
project starts on.

## 2. Impact

Everything, in the sense that a module whose manifest says `19.0.x` is not
loadable on a 20.0 server at all. In practice five things changed between the
two series that this code depended on. They are listed in the order a real Odoo
20 reported them, because that order is also the order of how loud they were.

| # | What 20.0 changed | How it showed | What was done |
| --- | --- | --- | --- |
| 1 | `ir.model.access` and `ir.rule` no longer exist; both are `ir.access` | Install stopped at the first addon: `KeyError: 'ir.model.access'` | Three access files rewritten as `security/ir.access.csv`; fifteen record rules became `ir.access` records with no group |
| 2 | `res.bank` no longer exists | Install stopped at the registry: unknown comodel on `c2p.bank.facility.bank_id` | The facility's bank is a `res.partner`. `acc_number` is `account_number` |
| 3 | `res.partner.is_company` is computed from the Tax ID and cannot be set | Nothing stopped. Six tenant-file tests failed: a company was asked for a passport | `c2p.lease.tenant_kind`, proposed from the contact and correctable on the tenancy |
| 4 | An x2many into a model the user has no permission on reads as empty | Nothing stopped. One move-out test failed | Three controls read their evidence with `sudo()`; eight displayed figures are `compute_sudo` |
| 5 | `ir.attachment` refuses `datas` with `mimetype` | Test fixture only | The fixture passes `raw` |

### Rows 3 and 4 are the ones that matter

Neither raises anything. Both change what the system decides.

**Row 3.** BR-077 asks a company for its trade licence and an individual for a
passport, visa and Emirates ID, and the code read `tenant_id.is_company` to tell
them apart. In 19 that was a box somebody ticked. In 20 a contact is a company
only if it carries a Tax ID, and a Dubai company below the VAT threshold has
none. The tenancy now carries the answer itself. It is taken from the contact
when the tenant is chosen and does **not** follow the contact afterwards: a TRN
added to a contact next year must not rewrite a file somebody corrected.

**Row 4.** A leasing user has no accounting group, deliberately
(`c2p_security.xml`: *money handling is the one thing that should not widen by
default*). On 19, `lease.payment_ids` read as that user returned the cheques as
records they could not open. On 20 it returns nothing. Three checks read that
relation as the caller, and all three therefore passed for exactly the users
they exist to stop:

- uncovered third-party cheques at activation (BR-046);
- cheques dated after the move-out, before a case may close (BR-108);
- "this tenancy already has instruments" before a schedule is generated.

Measured, not inferred: the same probe on both servers, a user in
`group_leasing_agent`, one tenancy with one cheque.

| | Odoo 19.0 | Odoo 20.0 |
| --- | --- | --- |
| `lease.payment_ids` as the agent | 1 record | 0 records |
| a many2one to the same cheque | the record; reading a field raises `AccessError` | the same |

So the change is confined to x2many fields. A second probe walked every
relational field these modules define, for each of six roles, and listed the
ones whose target the role cannot read: `account.payment` through five fields
and `sale.order` through one, for the four roles without an accounting group.
Three of the five are x2many — `c2p.lease.payment_ids`,
`c2p.head.lease.payment_ids`, `c2p.cheque.undertaking.cheque_ids` — and those
are the three that were changed. No permission was widened.

## 3. What was implemented

- Manifests: `19.0.x.y.z` → `20.0.x.y.z`, tails unchanged.
- `security/ir.model.access.csv` → `security/ir.access.csv` in three addons (39
  rows); fifteen `ir.rule` records → `ir.access` in `c2p_security.xml`, comments
  kept.
- `c2p.bank.facility.bank_id` → `res.partner`. Sample loader and fixtures follow.
- `c2p.lease.tenant_kind`, on the form beside the tenant, editable in Draft and
  Pending Approval. The tenant file is rebuilt when it changes, as it already
  was when the tenant changed.
- `sudo()` in `c2p.lease._uncovered_third_party_cheques`,
  `c2p.lease.action_generate_expected_cheques` and
  `c2p.lease.moveout._unresolved_cheques`; `compute_sudo=True` on `pdc_count`,
  `pdc_pending`, `completion_blockers`, the three head-lease cheque figures and
  the undertaking's cheque list and count.
- `tools/validate_manifests.py` refuses the removed models by name, the old
  access file by its presence, `acc_number`, and `is_company` used as a key.
  `tools/tests/test_v20_removed.py` feeds it each line that actually broke.
- `tools/tests/test_access_rows.py` counts only rows with a group, because in
  `ir.access` a row without one grants nothing.
- CI image `odoo:19.0` → `odoo:20.0`.
- `docs/data_dictionary.md` regenerated (555 fields, one more than before).

## 4. What was verified

For the first time on this project the Odoo suites were executed before CI, on
a server stood up for the session: Odoo Community from `github.com/odoo/odoo`
and a PostgreSQL 19 from npm. It is not part of the dev container and does not
survive it. **Community only** — the `sale_subscription` paths were not
exercised, here or in CI.

| Run | Code | Result |
| --- | --- | --- |
| Baseline | `b9f1fe2` on Odoo 19.0 (`88d9e5d`) | 594 tests, 0 failed, 0 errors |
| Before any fix | this branch, manifests only, on Odoo 20.0 (`3e4390e`) | did not install |
| After rows 1–2 | this branch on Odoo 20.0 | installs; 596 tests, 7 failed, 6 errors |
| Final, fresh database, demo data | this branch on Odoo 20.0 | **600 tests, 0 failed, 0 errors** |

The four tests written for rows 3 and 4 were run against the code with the fix
taken out, and all four fail there.

Static gates, all run: `ruff check`, `ruff format --check`, the nine checkers
and `unittest discover -s tools/tests` (124 tests, 116 before) pass.

CI on the draft pull request (#53), `odoo:20.0` image: lint green; install and
test green, 600 tests, 0 failed, 0 errors - the same figure as the local run.

**NOT RUN:** any install on Odoo Enterprise 20.0; any install on Odoo.sh; any
upgrade of an existing 19.0 database.

## 5. Reconciliation

- Tests: 594 on 19.0; 600 on 20.0. Four are new (two tenant-kind, two
  cheque-control). The other two are a counting difference between the two
  runners, not tests of ours: the per-module totals are identical apart from
  `c2p_property_lease`, 555 → 559.
- Access rows: 39 before, 39 after. Record rules: 15 before, 15 restrictions
  after.
- Requirement matrix: no status changed. BR-046, BR-077 and BR-108 behave on
  20.0 as they did on 19.0, which is the whole of the claim.

## 6. Remaining decisions

1. **What happens to the 19.0 database on Odoo.sh.** This branch installs on a
   new 20.0 database. It carries **no upgrade path** for an existing 19.0 one:
   `bank_id` now points at a different table, and nothing here moves the rows.
   If that database holds anything that must be kept, it needs Odoo's upgrade
   and a migration script written against it; if it does not, the 20.0 project
   starts empty. Not decided, and not assumed.
2. **When `main` moves.** `main` is what Odoo.sh deploys. Merging this while
   the project runs 19.0 leaves production with modules it cannot load.
3. **#49–#52.** This branch is built on them. They were held for a 19.0 build
   that has not been confirmed; on a new 20.0 project that condition no longer
   means what it did.
4. **Credit Controller.** Found in passing, not changed: the role is described
   as arrears and collections and holds no accounting group, so it cannot open
   a cheque. True on 19.0 as well. Belongs with OD-06.

## 7. Next action

Hold the draft pull request (#53) until decisions 1 and 2 are made. The work after it — bringing
what was demonstrated on the trial into these modules — is planned separately
and starts from this branch.
