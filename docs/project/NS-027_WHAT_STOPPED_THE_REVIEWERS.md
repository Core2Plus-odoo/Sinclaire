# NS-027. What stopped the first reviewers

**Task.** The client's reviewers began using the production database on
25 December 2026. Read back the next day from its records and its log, three
things had stopped them, and C2P's instruction of 26 December was to fix those
three.

1. **A tenancy sent for approval told nobody.** Submit for Approval moved the
   state to Pending Approval and did nothing else. No activity was scheduled
   and nobody followed the record, so its two history notes reached no one. The
   first tenancy the client sent waited more than a day, while two of the
   people who could approve it were signed in and were shown nothing.
2. **A document could not be ticked without its file.** NS-021 made the hold
   and the second-person rule switchable for the period before the client's
   papers are in the system, and left the copy alone on purpose. The first
   reviewer ticked a document with nothing to attach, was refused, and went no
   further with the checklist.
3. **A refusal pointed at the wrong box.** Start Site Inspection asked for "who
   we are speaking to". The form has a box labelled *Speaking To*, filled by
   default; the empty one was *Agent / Owner Name*.

**Repository status before.** `main` at `ad71ec5`, `c2p_property_lease`
`20.0.1.52.0`, deployed.

**Impact.** `c2p_property_lease` only, `20.0.1.53.0`. One new column on the
company, which takes its default, on. One activity type. One upgrade script,
which adds to-dos and changes no existing row. No new model, view or access
row.

**Which rung.**

- *The to-do* is Odoo's own activity (rung 2), scheduled from the transition
  in this module's model, as `_hand_to` already does on an acquisition. It is
  one activity for each approver, which is how Odoo's Approvals app tells
  several approvers. Three other routes were looked at:
  - an Automation Rule. Its Create Activity action addresses one user, a user
    field on the record or, new in 20, a role - not the members of a security
    group. Reaching the two groups that way needs code inside the rule, kept in
    the database outside the repository and its tests, and closing the to-do
    when the decision is taken needs more of it. Automation Rules are also an
    app the production database does not have installed;
  - Odoo 20's role on an activity (`res.role`), with or without a rule. A role
    is a second list of people beside the two security groups that authorise
    the approval, with nothing making them agree - this codebase's recurring
    defect - and an activity given to a role and to no user notifies nobody;
  - the Approvals app, where NS-025 took the three cheque decisions. It is not
    installed on production until the client has named its approvers (OD-40).
    The tenancy approval can follow the same way, and the to-do would go with
    it.
- *The switch* is rung 1 for whoever relaxes it, a setting. The rule is code on
  this module's own checklist, which was there already.
- *The refusal* models nothing. It reads the labels the fields already have.

**What changed**

- `APPROVER_GROUPS`, one tuple naming BR-072's two roles. `action_approve`
  refuses by it and the to-do is addressed by it, so the people told cannot
  drift from the people allowed.
- A *Tenancy Approval* activity type, summary *Waiting for your approval*.
  Sending a tenancy schedules one for every Leasing Director and Leasing
  Manager who can open it, with the unit, the tenant and the rent in the note.
  It is in each one's activity menu and Odoo notifies them as it does for any
  activity. When the tenancy leaves Pending Approval the to-do of whoever moved
  it is marked done and the rest are removed. Both halves hang on `write`,
  where every route in and out passes, for the reason the gates do.
- "Can open it" is the record rules' answer, asked as each approver in that
  approver's own companies. Asked in the sender's session it raised, and would
  have stopped anybody sending a tenancy once a manager of another company
  existed. That was found by reading the code before it shipped; a test now
  sends from a session.
- `migrations/20.0.1.53.0/post-migrate.py` gives each tenancy already waiting
  the to-dos it would have had. It calls the model's own method, which tells
  only approvers not yet told, so a second run adds nothing. It sends no
  notification: an upgrade is not the moment to write to several people about
  work that is days old. It logs every row it adds by id, with what removes
  them.
- *A Document Is Received With Its Copy*, a third document control beside the
  two from NS-021: on by default, in Settings, Property Acquisition, Documents,
  and covering the owner's checklist and the tenant's file alike. Off, a
  document can be marked Received or Verified with nothing attached, and its
  own history says "Marked Received with no copy attached". Switching it is
  noted on the company's contact, because it is in `DOCUMENT_CONTROLS` and the
  write that records a switch reads that tuple.
- `INSPECTION_NEEDS`, the three things a lead needs before a site inspection.
  The refusal now reads "Fill in first: Agent / Owner Name; Phone or Email;
  Area / Location", each label read from its field, and names only what is
  empty. *Area / Location* moved from the form to the field, so the form, the
  list and the refusal have one label between them.

**What the copy switch does not touch.** Each of these has a test, and each
test was seen to fail with its own rule taken out:

- whose lane a move is: verifying is still Admin / Property Management's, and
  a waiver is still Senior Management's and still needs its reason;
- the second-person rule: whoever received a document still cannot verify it;
- the hold: a step is still refused while its documents are outstanding;
- the order: a document nobody received still cannot be verified.

**Conflict with the BRD, flagged.** With the copy off, a document reads
Received with nothing on file. BR-038 as catalogued asks for a checklist with a
verifier and a date and does not say in words that Received needs the copy, so
this is recorded with the second-person rule in OD-38, which now holds all
three rules and still blocks go-live. If the BRD's own section says more than
its row, the BRD wins.

**Known limits.**

- Who is told is settled when the tenancy is sent. Somebody given the role
  afterwards is not told about tenancies already waiting, and somebody who
  loses it keeps the to-do until the tenancy is decided.
- A sender who is also an approver is told as well. Nothing in BR-072 says a
  sender may not approve their own tenancy, and nothing here decides it.
- Each approver becomes a follower of the tenancy, which is what Odoo does for
  anyone given an activity on a record.
- The to-do does not say why approval is needed. Which departures from
  standard terms need it is BR-036 and OD-06, and is not built.
- An approver can approve or cancel. Sending a tenancy back to the agent,
  which the status matrix lists, is not built and is not part of this task.
- The to-dos the upgrade adds show OdooBot as the person who assigned them.
- A document marked while the copy is off stays Received or Verified when it
  is switched back on. Its history says it has no copy; a list of them, for
  whoever switches the rule back on, is not built. NS-021 has the same limit.

**Verified.** In this container against Odoo 20 Community, built from source
for the session as `CLAUDE.md` describes:

- A copy of a database at `20.0.1.50.0` was upgraded and the whole suite run
  on it: 876 tests, none failed, none in error, six skipped for want of an
  Enterprise app (three need Subscriptions, three the Accounting app). The
  upgrade script ran and found no tenancy waiting.
- Twenty-seven tests are new or changed; one more was only renamed. Run
  against `main` at `ad71ec5`, with only the two names they import and the
  activity type added so that they load: eleven fail on an assertion, thirteen
  stop in error because the switch, the method or the script is not there, and
  three pass on both. Those three say so in their docstrings and say why they
  are there.
- Each new rule was then broken in turn, twenty-four ways, and the test written
  for it run. Twenty-two were caught on the first run. One was not: with the
  check on whose lane verifying is taken out, its test still passed, because
  the second-person rule refused the same act first. The fixture now leaves
  that check as the only thing that can refuse, and the test fails as it
  should. And one mutation was no change at all - telling only the Leasing
  Manager group still tells a Leasing Director, whose group implies it - so it
  was replaced by its mirror, which was caught.
- The eleven repository gates pass; `tools/tests` is 129 tests.
- GitHub, on `c9b21b5`: lint passed, and the install-and-test job passed on a
  fresh install - 878 tests, none failed, the Approvals bridge skipped as it
  always is there.

**Verified on Enterprise**, 26 December 2026: the Odoo.sh staging build, a
copy of production, under one login that holds every role.

- *The fault, first.* On the old version a draft tenancy was sent for
  approval: Pending Approval, no activity.
- *The upgrade.* `20.0.1.52.0` to `20.0.1.53.0`, 99 log lines, no error, five
  warnings that are the `compute_sudo` notice every build carries. The script
  logged one tenancy waiting, four to-dos added and their four ids, in 0.14
  seconds. Read back: one to-do for each of the four people holding the roles,
  no notification created, nothing added to the tenancy's history. The company
  came out with the new rule on and its other two as it had left them.
- *Sending, on the new version.* A second tenancy sent: four to-dos, and three
  notifications, one for each approver who was not the sender. Sent again from
  the form's own button in a browser, on the final commit: the same four, on
  the screen under Planned Activities and in the activity menu.
- *Deciding.* One tenancy approved: Offered, the approver's to-do done and in
  the history, the other three gone. The other cancelled by an approver: the
  same.
- *The copy.* With the rule on, marking a document Received with nothing
  attached was refused. It was switched off through the Settings screen's own
  save; the switch was noted on the company's contact. The same document was
  then received and verified, and its history carries both "no copy attached"
  notes. On a tenancy, the Received button on a tenant's document did the same
  from the form.
- *The refusal.* A lead with only a building name, Start Site Inspection
  pressed on the form: "Fill in first: Agent / Owner Name; Phone or Email;
  Area / Location", over a form showing those three labels. With a name and an
  email filled it asked for Area / Location alone.
- *The Settings screen* opened in a browser: three switches under Documents,
  each with its help text.

**NOT RUN.** The automated tests, on Enterprise: a staging build runs none. A
manager of a second company, on Enterprise: the staging copy has one company,
so that path ran as a test on Community only. The "assigned to you" email, for
an approver who takes notifications by email: staging sends no mail.

**Reconciliation.** BR-072 and BR-038 in the requirement matrix say what was
added and in which version. OD-38 holds the third rule. The data dictionary is
regenerated, 725 fields. `CLAUDE.md` gains three notes: the session's companies
under `with_user`, the third switch, and proving a guard by taking its rule
out.

**Remaining decisions.** OD-38, now three rules: when they go back on. OD-06 is
unchanged: what needs approval and up to what. Whether the tenancy approval
moves into Approvals with the cheque decisions waits on OD-40.

**Next action.** C2P's decision on the merge. On production the upgrade then
gives the tenancies already waiting their to-dos, without notifying. The new
switch stays on until C2P says otherwise; switching it off for the review
period is a setting on production, and the date goes against OD-38.
