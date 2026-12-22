# NS-007 — The acquisition record follows the BDM's workflow

Task: NS-007, bring the Business Development Manager's workflow into
`c2p.property.opportunity`.
Repository state: `port-20.0` at `afb3d69` (NS-006, draft #53), plus this branch.
Date: 22 December 2026.
Source: the client's two-page "BDM Workflow", received 22 December 2026, with
the note "Also add snag list" written beside Building Handover.
Direction: the Managing Partner, 22 December 2026 — keep the steps the workflow
leaves out, inside its stages; build it for Odoo.sh.

No production writes, no configuration changes and no merges to `main` were made.

---

## 1. Two client documents, one record

The client has now described an acquisition twice.

| | Building Finalization flow chart (25 November) | BDM workflow (22 December) |
| --- | --- | --- |
| Shape | Five lanes: who has it | Seven boxes and an end: where it is |
| Has | Finance review, management approval, the offer and its negotiation, Admin verification | Site inspection, building details, the unit list, the handover and its snag list |
| Lacks | Inspection, inventory, handover | Finance, the offer to the owner, Admin |

Neither replaces the other and the record keeps both. `stage` is the BDM's box
and is what the pipeline and the status bar show; `state` is the step inside
it, which is where the flow chart's hand-offs still happen. One table in
`property_opportunity.py` (`OPPORTUNITY_STATE_TABLE`) says which step belongs
to which box, and both selections are read off it.

The workflow numbers its boxes 1 to 4, then 6, 6 and 7. The Managing Partner
confirmed on 22 December that no page is missing: eight in all.

## 2. Impact

- `c2p.property.opportunity`: three new steps (`inspection`, `details`,
  `handover`), `converted` replaced by `handover` and `handed_over`, a derived
  `stage`, and the fields each box names.
- Two new models: `c2p.property.opportunity.unit` (the unit list) and
  `c2p.handover.snag` (the snag list).
- Conversion now creates the building's **units** from the list. It created
  the building and the draft head lease only; the flow chart's own words are
  "create property and unit records".
- The hand-off to Finance moves from the first step to the third, behind the
  inspection and the unit list.
- A database upgraded from an earlier version: `pre-migrate.py` moves
  `converted` to `handed_over` and logs the statement that reverses it.

## 3. What was implemented

**Stage 1, New Building Lead.** Agent or owner name, role, phone, email, with
the building name and area that were already there. A site inspection cannot
start until there is a name, a phone number or an email, and an area.

**Stage 2, Site Inspection.** Date, inspected by, remarks, photographs and
videos, status. It moves on only when it has happened, somebody is named and
the status is Suitable; Not Suitable can only be declined.

**Stage 3, Building Details & Inventory.** Furnished or unfurnished, gym,
pool, parking, and the unit list with sizes. The list must reconcile with the
stated apartment and shop counts before Finance is asked to cost it — the
reconciliation BR-016 does on a building, one stage before the money is
committed instead of one stage after.

**Stage 4, Building Calculation.** The figures were already here (BR-122).
Labelled in the workflow's words; the margin is now also shown as a
percentage.

**Stage 5, Building Finalization.** Pending Approval, Approved, Rejected —
derived from what the record already knows, not a fourth field. A rejection
is Senior Management's, needs its reason in Management Remarks, and records
who and when. The offer to the owner and its negotiation happen inside this
stage, unchanged.

**Stage 6, Documentation.** Nothing new to build: the five documents the
workflow names — head lease agreement, management contract letter, payment
schedule, NOC for Ejari, NOC for advertisement — are five of the client's
seventeen and were already seeded and gated (BR-038). Admin verification
happens here, unchanged.

**Stage 7, Building Handover.** Handover date, documents, keys and access
cards received, unit inventory confirmation, remarks, and the snag list. The
inventory is confirmed only if the building still holds exactly the units
that were listed. Completing the handover writes the date to the building.

**Building Handed Over.** The end of the record.

**The pipeline.** A kanban with one column per box, including empty ones.
Cards cannot be dragged: a stage follows its step and a step follows its
button, which is where the gates are.

## 4. What was verified

On a server stood up for the session — Odoo 20.0 Community from source and a
PostgreSQL from npm — as for NS-006. **Community only.**

| Run | Result |
| --- | --- |
| The three acquisition test classes | 80 tests, 0 failed, 0 errors |
| The same, with fourteen new guards disabled | 18 of the 31 new tests fail |
| Full suite, fresh database, demo data | **631 tests, 0 failed, 0 errors** (600 before) |

Static gates, all run and green: `ruff`, the nine checkers, `unittest discover
-s tools/tests`.

**NOT RUN:** Odoo Enterprise 20.0; Odoo.sh; the migration script against a
real upgraded database (its reversibility test passes; no 19.0 database with a
converted opportunity was available to run it on).

The pipeline and the form's first six stages were opened in a browser against
that server and looked at, with no error raised. The Building Handover page
was validated by Odoo at load and **not looked at**.

## 5. Reconciliation

- Steps: 12 before, 15 after. Stages: none before, 9 after — the workflow's
  eight and Not Proceeding.
- Requirement matrix: unchanged. The acquisition record has never had rows in
  it — it comes from the client's process documents, not from the BRD's
  numbered requirements — and this does not start adding them unreviewed.
- Open decisions: OD-24, OD-25 and OD-26 registered.

## 6. Remaining decisions

1. **OD-24** — the inspection statuses the client actually uses, and whether a
   photograph is mandatory.
2. **OD-25** — whether an open snag holds a handover up; whether keys and
   access cards must equal a stated number.
3. **OD-26** — what "Expected Revenue" is, beside "Expected Rental Income".
4. **Who creates the records.** Found, not changed: the flow chart gives
   "create property and unit records" to Admin / Property Management, and the
   Property Administrator role cannot create a building. Only a manager can
   convert today. Belongs with OD-06.
5. **Unfurnished.** A furnished building is written to the building as
   Furnished. An unfurnished one is not written, because the building's field
   asks shell-and-core or fitted and the workflow does not say which.

## 7. Next action

The rest of the acquisition work from the trial: unit-level costing with
budget against actual, the Costing Summary, the Commercial Offer and payment
schedule as printed forms. The unit list built here is what the costing will
hang from.
