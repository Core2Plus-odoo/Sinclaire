# NS-034 — the owner statement for an Owner Management building

**Task.** For an Owner Management building, C2P collects the tenant rent on the
landlord's behalf, runs the building, takes a fee and remits the rest. The
system modelled the rent (`managed_rent`, "owner funds") and the running cost,
but there was no statement of what the owner is owed. The owner asked for one
(chosen over the maintenance build as the next piece).

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.60.0.
Layer 2.

**Standard-first rung.** Rung 4-5 — two derived fields and a report on the
existing `c2p.building`. The rent figure already exists; this adds the fee, the
net, and the document. No new model.

**Implemented.**

- `building.py`: `management_fee_pct` (input), and `management_fee` and
  `net_to_owner` computed in `_compute_owner_statement` from the one rent number
  the unit stats already carry (`managed_rent`): fee = rent × pct; net = rent −
  operating cost − fee. Confined to Owner Management — under a head lease the
  rent is this company's income, so both are zero rather than a negative
  remittance built from operating cost alone (BRD §6.1).
- `report/owner_statement.xml`: a QWeb PDF "Owner statement" — building, owner,
  the rent administered, the operating cost (lines then total), the management
  fee and the net remitted. Mirrors the costing-summary report's shape, so it
  avoids the Odoo-20 report traps (no `report_file`, `t-field`/`t-out`, external
  layout). Labelled an annualised position, not a period cash statement — a
  cash statement off posted invoices is a later piece and the label says so.
- `building_views.xml`: an "Owner statement" print button and an Owner-statement
  field group, both shown only for Owner Management.
- `__manifest__.py`: 20.0.1.60.0 → 20.0.1.61.0; data dictionary regenerated.

**Verified.** Local Odoo 20 Community from source.

- `test_owner_statement.py` (4 tests): the fee and net follow from the rent
  administered (1,000,000 rent, 100,000 cost, 5% fee → 50,000 fee, 850,000 net);
  the net is exactly rent − cost − fee for any figures; a head-lease building
  reports zero even with a fee set and costs on it; and the report renders with
  the net (850,000) in it — a value only the computation produces, not a
  heading. **4 passed.**
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline: see the
  PR — the view and report loaded on upgrade (a bad arch or report fails it).
- The eleven pre-push gates pass.
- Enterprise staging: `Dec23` — the printed statement needs a signed-in session
  to look at, so that read is NOT RUN.

**Reconciliation.** No existing figure changed. `managed_rent`,
`annual_operating_cost` and the costing are untouched; the two new fields are
read-outs over them.

**Remaining decisions (from the spec, still open).** Management fee basis is a
percent of rent administered for now; percent-of-rent-due or a fixed monthly fee
is an owner call. The statement is annualised; a period cash statement off
posted subscription invoices and vendor bills is a v2 (and gains from the
maintenance build, which would post actual running costs to the building
analytic). An owner portal/dashboard is Enterprise and out of this piece.

**Next action.** Push, PR, stage on `Dec23`, present the merge card. Nothing to
`main` without the owner's word.
