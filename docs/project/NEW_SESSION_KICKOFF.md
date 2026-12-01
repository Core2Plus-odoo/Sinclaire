# Kickoff — handing this build to a new session

**Written 2026-12-01.** This is a pointer, not a summary. It carries only the
things a new session **cannot** learn by reading the repository, and sends you
to the files for everything else.

If this file and `docs/PROJECT_STATE.md` ever disagree, PROJECT_STATE.md wins
and this file is stale — delete the stale half rather than reconciling it.

---

## Read, in this order

1. **`docs/PROJECT_STATE.md`** — where the build stands. The resume point.
2. **`CLAUDE.md`** — how to work here. Non-negotiable; every line is a defect
   that already cost time.
3. **`docs/project/AUDIT_WAVE0.md`** — the repository audited against C2P's
   ERP delivery standard: risks R1–R7, gates A–E, decisions D1–D8.
4. **`docs/requirement_response_matrix.md`** — the contract, `BR-001`…`BR-186`.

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

## Environment notes

- **Develop on `claude/intelligent-franklin-j9gtkn`.** Push nowhere else
  without being asked.
- **GitHub: `gh api` only.** The GitHub MCP server is retired here, and `gh`
  porcelain (`gh pr`, `gh issue`, `gh repo view`) and GraphQL are refused.
  CI status is `gh api repos/{owner}/{repo}/commits/{sha}/check-runs`.
- Run the nine-check gate from `CLAUDE.md` before every push. It is fast and
  it is the only thing standing between you and a red CI run.

## The one thing to internalise

This codebase's recurring defect is **two structures that must agree about a
set of values, with nothing asserting that they do** — seven instances so far,
listed in PROJECT_STATE.md §7. One of them was fixed on a branch and still
reached `main` from a different direction.

So the fix is never "delete the copy". It is **delete the copy and add the test
that fails if one comes back.** Derive, don't type.
