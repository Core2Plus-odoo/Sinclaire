# NS-028. What writing the handbook found

**Task.** On 28 December 2026 C2P asked for the client's user handbook and a
walkthrough of the system. Writing them meant following each screen as the
person who uses it would, on the Odoo.sh staging build, and reading the
production database beside it. Three of the things that turned up need a change
to code, and C2P's instruction of the same day was to fix those three together.

1. **A building's to-dos never closed.** Every step of an acquisition hands the
   building to the next person with a to-do (NS-007). Nothing took the last one
   away. Read on production: eleven open on five buildings, ten of them for a
   step already taken, four of those on a building already handed over.
2. **The tenants' cheque register listed the landlords' cheques.** Property,
   Finance, Tenant Cheques opened every payment that has a cheque number. A
   cheque the company issues to a landlord has one, so those sat in the list
   under a column headed Tenant, with the tenants' buttons on their rows. And a
   cheque the schedule expects has no number until it arrives, so the
   register's own filter for those, Not Yet Handed Over, could never show one.
3. **Load Sample Portfolio was offered to every Leasing Manager**, on
   production as on a demonstration database: a hundred sample units with
   tenants, cheques and posted invoices, one click from the people entering
   real ones.

**Repository status before.** `main` at `77dd86e`, `c2p_property_lease`
`20.0.1.53.0`, `sinclaire_workspace` `20.0.1.8.3`, deployed.

**Impact.** `c2p_property_lease` `20.0.1.54.0`: one activity type; one upgrade
script, which changes one column on to-dos that are open and closes none; one
window's filter; one menu's group and one access row. No new model, field or
view. `sinclaire_workspace` `20.0.1.8.4` gains a test and nothing else. Its
version moves because the version gate counts any changed file.

**Which rung.**

- *The to-do* is Odoo's own activity (rung 2), as it was. What is new is its
  other half: the step that hands the building on now takes the earlier to-do
  off. That is code on this module's own model, on `write`, where NS-027 put
  the same thing for a tenancy's approval. Two other routes were looked at:
  - an Automation Rule on the step changing. As in NS-027, the app is not
    installed on production, and the closing would be code kept in the
    database, outside the repository and its tests;
  - keeping Odoo's general To-Do and closing every one on the building that
    code had scheduled. It would work today, while `_hand_to` is the only thing
    that schedules one there, and would close whatever the next automation
    adds. A type of its own names exactly what is closed.
- *The register* models nothing. Both fields its filter now reads were there,
  and Collections in the workspace module already read them.
- *The loader* is Odoo's own access: a menu's group and an access row. The
  refusal in the method is the part a menu cannot do.

**What changed**

- An *Acquisition To-Do* activity type, with the To-Do's own icon, so the only
  thing that differs on the screen is the name. `_hand_to` schedules it in
  place of Odoo's general To-Do: the same words, for the same person.
- `_close_the_handoffs`, called from `write` when the step changes. The to-do
  of whoever moved the building is marked done, so the history carries their
  name against the step. Anybody else's is removed, because somebody else took
  their step. It runs before the move's own hand-off is scheduled, so the one
  to-do left open is the one the move made. A write that changes no step closes
  nothing, and neither does a step written over itself.
- A to-do a person adds to a building is left alone, whatever its type. Odoo
  closes by type, and only what code scheduled.
- `migrations/20.0.1.54.0/post-migrate.py` moves the hand-offs already open
  from the general To-Do to the new type, so that each building's next move
  closes them as it closes any other. It takes open to-dos on an acquisition
  that the system scheduled and leaves one a person added. It changes the type
  in SQL, on purpose: through the ORM, changing an activity's type recomputes
  its summary, its date and its person from the type. It logs every row by id,
  with the statement that puts the old type back.
- The Cheque Register window, which Finance, Tenant Cheques opens, now lists
  what is on the register and is not a landlord's:
  `[('is_pdc', '=', True), ('head_lease_id', '=', False)]`. That is
  Collections' rule, and a test in the workspace module holds the two filters
  equal. Landlords' cheques leave the list; they are under Finance, Landlord
  Cheques, as before. Cheques the schedule expects join it. Nothing else on it
  moves, because `is_pdc` is true wherever there is a cheque number.
- Load Sample Portfolio: the menu and the window's access row are the
  Administrator's, and `load` refuses anybody else, whatever calls it. The
  group the menu had is taken off by name, because a menu's `groups` only adds
  on upgrade.

**Known limits.**

- The upgrade closes nothing. Which of a building's open to-dos is the one
  still waited on is not written anywhere, and removing one that somebody is
  waiting for is worse than leaving one that is over. So the to-dos already
  open stay until their building next moves. A building that has finished does
  not move again: the to-dos left on it stay until whoever holds them marks
  them done.
- Five steps hand the building to nobody: recording the inspection, returning
  the costing, recording the offer sent, recording the owner's acceptance, and
  re-submitting an offer. After each of them the earlier to-do is now closed
  and no new one is opened, so the building is on nobody's list until the next
  step is taken. Before this change the to-do left over stood in for that, by
  accident. Who is to be told at those steps is not decided here.
- A to-do that is removed leaves no note. The building's history shows the
  step and who took it, not whose to-do went with it.
- An Administrator can still load the sample portfolio into a database that
  holds real records. Decision N2 and `docs/DEPLOY.md` keep it to demonstration
  databases; nothing in the code asks which kind this one is.
- The register's rule and Collections' are still two filters in two modules,
  held together by a test. One licence boundary runs between them, so neither
  view can read the other's constant.

**Found by the same walk, and not changed.** For C2P's decision, one at a time:

- Register PDCs opens with no journal on a database that has no journal coded
  `PDCR`, while the tenancy's own rule, `_cheque_journal`, falls back to a bank
  journal. Two places deciding which journal a cheque goes to; the wizard can
  ask the tenancy.
- None of the leasing roles carries CRM's user right, so a Leasing Agent
  cannot open the enquiries that BRD §4.2 assigns to an agent. Which role
  opens what is OD-06, which now names this case.
- An enquiry's card does not move when its tenancy does. The stages from
  Reserved on are moved by hand.
- A building's occupancy divides by every unit on it, released or not.

**Verified.** In this container against Odoo 20 Community, built from source
for the session as `CLAUDE.md` describes:

- A database built from `main` at `20.0.1.53.0` was upgraded and the whole
  suite run on it: 896 tests, none failed, none in error, six skipped for want
  of an Enterprise app (three need Subscriptions, three the Accounting app).
  The upgrade script ran and found no hand-off open, as that database has
  none; inside a test it moved one and logged the statement that reverses it.
- Twenty tests are new; one more was changed to share a helper. Run against
  `main` at `77dd86e`, with only the activity type and the name they import
  added so that they load: thirteen fail on an assertion, four stop in error
  because the upgrade script is not there, and three pass on both. Those three
  say so in their docstrings: a reminder a person added survives, the
  Administrator still loads, a cheque in hand is still listed.
- Each new rule was then broken in turn, twenty-two ways, and the tests run.
  Eighteen were caught on the first run and two after a change:
  - counting a step written over itself as a move was not caught, because no
    test wrote one. One does now, and it fails as it should;
  - taking the superuser's exemption out of the loader's rule was not caught
    either, and that was the finding: everything that loads as the superuser is
    Odoo's own superuser account, which Odoo puts among the Administrators. The
    exemption did nothing, so it was deleted, and the mutation in its place -
    any internal user let through - was caught.

  One was no change at all: closing the to-dos just before the step is written
  instead of just after. Nothing reads them in between, and a refused write
  undoes both.
- The eleven repository gates pass; `tools/tests` is 129 tests.
- GitHub, on `6e6a6b7`: lint passed, and the install-and-test job passed on a
  fresh install - 898 tests, none failed, the Approvals bridge skipped as it
  always is there.

**Verified on Enterprise**, 28 December 2026: the Odoo.sh staging build, a
copy of production, under one login that holds every role.

- *The fault, first.* On the old version the staging copy had nine hand-offs
  open on three buildings, every one Odoo's general To-Do. Eight were for a
  step already taken, four of those on a building already handed over. Its
  Cheque Register listed 389 payments: 36 of them landlords' cheques, and none
  of the three cheques one tenancy's schedule expects. Load Sample Portfolio's
  menu and access row named the Leasing Manager.
- *The upgrade.* `20.0.1.53.0` to `20.0.1.54.0`, and the workspace to
  `20.0.1.8.4`: 99 log lines in twelve seconds, no error, five warnings that
  are the `compute_sudo` notice every build carries. The script logged nine
  hand-offs moved and the statement that reverses them, with their nine ids.
  Read back: the same nine rows, each now an Acquisition To-Do, each with the
  building, words, date, person and note it had. None closed, none added.
- *Moving a building.* A sample acquisition had its costing returned and was
  then sent to management, sent back and sent again, by the methods its
  buttons call. Returning the costing left no to-do, as that step hands to
  nobody. Sent to management: one open, for the approver, of the new type. Sent
  back: the approver's was gone, and one was open for the finance reviewer,
  who on that record is the login in use. Sent again: that one was marked
  done, under that name in the history, and one was open for the approver. The
  form showed the same: one planned activity, and the done one in the history.
  A move on another sample was refused for units with no size, and its to-do
  stayed as it was.
- *The register.* The window's filter is the new one. It lists 356: the 36
  landlords' cheques are out and the three expected ones are in. On the screen,
  Not Yet Handed Over showed those three, each with its Received button.
- *The loader.* The menu's only group is the Administrator's, and so is the
  window's access row.

**NOT RUN.** The automated tests, on Enterprise: a staging build runs none.
The loader's refusal, on Enterprise: the staging copy is used under one login,
an Administrator's, so the refusal ran as a test on Community only. What a
Leasing Manager's menu shows, for the same reason: read from the menu's groups,
not seen as one.

**Reconciliation.** BR-114 in the requirement matrix says what the register
lists and in which version. OD-06 names the enquiry case. `docs/DEPLOY.md` and
`docs/PROJECT_STATE.md` say Load Sample Portfolio is the Administrator's. The
data dictionary is unchanged, 725 fields. `CLAUDE.md` gains the eleventh case
of its recurring defect and a note on to-dos that code opens.

**Remaining decisions.** For C2P: the four findings above, and what becomes of
the to-dos already open on production for steps already taken. Removing them is
a deletion on the production database and needs C2P's word. For the client,
through OD-06: who works an enquiry.

**Next action.** C2P's decision on the merge. On production the upgrade then
moves the open hand-offs to the new type and closes none; its log carries the
statement that reverses it.
