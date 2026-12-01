# Kickoff — handing this build to a new environment

**Written 2026-12-01.** This is a pointer, not a summary. It carries only the
things a fresh environment **cannot** learn by reading the repository, and
sends you to the files for everything else. A new container starts with a clone
of `main` and nothing else: no Odoo, no connected Dropbox, no memory of how any
of this was decided.

**The repository is not the whole record.** The governance record — the
agreement, the scope schedules, **the BRD itself**, the delivery plan, the
client's own process documents — lives in the C2P Dropbox, not here, and it
cannot live here because this repository is public. §"The Dropbox record" is
the map.

If this file and `docs/PROJECT_STATE.md` ever disagree, PROJECT_STATE.md wins
and this file is stale — delete the stale half rather than reconciling it.

---

## Read, in this order

1. **`docs/PROJECT_STATE.md`** — where the build stands. The resume point.
2. **`CLAUDE.md`** — how to work here. Non-negotiable; every line is a defect
   that already cost time.
3. **`docs/project/AUDIT_WAVE0.md`** — the repository audited against C2P's
   ERP delivery standard: risks R1–R7, gates A–E, decisions D1–D8.
4. **`docs/requirement_response_matrix.md`** — the requirement register,
   `BR-001`…`BR-186`. It is the working catalogue, **not** the contractual
   statement of scope. That distinction matters right now; §"The Dropbox
   record" says where to check it.

## Four things that are not in those files

### 1. Check whether PR #28 merged before you trust the resume point

As of writing, [#28](https://github.com/Core2Plus-odoo/Sinclaire/pull/28) is
**open, green and clean**, and it is the PR that rewrites
`docs/PROJECT_STATE.md`. Until it merges, the copy on `main` is dated
**2026-11-18** and is nine PRs out of date.

So: `git log -1 --format=%cd -- docs/PROJECT_STATE.md`. If that date is in
November, you are reading the stale one — take the version from #28's branch
`claude/intelligent-franklin-j9gtkn` instead.

### 2. PR #27 is not yours, is red, and is version-collided

[#27](https://github.com/Core2Plus-odoo/Sinclaire/pull/27)
(`claude/intelligent-rubin-oiwzeb`, "Hardening") has **two failing Odoo
tests**, both in code it touches, and it sets `c2p_property_lease
19.0.1.16.0` — a version `main` already holds since #24 merged. It needs
`19.0.1.17.0` **with its migration directory renamed to match**.

PROJECT_STATE.md §3 has both failures diagnosed. Do not merge it red, and do
not push to it without being asked — it is another session's live branch.

### 3. Scope is undecided, and it gates the roadmap

**D1** in `docs/project/DECISION_REGISTER.md`: is this the property vertical
under the BRD, or the broader ERP that a later client directive describes?
Unanswered. Do not sequence a roadmap against either reading until the client
answers — say so rather than picking one.

### 4. This container has no Odoo, and that shapes how you report

The nine checks in `CLAUDE.md` are **all static**. Nothing local loads a view,
instantiates a model or runs against the ORM, so **CI is the first execution
of any Odoo test you write** — four commits passed the local gate and were
rejected by CI for exactly that reason (audit risk **R5**).

Report Odoo tests as `NOT RUN`. It is the honest answer here, and
PROJECT_STATE.md §7 explains what to do instead: when you find a failure class
the static checks could have caught, add the checker.

## The Dropbox record

Ask the operator to connect the Dropbox that holds **`/Sinclair`**, and read
its **`00 README.md`** first — it is the index, it is maintained, and it
supersedes anything in this file.

| Folder | Holds |
| --- | --- |
| `01 Client documents` | The client's own documents — **above all the BRD** — and the process documents (building finalization, tenant onboarding and move-out swimlanes) |
| `02 Commercial` | Proposals and quotations. Not needed for engineering |
| `03 Contract` | The agreement, the contract register, the scope schedules |
| `04 Scope` | Scope-schedule work, the Phase Zero gap analysis, the requirement register |
| `05 Delivery` | Delivery plan, status reports, UAT, training, go-live |
| `06 Technical` | Module packs, data-migration templates, environment notes |
| `07 Meetings` | Agendas, notes, decisions |
| `99 Archive` | Superseded documents, kept for the trail |

### Read `04 Scope/implementation_gap_analysis.md` before planning anything

It is the Phase Zero audit, and it carries the contractual findings that bear
on how the work is sequenced — including **what `D1` actually is**.
`docs/project/DECISION_REGISTER.md` records D1 as "scope undecided"; the gap
analysis is the reason, and it has a recommendation about what must happen
before any implementation batch begins. It also has findings on the layer-2
licence boundary that `CLAUDE.md` makes a hard rule, seen from the contract
side — which is why that rule is not a style preference.

Those findings are not yours to resolve. Read them, work within them, and
raise them rather than designing around them.

**Mind its date.** It audits commit `7c2ae8c` as at **14 November 2026** —
three addons, six persistent models. `main` has since gained
`sinclaire_workspace`, the tenancy event register, the lease reports and the
multi-company record rules, so its *findings* stand while its *counts* are
stale. Re-derive numbers with the checkers; do not quote its as current.

### Fourteen requirements are contractually excluded

HR and payroll, at the client's request: **BR-059, BR-062–BR-067, BR-119,
BR-143–BR-148**. All are not started, so nothing is lost by leaving them — but
nothing in this repository would stop you building them. Confirm the list
against `04 Scope` before starting anything in that area. It is a place where
the matrix and the contract can drift with no checker watching, which is this
codebase's recurring defect wearing a contract for a disguise.

### The BRD may not be uploaded yet

That Dropbox connector writes plain text, and the BRD is a `.docx`, so
`01 Client documents` may hold only transcriptions of it. If you need the BRD's
exact wording, **ask for it.** Do not reconstruct a requirement from the matrix
and present it as the BRD's wording — `CLAUDE.md` says the BRD wins where the
two disagree, and that rule is worthless if what you are quoting is a
paraphrase of the matrix.

## Environment notes

- **Develop on `claude/intelligent-franklin-j9gtkn`.** Push nowhere else
  without being asked.
- **GitHub: `gh api` only.** The GitHub MCP server is retired here, and `gh`
  porcelain (`gh pr`, `gh issue`, `gh repo view`) and GraphQL are refused.
  CI status is `gh api repos/{owner}/{repo}/commits/{sha}/check-runs`.
- Run the nine-check gate from `CLAUDE.md` before every push. It is fast and
  it is the only thing standing between you and a red CI run.
- **Nothing from the Dropbox record gets committed here.** No client contact
  names, licence or trade-licence numbers, TRN, bank details, signature dates,
  charges, contract or schedule status, or tenant data. The Dropbox index
  states this rule itself, and `CLAUDE.md` hard rule 1 and BRD §9.2.4 say the
  same from this side. Cite a document by folder and filename; never paste its
  contents in, and never summarise its commercial or contractual status here.

## The one thing to internalise

This codebase's recurring defect is **two structures that must agree about a
set of values, with nothing asserting that they do** — seven instances so far,
listed in PROJECT_STATE.md §7. One of them was fixed on a branch and still
reached `main` from a different direction.

So the fix is never "delete the copy". It is **delete the copy and add the test
that fails if one comes back.** Derive, don't type.
