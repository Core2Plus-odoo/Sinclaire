# NS-021. The document hold and the second-person rule become settings

**Task.** C2P's instruction of 24 December 2026, given while walking a new
building through the acquisition stages on the production database: for now, a
step is not to be stopped because its documents are not available, and the
person who received a document is to be able to verify it. Verification itself
stays.

The reason is the stage the project is at. The client's users are not yet
working in the system and its papers are not in it, so the walk-through is one
person with nothing to attach. That person is stopped at Send to Finance by
the first three documents, and at Verify & Create Records by a rule that asks
for a second login.

**Repository status before.** `main` at `6141712`, `c2p_property_lease`
`20.0.1.47.0`, deployed.

**Impact.** `c2p_property_lease` only, `20.0.1.48.0`. Two settings on the
company, both on unless switched off, so an upgraded database behaves exactly
as it did. No migration script: the two columns are new and take their default.

**Which rung.** For the person relaxing the rule it is rung 1, a setting. The
rules themselves are code on this module's own checklist model, which was there
already; nothing new is modelled.

**Why settings and not deletions.** Both rules are the client's. BR-038 says
"contracting blocked where mandatory items incomplete"; the client's flow chart
has one department collect a document and another verify it. Taking them out
of the code to get through a walk-through would leave nothing to put back, and
no test to say it had been put back properly. So the rules stay, their tests
stay, and each can be switched per company.

**What changed**

- *Hold a Step Until Its Documents Are In* (on by default). Off: Send to
  Finance, Verify & Create Records, signing, activation, handing over keys and
  closing a move-out go through with mandatory documents outstanding. Each of
  them writes a note on its own record naming the documents that were
  outstanding and saying the hold is switched off. A step with nothing
  outstanding writes no note.
- *A Second Person Verifies Documents* (on by default). Off: the person who
  received a document may also verify, reject or set it aside. Who received and
  who verified are stamped as before, so a document one person handled reads as
  that.
- *Switching either one* is noted on the company's contact, with who did it and
  which way. A company has no history of its own, and the notes on each record
  do not say when the company stopped asking.
- Both are in Settings, Property Acquisition, Documents. They cover the owner's
  checklist and the tenant's file alike.

**What the switches do not touch.** Each of these has a test:

- Whose lane a move is: verifying is still Admin / Property Management's,
  waiving is still Senior Management's.
- A document cannot be marked Received or Verified without its copy. Passing a
  step does not receive anything: the checklist goes on saying what it lacks.
- Each switch leaves the other rule in force.
- The other closing checks on a move-out: keys, DEWA clearance, posting, refund,
  acknowledgement.
- The cheque gate on activation (BR-075), which is about cheques in hand.

And these are code the switches never read, left as they were with the tests
they had: the third-party undertaking (BR-046), the head-lease activation gate
(BR-027), and the refusals to approve one's own request on a cheque exception,
a cheque hold, an undertaking and a move-out settlement. Those last are BRD
§8.4 and were not asked for.

**Conflict with the BRD, flagged.** With the hold off, a database is not doing
what BR-038 and BR-077 require. The module's default is the BRD's; the
relaxed state is one company's configuration, at C2P's instruction, for the
period before go-live. OD-38 holds the question of when both go back on and is
marked as blocking go-live, so it cannot be forgotten by being unrecorded.

The second-person rule is not a sentence of the BRD. BR-038 asks for a
verifier and a date; that the verifier is somebody other than the collector is
read from the client's flow chart. It is switched on the same footing and sits
in the same decision.

**Known limits.**

- A document one person received and verified is not flagged anywhere except
  by its two stamps being the same name. A list of them, for whoever switches
  the rule back on, is not built.
- The note a step leaves says what was outstanding at that step. It is not
  cleared or amended when the documents arrive later; the checklist is where
  the current state is.

**Verified.** In this container against Odoo 20 Community (built from source
for the session, as `CLAUDE.md` describes):

- A database at `20.0.1.47.0` was upgraded and the whole suite run on it: 809
  tests, none failed, six skipped for want of an Enterprise app (three need
  Subscriptions, three the Accounting app). The two companies in it came out
  of the upgrade with both rules on.
- Seventeen tests are new. Eleven are the switches doing what they say; six
  are the switches not doing more than they say.
- Each rule was then broken in turn, twenty-seven ways, and the test written
  for it run: twenty-six failed as they should. The twenty-seventh wired the
  activation *button's* cheque check to the document switch and the test still
  passed, because the check on the transition beneath it refused the move. That
  is the layering `CLAUDE.md` asks for doing its job, not a gap in the test.
- The repository gates and `tools/tests` pass.

**Verified on Enterprise**, 24 December 2026: the Odoo.sh staging build, a
copy of production taken that morning, upgraded by this branch and worked by
hand through the actions a user has, under one login holding every role.

- *The upgrade.* `20.0.1.47.0` to `20.0.1.48.0` over production's data: every
  module loaded, no error. Four warnings, all the `compute_sudo` message on the
  acquisition costing fields that every build carries. The company came out
  with both rules on.
- *Both rules on.* Verifying a document the same login had received was
  refused. Verify & Create Records was refused, naming the documents. Send to
  Finance was refused, naming the one sourcing document outstanding.
- *The second-person rule switched off,* through the Settings screen's own
  save. The switch was noted on the company's contact, and Odoo's other
  settings on that screen were unchanged. The same login then verified the
  fourteen documents it had received; both stamps carry it. With the hold still
  on, Verify & Create Records went through: a building, 44 units and a draft
  head lease.
- *The hold switched off.* A second acquisition, at Building Details with one
  sourcing document outstanding, went to Finance and the note named the
  document. It was then costed, approved, offered, accepted, handed to Admin
  and turned into a building with eleven mandatory documents still Required
  and three Received: 24 units and a draft head lease, a note naming all
  fourteen, and a checklist still showing them outstanding. The handover was
  completed.
- *What stopped one person that was not a document.* The owner has to be on the
  record before the building is created, and the handover date before the
  handover is completed. Both are entries on the form.
- *A tenancy* awaiting signature, its application documents received and not
  verified, was marked signed with the hold off; the note named the seven.
- *The Settings screen* opened in a browser: a Documents block under Property
  Acquisition with the two switches and their help text.

**NOT RUN.** The automated tests, on Enterprise: a staging build runs none.
Activation, keys and closing a move-out with the hold off were not done by
hand there; they ran as tests on Community only. The GitHub checks are the
first fresh install of this version; their result is on the pull request.

**Remaining decisions.** OD-38, new: when the two rules are switched back on.

**Next action.** C2P's decision on the merge. Then, on production, the two
switches set as instructed, the date recorded against OD-38.
