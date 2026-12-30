# NS-030. A clear message when the plot is already a building

**Task.** On 30 December 2026, during a live review, a reviewer pressed Verify &
Create Records on a building acquisition and was stopped by "The operation
cannot be completed: The building code must be unique." The record was a second lead
for a plot that already belonged to a building; the first lead for that plot had
been converted and handed over. The building code is derived from the plot, so the second would
have made a second building with the same code, and the uniqueness rule
correctly refused it. The rule was right; the message told the reviewer nothing
- not which building held the code, not that this looked like a duplicate, and
it arrived as a raw database error at the foot of a long verify-and-create.

**Repository status before.** `main` at `a9cca68`, `c2p_property_lease`
`20.0.1.55.0`, deployed.

**Impact.** `c2p_property_lease` `20.0.1.56.0`. Two methods on
`c2p.property.opportunity`: the code derivation moved into one place, and a
check before the building is created. No model, field, view or data; no schema
change and no upgrade script.

**Which rung.** Rung 4, code on the module's own model. There is nothing
standard to configure here: the clash is between two of our own records
(`c2p.building`), and the message is ours to write. `c2p.building`'s
`UNIQUE (code, company_id)` constraint stays exactly as it was - this does not
replace it, it speaks before it.

**What changed**

- `_building_code()` - the building's short code (the unit-number prefix),
  derived from the plot number, or the name when there is no plot: the first
  eight characters, upper-cased, spaces removed. The create at conversion read
  that expression inline; now it and the new check both call this method, so
  the two cannot read the plot differently. The code is unique per company, and
  two derivations of a unique key are the recurring defect (CLAUDE.md).
- A check at the top of the per-record loop in `action_convert`, before the
  building is created: search for a building in the company whose code is the
  one this lead would take, and if there is one, raise a `UserError` naming it -
  "Plot <plot> already belongs to the building '<name>' (code <code>). If this
  is the same building, withdraw this lead instead of creating it again; if it
  is a different building, give it its own plot number before converting." Nothing is created before the clash is caught.

**Known limits.**

- The code is the first eight characters of the plot, so two genuinely
  different buildings whose plots agree for eight characters are the same code
  and the check refuses the second. That is the quieter case the same message
  covers; the user is told to give the second its own plot number. Widening the
  code to the whole plot is a larger change (the code is also the unit-number
  prefix) and is not made here.
- The check is a clearer message in front of the constraint, not a lock: two
  conversions of two leads for the same plot in the very same instant could
  both pass the search and one hit the constraint. The database constraint
  stays the backstop for that race, with its own message.
- It does not stop two *leads* sharing a plot from being entered and carried to
  the point of conversion; it stops the second from becoming a building. Warning
  earlier, when the plot is typed, is a further step, not taken here.

**Verified.** In this container against Odoo 20 Community, built from source for
the session as `CLAUDE.md` describes:

- A database at `20.0.1.55.0` was upgraded and the whole suite run on it:
  906 tests, none failed, none in error, six skipped for want of an Enterprise
  app (three need Subscriptions, three the Accounting app).
- Three tests are new, on the convert path driven through the BDM workflow
  harness. Run against `main` at `a9cca68`: all three error - two because
  `_building_code()` is not there, and the clash tests because the old code
  reaches the bare database violation a step lower. None passes on the old
  behaviour.
- Each part of the new code was broken in turn and the tests run: removing the
  check, forcing the clash to read empty, and dropping the truncation from the
  derivation were each caught. The search was first written with `sudo()`;
  removing it broke no test, because the user who converts (Senior Management)
  can already read the company's buildings, so the search finds the clash
  without it. A test that passes with its rule removed is the thing CLAUDE.md
  forbids, so the `sudo()` and the test that claimed to need it were both taken
  out; the plain search is what the remaining tests prove.
- The eleven repository gates pass.
- GitHub, on `0a1dc35`: lint passed, and the install-and-test job passed on a
  fresh install - 907 tests, none failed, the Approvals bridge skipped as it
  always is there.

**Verified on Enterprise**, 30 December 2026: the Odoo.sh staging build, a copy
of production. Upgrade to `20.0.1.56.0` without error. A lead in With Admin had
its plot pointed for a moment at a code an existing building already holds
(`DEMO-002`) and was converted: it was refused with

    Plot DEMO-002 already belongs to the building 'Demo - Creek View Residence'
    (code DEMO-002). If this is the same building, withdraw this lead instead of
    creating it again; if it is a different building, give it its own plot
    number before converting.

- the building named, no building created, the lead left in With Admin, and the
plot put straight back.

**NOT RUN.** The automated tests on Enterprise: an Odoo.sh build runs none.

**Reconciliation.** BR-016 ("duplicate codes blocked") in the requirement
matrix notes the clearer conversion message. The data dictionary is unchanged
(no field added). `docs/PROJECT_STATE.md` is unchanged.

**Remaining decisions.** None new. Whether the code should be the whole plot
rather than its first eight characters, and whether to warn when two leads
share a plot before conversion, are noted above as not taken.

**Next action.** C2P's decision on the merge.
