# NS-033 — the leasing enquiry is worth the unit's rent, not zero

**Task.** The leasing pipeline is standard `crm.lead`, which wears Sales-deal
chrome that does not fit a tenancy enquiry: Expected Revenue starts at 0 and the
screen showed `0.00 AED`, a predictive Probability (an AI % trained on sales
win/loss), and the Sales quotation buttons. The owner asked to clean this up.

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.59.0.
Layer 2. The leasing lead extension already lives here (`unit_enquiry.py`,
`crm_lead_views.xml`).

**Standard-first rung.** Rung 4 — an onchange and a field on the existing
`crm.lead`. No new model.

**Implemented.**

- `unit_enquiry.py`: `_onchange_c2p_unit_id_values_the_enquiry` — picking the
  unit sets `expected_revenue` to the unit's `market_rent`, so the pipeline
  shows real money instead of a column of zeros and the weighted pipeline and
  forecast mean something. Business Development can still type over it.
- `__manifest__.py`: 20.0.1.59.0 → 20.0.1.60.0.

**Left to configuration, deliberately not code.**

- The **predictive Probability** is turned off in Settings → CRM → Predictive
  Lead Scoring. It is a CRM-wide setting, not a per-lead one, so it belongs in
  configuration, not in this module.
- The **New Quotation / Quotations buttons** come from `sale_crm`, which is
  auto-installed but not in this module's `depends`. An xpath against those
  buttons fails the install wherever `sale_crm` is absent — the same trap as a
  hard dependency on an optional app (hard rule 2 in spirit). So the buttons are
  left to configuration (or a later `sale_crm`-guarded view) rather than bought
  at the price of coupling this module to `sale_crm`'s view. The commit's first
  attempt made exactly that xpath and the local install failed with
  "Element '<xpath …action_sale_quotations_new…>' cannot be located" — recorded
  here because it is the lesson, not a footnote.

**Verified.** Local Odoo 20 Community from source.

- `test_lead_to_tenancy.py::test_choosing_the_unit_values_the_enquiry_at_its_rent`:
  a new lead starts at `expected_revenue == 0`; after the unit is set and the
  onchange runs, it equals the unit's rent (90,000).
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline:
  **0 failed, 0 error(s) of 780 tests.** The crm.lead view loaded on upgrade.
- The eleven pre-push gates pass.
- Enterprise staging: `Dec23` — the screen itself needs a signed-in session to
  look at, so that is NOT RUN.

**Reconciliation.** No figure in the costing or tenancy models changed; this
only sets a lead's expected revenue from a unit's rent.

**Remaining decisions.** Turning off Predictive Lead Scoring and hiding the
quotation buttons are live-configuration steps for the owner. A `sale_crm`-guarded
view to hide the buttons cleanly is a possible follow-up if configuration is not
enough.

**Next action.** Push, PR, stage on `Dec23`, present the merge card. Nothing to
`main` without the owner's word.
