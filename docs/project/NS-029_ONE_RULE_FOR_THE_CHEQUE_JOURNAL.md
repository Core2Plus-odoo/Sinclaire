# NS-029. One rule for the cheque journal

**Task.** NS-028 listed four things the handbook walk found and did not change.
C2P's instruction of 28 December 2026 was to take the first. On a tenancy,
Register PDCs opened with the PDC Journal box empty on the client's database,
and somebody chose Bank by hand on every tenancy.

The cause was two rules for one thing. The window looked for a journal coded
`PDCR` in the session's company, and for nothing else. The tenancy's own rule,
`_cheque_journal`, which puts the schedule's expected cheques on a journal
(BR-114), looks for the same journal in the tenancy's company and falls back to
a bank journal. The client's database has no PDC journal. So a tenancy's
expected cheques went on Bank, while the window that takes those same cheques
in proposed nothing.

**Repository status before.** `main` at `3e33e21`, `c2p_property_lease`
`20.0.1.54.0`, deployed.

**Impact.** `c2p_property_lease` `20.0.1.55.0`. One field of one transient
window: its default becomes a compute. No model, view or data, no change to the
schema, and no upgrade script, a window's rows not being kept.

**Which rung.** Rung 1 was looked at first. A journal coded `PDCR` is set-up,
and on a database that has one the two rules already agreed. It is not ours to
create: whether cheques are kept on a journal of their own decides where every
cheque is posted, which is journal design and waits on OD-05. It would also
have left two rules standing. So this is code on the module's own window, and
what it does is delete one of the two.

**What changed**

- `c2p.pdc.register.journal_id` is computed from the tenancy, by
  `_cheque_journal`. It is stored, editable and computed before the record is
  made, as `tenant_kind` is on the tenancy: proposed when the tenancy is set,
  and whoever takes the cheques in may choose another. Nothing writes over
  what they chose.
- The company is the tenancy's. The old default read the session's.
- A window made without a form - a script, an import - gets the journal too.
  Before, it could not be made without naming one.

**Known limits.**

- Short of a PDC journal, the rule's fallback is the first bank journal in
  Odoo's own order: sequence, then code. On a database with more than one,
  which of them cheques go on is not decided anywhere, here or before.
- The box offers the bank and cash journals of every company the user can
  see, not only the tenancy's. One company today.
- Issue Landlord Cheques proposes no journal and is left as it is. Which of
  the company's accounts a cheque is drawn on is for the person issuing it to
  say.

**Verified.** In this container against Odoo 20 Community, built from source
for the session as `CLAUDE.md` describes:

- A database at `20.0.1.54.0` was upgraded and the whole suite run on it:
  902 tests, none failed, none in error, six skipped for want of an
  Enterprise app (three need Subscriptions, three the Accounting app).
- Six tests are new. Run against `main` at `3e33e21`: three fail on an
  assertion - the box empty, the expected cheques on a journal the window does
  not propose, the other company's journal - and one stops in error, the
  journal being required and not found. Two pass on both and say so: a
  database that has a PDC journal still opens on it, and somebody choosing
  another journal keeps it.
- Each part of the new rule was then broken in turn, six ways, and the tests
  run. Five were caught: the window looking for `PDCR` alone again, any bank
  journal of the session's company, the box made read-only, the journal not
  computed before the record is made, and the rule hung on the first date as
  well as the tenancy. One was no change in behaviour: with the dependency on
  the tenancy taken out nothing differs, because a window's tenancy cannot be
  changed once it is open.
- The eleven repository gates pass.
- GitHub, on `d2bb6b9`: lint passed, and the install-and-test job passed on a
  fresh install - 904 tests, none failed, the Approvals bridge skipped as it
  always is there.

**Verified on Enterprise**, 28 December 2026: the Odoo.sh staging build, a
copy of production, under one login.

- *The fault, first.* On the old version, Register PDCs asked for as the form
  asks for it came back with no journal. The copy has no journal coded `PDCR`
  and two bank journals.
- *The upgrade.* `20.0.1.54.0` to `20.0.1.55.0`: 95 log lines in twelve
  seconds, no error, five warnings that are the `compute_sudo` notice every
  build carries.
- *After.* The same request came back with the bank journal Odoo sorts first,
  on a tenancy with no cheques and on one whose schedule already expects
  three. Those three expected cheques are on that journal. On the screen the
  window, opened from the tenancy's button, had the journal filled in. It was
  closed without registering anything.

**NOT RUN.** The automated tests, on Enterprise: a staging build runs none.
Registering cheques through the window on Enterprise, on the proposed journal
or on another: the tests do both, on Community. A second company on
Enterprise.

**Reconciliation.** The data dictionary is regenerated: one row, the box's
default now a compute. `docs/PROJECT_STATE.md` says what happens without a PDC
journal. `CLAUDE.md` counts a twelfth case of its recurring defect.

**Remaining decisions.** For the client, under OD-05: whether cheques are kept
on a journal of their own. Nothing here depends on the answer; with a PDC
journal the tenancy and the window both use it.

**Next action.** C2P's decision on the merge.
