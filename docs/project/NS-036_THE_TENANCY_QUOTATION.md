# NS-036 — the tenancy quotation (offer) from a leasing enquiry

**Task.** The leasing pipeline had no offer document to send a prospect. The
owner asked for a quotation format — the tenancy offer (unit, rent, payment
plan, security cheque, term, validity).

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.61.0.
Layer 2. Version bumped to 20.0.1.63.0 (NS-035, PR #83, takes 62.0 — merge it
first).

**Standard-first rung.** Rung 4-5 — offer fields and a report on the existing
`crm.lead`. A tenancy is not quoted through a `sale.order` (NS-033), so this is
a purpose-built offer, not the Sales quotation.

**Implemented.**

- `unit_enquiry.py`: offer fields on the enquiry — `c2p_offer_rent` (seeded from
  the unit's market rent by the NS-033 onchange, then negotiated),
  `c2p_offer_cheques` (payment plan), `c2p_deposit_pct` (default 5%),
  `c2p_offer_term_months` (default 12), `c2p_offer_valid_days` (default 7) — and
  derived `c2p_offer_deposit` (rent × pct), `c2p_offer_instalment` (rent ÷
  cheques) and `c2p_offer_term_total` (rent × term ÷ 12 — the whole-term
  contract value, the same whole-term view the acquisition costing has, on the
  offer and per unit), computed in one place so the screen and the printed offer
  cannot disagree.
- `report/tenancy_quotation.xml`: a QWeb "Tenancy offer" — to, property, annual
  rent, payment plan (N of X), security cheque (pct% = amount), lease term, and
  a validity-and-terms paragraph. Issued by New Sinclair Property Management LLC.
  Mirrors the costing/owner-statement reports (Odoo-20 safe: no `report_file`,
  `t-field`, external layout).
- `crm_lead_views.xml`: a "Print Offer" header button (once a unit is chosen) and
  an "Offer" tab with the terms; the deposit and per-cheque amount are read-only.
- `__manifest__.py`: → 20.0.1.63.0; data dictionary regenerated.

**Verified.** Local Odoo 20 Community from source.

- `test_lead_to_tenancy.py`: choosing the unit seeds the quoted rent; 5% of
  90,000 is a 4,500 security cheque and 90,000 over 4 cheques is 22,500 each; the
  offer prints the rent and the 4,500 cheque — values only the computation
  produces.
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline: see the
  PR — the offer tab, the button and the report loaded on upgrade.
- The eleven gates pass.
- Enterprise staging: `Dec23` — the printed offer needs a signed-in session to
  look at, so that is NOT RUN.

**Reconciliation.** No existing figure changed. The NS-033 onchange gains one
line (seed the quoted rent); everything else is new.

**Remaining decisions.** Admin/Ejari fee lines on the offer, and a configurable
terms-and-conditions block, are not in v1 — the offer carries the standard terms
as fixed text. The offer rent is independent of the pipeline's expected revenue
(both seed from the unit); keep or link is an owner call. Sending the offer by
email (vs printing and sending) is a later piece.

**Next action.** Merge NS-035 (#83) first, then push, PR, stage and card this.
Nothing to `main` without the owner's word.
