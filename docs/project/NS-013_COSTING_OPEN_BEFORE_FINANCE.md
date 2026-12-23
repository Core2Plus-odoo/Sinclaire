# NS-013 - the costing is open to Business Development before Finance

**Task.** Asked from production on 23 December 2026: "costing part should be
enabled when sent to finance? is it correct or not". Put as a choice, the
answer was: open everything from the lead; Finance confirms later.

**Repository status.** Branch `ns-013-costing-open-to-bd` from `main` at
`4a4f1f6`. `c2p_property_lease` 20.0.1.39.0 -> 20.0.1.40.0.

**Impact.** Layer 2 only. One access row, one write rule, one view attribute.
No schema change.

**What was there.** The Building Lease Cost was read-only on the screen until
With Finance, and nothing stood behind the screen: any user who could write
the record could write the figure over RPC at any stage. Cost lines were
Finance's and the Property Manager's; Business Development could read them.

**Implemented.**

- `BEFORE_FINANCE_STATES`, derived from `COSTING_OPEN_STATES`.
- Access row `access_operating_cost_bd`: the Brokerage Manager group may
  create, change and delete a cost line whose acquisition is in one of those
  states. A building's own cost lines are outside it.
- `c2p.property.opportunity.write` refuses a change to the lease cost from
  With Finance on unless the user is Finance or a Property Manager. This is a
  control that did not exist before; the screen's read-only state was all
  there was.
- The field is editable on the form in the same stages as the other costing
  inputs.
- `action_return_costing` is unchanged: only Finance marks a building costed.

**Conflict flagged.** The flow chart gives costing to Finance. This follows
C2P's decision, not the chart; logged as OD-30 for the client to confirm.

**Verified.** Local Odoo 20.0 Community: `TestCostingBeforeFinance` (6 new)
and `TestCostingWorkbook` (11, one new, one rewritten) pass; with the access
row and the write rule removed, five of them fail. Full module run: see the
pull request. Enterprise: NOT RUN.

**Remaining decisions.** OD-30.

**Next action.** Merge on the owner's word; then the answer to OD-30 from
Sinclair.
