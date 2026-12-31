# NS-041 — The Tenancy Offer, properly structured

**Task.** The tenancy offer (NS-038) carried the right figures but a flat layout
— two tables and a paragraph. Rebuild it as a proper offer letter, and itemise
the post-dated cheques instead of stating only their number and size.

**Repository status.** Branch `ns-041-tenancy-offer-structure` off `main`
(20.0.1.67.0, with NS-040). One module: `c2p_property_lease` → 20.0.1.68.0.

**Standard-first.** Rung 4 — the report is still a QWeb template on `crm.lead`
in the Print menu; only its structure changed. The one new piece of logic, the
cheque schedule, is a method on the record, not arithmetic in the template
(CLAUDE.md: nothing calculated in the page; derive, don't type).

**Implemented.**
- `models/unit_enquiry.py`: `_c2p_offer_cheque_schedule()` — the annual rent
  split into the chosen number of equal cheques (1, 2, 3, 4, 6 — all divisors of
  twelve), the **last cheque carrying the rounding** so the cheques sum to the
  rent to the cent, each timed across the year from handover. The single source
  the printed schedule reads.
- `report/tenancy_quotation.xml`: rebuilt into sections — title/validity, the
  parties, the property, financial terms (rent, rent **in words** via
  `amount_to_text`, lease term, security cheque, whole-term value), an
  **itemised payment schedule** (cheque no. · due · amount), the conditions, and
  the acceptance block. Two-column rows are plain tables, not Bootstrap grid, so
  they hold whatever renders the page.
- No model fields added; `__manifest__` version → 20.0.1.68.0.

**Verified.** Odoo 20 Community, local build against template `v1`: full
`c2p_property_lease` suite **801 passed, 0 failed** (two new tests in
`tests/test_lead_to_tenancy.py` — the schedule has the right count and sums to
the rent for every cheque count 1/2/3/4/6, and the offer prints an itemised
cheque amount and the rent in words). Rendered through wkhtmltopdf and read back:
the sections, the 4×23,750 schedule and the signature block are correct.
Enterprise 20 / Odoo.sh: **NOT RUN**.

**Note on currency and letterhead.** The local test DB's currency is locked to
its default, so the preview shows `$`; live (AED company) prints AED, and the
rent-in-words follows the company currency. The letterhead itself renders
server-side on Odoo.sh — see NS-040.

**Remaining decisions.** Lease commencement/expiry dates and a fees block (Ejari,
agency, admin) were offered and deferred — not in scope here.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
