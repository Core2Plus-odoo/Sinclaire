# NS-024. A cheque schedule is written once, and an enquiry leads to its tenancy

**Task.** Three things found on 24 December 2026 while C2P walked the system
through with the client, and fixed the same day.

1. **Both cheque wizards wrote a second schedule.** Register PDCs, opened again
   on a tenancy whose four cheques were in, offered all four again dated a day
   later, and the tenancy held eight. Issue Landlord Cheques, opened again on a
   head lease, offered the same four dates, and the bills - which add up the
   cheques falling on one date - would have been raised at twice the rent.
   Neither wizard looked at what the record already held.
2. **Create Tenancy was not on a new enquiry.** The button waited for a unit,
   and the Unit box sat in a group of its own below the notebook, so nothing on
   the form said a unit would bring the button.
3. **The pipeline read New, Qualified, Proposition, Won.** BR-033's eleven
   stages had never been set up. They were set by hand on the client's database
   that afternoon, on C2P's word, and are now in the module.

**Standard first.** The stages are rung 1: Odoo's own `crm.stage` records, set
up and nothing more. The enquiry form and the Enquiries menu are rung 4: one
inherited view on the standard form, and a menu item that opens Odoo's own
pipeline. The cheque rule is inside what is already ours (rung 5, the custody of
a cheque): a refusal added to two wizards that exist, with no new model and no
stored field.

**Repository status before.** `main` at `a0d9233`, `c2p_property_lease`
`20.0.1.49.0`, deployed.

**Impact.** `c2p_property_lease` only, `20.0.1.50.0`. No stored field and no
change of schema. One system parameter, written once. On upgrade the stages are
set up where they are missing; on a database where they exist by name they are
found and left alone.

**The upgrade corrects no data.** A tenancy or head lease that already holds two
schedules keeps both until somebody withdraws one. The duplicates made on the
client's database are a clean-up for C2P to approve, not something an upgrade
should decide.

## What was implemented

**The cheque rule** (`models/cheque_schedule.py`, BR-113). Two refusals, both
derived from the agreement's own terms:

- a cheque for an instalment that already has one. Instalments are a known
  distance apart, so a date within half that distance of a standing cheque is
  the same instalment written again. That catches a second run whether it
  starts on the same day or the day after;
- more instalments than the term has: cheques a year, times the years of the
  term, part of a year counting as one.

Each wizard now offers only the lines no cheque stands for, says so on the form
when some are already in, and checks again when it writes, because lines can be
typed and the record can change while the window is open.

Each model says for itself which cheques still stand, in one place that its
billing reads too: on a tenancy a cancelled or replaced cheque does not, on a
head lease a cancelled cheque and the one given for a bounced cheque do not.

**The enquiry.** Create Tenancy shows on every opportunity without a tenancy;
pressed without a unit it asks for one, as it already did. The Unit is with the
contact at the top of the form. Property, Operations, Enquiries opens the
pipeline for anyone who may open enquiries.

**The stages.** `crm.stage._c2p_set_up_leasing_stages`, called from a data
file. It finds each of the eleven by name before making anything, renames the
four stages Odoo ships rather than leaving them beside ours, and runs once for
each database. After that the pipeline is the client's to change, and an upgrade
does not undo it.

## What is refused, and what is not

Refused, in either wizard: a line for an instalment that has a cheque, and
lines that would take the record past the instalments its term has.

Not refused, on purpose:

- **Amounts.** Whether VAT sits inside the rent figure is open (OD-33, OD-37),
  so a total above the rent is not evidence of a second schedule.
- **Two cheques for one date written together.** One instalment paid in two
  parts.
- **A cheque added on its own from the record's cheque list.** That is how a
  replacement, or the second part of an instalment, comes in. It is one
  deliberate act and is not checked against the schedule.
- **A date after the agreement ends.** The rule counts instalments; it does not
  judge a date against the term. A first schedule started late can still run
  past the end of a tenancy, as it could before.

## Verified

In this container, against Odoo 20 **Community** built from source, on a
database upgraded from `20.0.1.49.0`:

- The four modules' tests, 833 in all, pass: none failed, none errored, and
  six were skipped where they need an Enterprise app (Subscriptions, deferred
  expenses). Twenty-one are new.
- The new and changed tests were run against the code as it was on `main`:
  every one that names a defect fails there, by assertion - the second window
  offers the whole schedule, no refusal is raised, the button waits for the
  unit. The tests of what must still go through pass on both.
- The stage tests were run against a set-up that only ever creates: six of
  seven fail, on the duplicated and un-renamed stages.
- Upgrading a database that had Odoo's four shipped stages left exactly the
  eleven, in order, under the same ids the client's database has from the
  set-up by hand.
- The first run of the upgrade failed, which is why CLAUDE.md has a new line:
  `ir.config_parameter` has no `get_param` in Odoo 20. `validate_manifests.py`
  now refuses it by name.
- The eleven pre-push gates pass.

**Verified on Enterprise**, 24 December 2026, on the Odoo.sh staging build:

- The upgrade to `20.0.1.50.0` loaded without error. Its only warnings are the
  four standing `compute_sudo` notices.
- A database that had Odoo's four stages came out with the eleven, in order,
  under the same ids as the database where they were set by hand.
- On a head lease of 39 months, Issue Landlord Cheques offered four lines and
  issued them; opened again it offered none and said why on the form; the same
  four lines typed in were refused; started a year on, a few days early, it
  offered the second year.
- Register PDCs offered nothing on a tenancy with its cheques in, and the whole
  schedule on one with none.
- The enquiry form is served with Create Tenancy on every opportunity without a
  tenancy and the Unit in the contact group, and Property, Operations has
  Enquiries.

## Reconciliation

| Requirement | Before | After |
| --- | --- | --- |
| BR-033 eleven CRM stages | Not started | Built |
| BR-113 cheque schedules from lease or head lease | Built, no test naming it | Built, and off the known-gap list |

Baseline counts: Built 21 to 22, Not started 125 to 124.

## Remaining decisions

- **OD-39, new:** whether an enquiry is won at Moved In, as set up, or at
  Contract Signed. A tick on the stage; no development either way.
- **For C2P:** the clean-up of the duplicate cheques on the client's database.

## Next action

C2P's decision on the merge.
