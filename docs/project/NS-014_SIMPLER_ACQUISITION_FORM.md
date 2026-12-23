# NS-014 - a simpler acquisition form

**Task.** "We need to make the system simple" (23 December 2026). Asked which
part first, the owner chose the acquisition form, the documents and the menus.
The documents stay as they are (all 14 mandatory, by his answer). The menus
are a matter of who is in which group on the database, not of this repository.
This is the form.

**Repository status.** Branch `ns-014-simpler-acquisition-form` from `main` at
`3df8773`. `c2p_property_lease` 20.0.1.40.0 -> 20.0.1.41.0.

**Impact.** One view. No field is removed from the model, no rule changes,
and the costing workbook still carries every figure.

**Implemented.**

- **4. Building Calculation** opens on twelve figures instead of about forty:
  the costing (expected income, lease cost, operating expenses, cost per
  year, contract years, target margin) and the result (budgeted income,
  profit, profit %, break-even, suggested rent). Below it, four tabs:
  Running Costs, Unit By Unit, Finance, More Terms.
- **More Terms** holds what some of the client's sheets use and others do not
  (rent-free months, months of expenses, the two overrides, the two
  discounts) and the comparison against the owner's expected income.
- **Unit By Unit** shows eight columns; the other eight are in the column
  chooser.
- **3. Building Details & Inventory**: square metres, kitchen, bathrooms and
  balconies are hidden until switched on. DEWA premise number stays, because
  the client's own checklist asks for it with the unit list.
- **5. Building Finalization** is not shown while the building is still with
  Business Development.

**Verified.** Local Odoo 20.0 Community: module upgrades cleanly; 570 module
tests, 0 failed; the form and each of the four tabs viewed in a browser.
Enterprise: NOT RUN.

**Remaining decisions.** None from this change.

**Next action.** Merge on the owner's word.
