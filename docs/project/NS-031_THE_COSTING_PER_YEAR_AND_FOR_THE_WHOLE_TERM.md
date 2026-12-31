# NS-031 — the costing, per year and for the whole agreed term, side by side

**Task.** The acquisition costing screen shows the figures per year. The
client's Unit Costing workbook reads every line twice — once a year, once for
the whole agreed term ("TOTAL RENT 3.3 YEARS" beside the annual rent) — and the
owner asked to see the calculation laid out that way: each line, the term
beside the year, with the rent-free months shown so the two columns explain
themselves.

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.56.0
(NS-030 merged). Layer 2, `c2p_property_lease` — the acquisition opportunity and
its costing form are the supplier's work under OPL-1; no workspace (layer 3)
change.

**Impact.** A new **Whole Term** tab on the Building Calculation panel. No new
business rule, no change to any figure already computed — the per-year column
is the fields the screen already carried, the whole-term column is their term
twins. A view change plus three derived display fields.

**Standard-first rung.** Rung 4 — fields and a view on the existing
`c2p.property.opportunity`, inherited, nothing recreated. No new model, no
automation, no Studio. The term figures are display fields over the costing
that was already there.

**Implemented.**

- `operating_cost.py`: `cost_for_term` split into two helpers it now sums —
  `term_rent` (annual rent × contract years, or the negotiated override) and
  `term_expenses` (annual operating cost over the ownership term, or a typed
  month count, plus any adjustment). `cost_for_term` returns their sum, so the
  total and the two halves cannot come from two formulas. This is the
  derive-don't-type discipline: one place computes a term figure, and the
  column that shows the halves and the total that shows their sum read the same
  arithmetic.
- `property_opportunity.py`: three stored display fields on the opportunity,
  computed in `_compute_breakeven` (the method that already owns the costing),
  from the same inputs — `rent_for_term`, `expenses_for_term`, and
  `cost_per_sqft_annual` (the per-year twin of the term `cost_per_sqft`, i.e.
  `annual_total_cost` over the listed area).
- `property_opportunity_views.xml`: a **Whole Term** notebook page. A term block
  (contract years, rent-free months, ownership term in months) above two
  columns — **Whole term** (landlord rent, operating cost, total cost, cost per
  sq ft, on the term basis) beside **Per year** (the per-year figures the main
  tab already shows: `proposed_annual_cost`, `annual_operating_cost`,
  `annual_total_cost`, `cost_per_sqft_annual`). The per-year "Total cost" is the
  same `annual_total_cost` the main tab labels Cost Per Year — the term total
  spread over the ownership months, free months included — which is why it sits
  below the nominal annual rent plus running cost. The free months are on the
  tab so that gap is explained rather than silent.
- `__manifest__.py`: 20.0.1.56.0 → 20.0.1.57.0 (hard rule 3).
- `docs/data_dictionary.md`: regenerated for the three new fields.

**Verified.** Local Odoo 20 Community built from source (not in the container).

- `test_whole_term_costing.py` (10 tests): the term halves sum to the term
  total, at the helper level over a grid (grace, a shorter expense count, a
  negotiated rent, an adjustment) and on the record; term rent is the annual
  cost over the contract years; term expenses run the whole term unless a month
  count is given; the annual total is the term total annualised over the term;
  each column's cost per sq ft is its total over the area; a negotiated term
  rent flows through and the halves still sum. **10 passed.**
- Mutation M1 — `cost_for_term` made to drift from `term_rent + term_expenses`:
  8 of 10 failed, including both sum assertions. Mutation M3 — grace dropped
  from the expense period: the two free-months value tests failed and the sum
  tests did not (the half and the total moved together, correctly). Each test
  bites the defect it is for.
- Full `c2p_property_lease` suite on an upgraded copy of the 20.0.1.53.0
  baseline: **0 failed, 0 error(s) of 777 tests.** The module upgraded clean,
  so the view arch loaded (a bad arch fails the upgrade).
- The eleven pre-push gates: all pass.
- Enterprise staging: **NOT RUN yet** — to be staged on the `Dec23` branch and
  the tab looked at on the live demo building before the merge card.

**Reconciliation.** No figure changed. `term_total_cost`, `annual_total_cost`,
`cost_per_sqft` are unchanged; the three new fields are read-outs of the same
compute. The 777-test suite that passed on 20.0.1.56.0 passes unchanged.

**Remaining decisions.** None opened. OD-29 (negotiated term rent / expense
adjustment / month count) is unchanged — the tab shows those inputs' effect, it
does not decide them.

**Next action.** Push, open the PR, stage on `Dec23`, look at the tab on the
live demo building, then present the merge card. Nothing reaches `main` without
the owner's word.
