# NS-037 — activating a tenancy notifies the Ejari officer

**Task.** The client asked: on tenancy activation, leave the person who registers
tenancies on Ejari a to-do to obtain the Ejari number and enter it.

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.63.0.
Layer 2.

**Standard-first rung.** Rung 2 — Odoo's own activities (a to-do of a dedicated
type), plus rung 5 for the one setting that holds who gets it. No new model. The
same shape as the tenancy approval (NS-027) and the acquisition hand-offs
(NS-007/028): a type of its own so the to-do can be found and closed without
touching any other activity on the tenancy.

**Implemented.**

- `data/mail_activity_type_data.xml`: `mail_activity_ejari_registration`, a
  mail.activity.type on `c2p.lease`, due in 3 days.
- `res_company.py`: `c2p_ejari_officer_id` (res.users) on the company, and the
  `res.config.settings` mirror — a name does not belong in code and the person
  changes, so the company holds it. Settings page gains a "Leasing" block.
- `lease.py`: on the write that moves a tenancy to Active,
  `_schedule_ejari_registration` leaves the officer a to-do — once (a
  re-activation does not stack a second), and only while there is no Ejari
  number yet (a migrated, already-registered tenancy needs none). On the write
  that fills `ejari_no`, `_close_ejari_registration` closes it (marked done for
  whoever entered it if it was theirs, removed otherwise). Both on the write,
  like the gates and hand-offs above, so every route into Active and every way
  the number is filled passes through them.

**Verified.** Local Odoo 20 Community from source.

- `test_ejari_notification.py` (5 tests): activation leaves the officer the
  to-do; entering the number closes it; no officer set → no to-do (which is also
  why the rest of the suite is unaffected — the default company has no officer);
  a tenancy activated with its number already in gets none; a second activation
  does not stack a second.
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline: see the
  PR — the activity type and the settings view load on upgrade.
- The eleven gates pass.
- Enterprise staging: `Dec23` — the to-do on the officer's activity list needs a
  signed-in session to look at, so that is NOT RUN.

**Reconciliation.** No existing figure changed, and no existing behaviour changes
until a company names an Ejari officer — the default is none.

**Remaining decisions.** The officer is a single company setting; a per-building
or per-area officer, or a group rather than one person, is an owner call. The
to-do fires on any activation without a number, the loaded/migration path
included; if bulk loading already-registered tenancies without their number
should stay silent, set `ejari_no` on load (the sample loader can).

**To show it on the demo.** Settings → Property Acquisition → Leasing → set the
Ejari Officer to the right user (Manasi), then activate a tenancy — the to-do
appears on that user's activities.

**Next action.** Push, PR, stage on `Dec23`, present the merge card.
