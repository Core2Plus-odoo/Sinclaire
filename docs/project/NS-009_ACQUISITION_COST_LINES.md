# NS-009 - Acquisition cost lines, from every client document

**Date:** 23 December 2026 - **Module:** `c2p_property_lease` 20.0.1.36.0 - **Layer:** 2

## Task

The client's partner looked at the Building Calculation page on the Odoo 20
build and said the acquisition had more cost items than the page offers, and
asked for every document to be read line by line.

He was right, and the cause is this codebase's recurring defect in a new place.
`COST_CATEGORIES` was typed from **one sheet of one workbook** - EXPENSES in the
unit-costing workbook - on the reasoning that the sheet *is* the costing. The
other documents were read for workflow and never for cost lines, and nothing
asserted that the two readings agreed.

## What was read

Every sheet of the seven workbooks (labels only - no figure, tenant or cheque
detail leaves the files), the Accounts Department workflow, the Building
Finalization workflow and flow chart, the head lease draft, Payment Schedule
(Appendix 2), the management LOI, the management contract letter, both NOC
templates, the owner's document checklist and the BDM workflow. Not re-read:
the tenant-onboarding flowcharts, which start after a building is handed over.

## What was found

| Cost | Where the client names it | Before | Now |
| --- | --- | --- | --- |
| DEWA, cleaning, watchman salary, insurance, waste, lift, fire safety, DCD 24x7, pest control, general, sourcing commission | Costing workbook, EXPENSES | Yes | Yes |
| Maintenance and AMC | Accounts workflow 1.2 and 14; fund-flow row; head lease Art. 4 and 6 (every bill up to AED 5,000) | No | Yes |
| Fire alarm contract | Head lease Art. 17 (four mandatory contracts; the workbook has three) | No | Yes |
| Wi-Fi and telephone | Accounts workflow 9.2; fund-flow row and notes | No | Yes |
| Gas | Bank sheets | No | Yes |
| Advertising, signage and marketing | Head lease Art. 5 and 7; Building Finalization step 8; signage NOC | No | Yes |
| Legal and eviction | Head lease Art. 7 | No | Yes |
| Ejari and government fees | Building Finalization step 7; bank sheets | No | Yes |
| Air-conditioning maintenance | Head lease Art. 4; bank sheets | No | Yes |
| Swimming pool maintenance | Cheque register | No | Yes |
| Parking system | Cheque register | No | Yes |
| CCTV and security systems | Bank sheets | No | Yes |
| Furniture and appliances | Cheque register; LOI s.4 | No | Yes |
| DEWA for flats (inclusive rent, or left unpaid) | Business Development's costing note; LOI s.4; head lease Art. 4 | No | Yes |
| Security cheque to landlord, 5%, returnable | Head lease Art. 18; Payment Schedule; security-deposit register | Field on the head lease, never filled | On the acquisition, carried to the head lease |
| Vacancy, bad-debt and discount allowances | Fund-flow sheets; building-wise P&L; contract list | No | **No - OD-27** |
| "Initial deposit" | Payment Schedule | No | **No - OD-28** |

Read and found to hold no further acquisition cost: the tenant move-out,
landlord rent schedule and prepaid workbooks (the last amortises the sourcing
commission, which is already a line), the unit-details sheet, the Ejari NOC,
the management contract letter and the owner's document checklist. The one
gym in the documents is a unit let to a tenant, so there is no gym line.
Company-level items in the bank sheets - office rent, trade licence, vehicles,
staff loans, bank charges - are not a building's cost and were left out.

## Implemented

- Thirteen categories added to `COST_CATEGORIES`, after the workbook's eleven
  and in front of Other, each with a comment naming its source.
- `action_list_every_cost_line` on the cost-base mixin, and a button on the
  Building Calculation page: adds every category not yet on the record at
  zero. The workbook is a fixed sheet where a blank line is visible; an
  add-a-line list had lost that.
- `landlord_deposit_pct` (default 5) and `landlord_deposit_amount` on the
  acquisition; conversion writes the amount to the draft head lease's
  `security_deposit`. Not in the cost base and not in break-even.

No migration: a selection gains values, two columns are added with a default.

## Verified

- Local Odoo 20.0 Community, upgraded database with demo data: 637 tests, 0
  failed (three addons). Four new tests in `TestTheCostLinesAreTheClients`, one
  assertion added to the conversion test.
- With the model and view changes removed, all four new tests fail.
- Pre-push checks: see the pull request.
- **NOT RUN:** Odoo Enterprise / Odoo.sh build, until the branch is built there.

## Remaining decisions

OD-27 and OD-28, both the client's.

## Next action

Unit-by-unit costing, budget against actual, the Costing Summary and the
printed Commercial Offer with its payment schedule.
