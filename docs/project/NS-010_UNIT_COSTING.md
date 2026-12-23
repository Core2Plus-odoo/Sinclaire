# NS-010 - Unit costing, budget against actual, Costing Summary

**Date:** 23 December 2026 - **Module:** `c2p_property_lease` 20.0.1.37.0 - **Layer:** 2

## Task

The owner's instruction of 23 December: everything shown on the Odoo Online
trial is to be on Odoo.sh, and the trial is dropped. This is the first wave -
the costing of a new building unit by unit, as the client's costing workbook
does it (their requirements A-1.1 to A-1.4, UC-01 to UC-10, BF-05, BF-06,
BF-18, BF-29).

## Impact

On the trial the unit costing was a second calculation beside the building's
two-figure costing, and the two could disagree. Here there is one: the
building's annual cost is now the workbook's term figure, and the unit rows
divide that same figure. With the defaults - three years, no rent-free months,
nothing typed over - it equals landlord rent plus running costs, so no
existing figure moves; `test_with_no_grace_the_annual_cost_is_what_it_always_was`
holds that.

## Implemented

- **The term** on the acquisition: contract years (default 3, the term
  conversion always assumed, now one constant), rent-free months, months of
  expenses, negotiated rent for the term, adjustment to term expenses.
- **Cost of the term**: total, cost per sq ft, cost per year.
- **A row per unit**: cost for the term, annual and monthly cost, asking rent
  at the target margin, market rent, budgeted rent and margin; a typed annual
  cost in place of the area-based one; two more proposed rents, rent less a
  vacant-unit discount, rent less a fixed amount.
- **Unit details** from Business Development's sheet: area in sq m, kitchen,
  bathrooms, balconies, DEWA premise number - on the list and now on `c2p.unit`.
- **Building result**: budgeted income, profit, profit %, break-even, average
  rent per apartment, average cost per unit, and the cost no unit carries.
- **Conversion** creates each unit with those details and its budgeted rent as
  market rent, ties the row to the unit, and gives the head lease the term and
  rent-free months that were costed.
- **Budget against actual**: per unit, the rent of the running tenancy against
  the budget; for the building, actual income, variance, profit and units not
  yet let.
- **Costing Summary for Management**, printed from the record.

No migration script: columns are added with defaults.

## Verified

- Local Odoo 20.0 Community, upgraded database with demo data: 661 tests, 0
  failed (three addons); 24 are new.
- The printed summary was rendered and read. Its first version had two blank
  percentages (`t-esc`); the print test now asserts the values and fails
  against that version.
- The form page was opened in a browser with seven units costed.
- **NOT RUN:** Odoo Enterprise / Odoo.sh until built there.

## Reconciliation

The trial's formula, read from its export, and this one give the same result
on the same inputs: term months, term cost, rate, annual cost, unit cost,
asking rent, budget rent, income, profit, break-even, averages. Not carried
over: the trial's separate "actuals from the ledger split by line", which
needs the landlord accounting that is a later wave.

## Found on the way, not fixed here

- A converted building has no analytic account, and BR-018 will not release a
  unit without one. Somebody has to create it by hand after every conversion.
- "Expected Rental Income" (Business Development's estimate) and "Budgeted
  Income" (the units added up) are two figures. Both are shown and labelled;
  the first still drives the record's headline break-even.

## Remaining decisions

OD-29 (margin, months of expenses, typed costs for shops, commission). OD-27
still stands: no vacancy or bad-debt allowance is applied.

## Next action

Wave 2: Commercial Offer with revisions, the agreed payment schedule, and the
handover report, printed.
