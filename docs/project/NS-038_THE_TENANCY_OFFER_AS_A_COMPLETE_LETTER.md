# NS-038 — The tenancy offer as a complete letter

**Task.** The Tenancy Offer (NS-036) printed as a bare table of figures. Make it
a complete offer letter a prospective tenant can read, sign and return — without
changing any figure or adding any field.

**Repository status.** Branch `ns-038-tenancy-offer-letter` off `main`
(20.0.1.64.0). One module touched: `c2p_property_lease` → 20.0.1.65.0.

**Impact.** Presentation only, in the existing report
`c2p_property_lease.report_tenancy_quotation`. No model, field, security or
data-model change. The same company letterhead (`web.external_layout`) the owner
statement uses is kept.

**Standard-first.** Rung 4 — a QWeb report on the standard `crm.lead`. No new
rung added; nothing computed in the template (the deposit, per-cheque amount and
whole-term value stay computed on the record, per NS-036, so the screen and the
page agree). The only value resolved at print time is the issue date, which is
inherently the print date.

**Plan.** Add to the offer: the issue date and the validity in the header; a
salutation to the tenant; and a two-column acceptance block (tenant | New
Sinclair) with name, signature and date lines. Remove the muted "Issued by"
footer line, now carried by the acceptance column and the letterhead.

**Implemented.** `report/tenancy_quotation.xml` — header gains Date and "Offer
valid for"; a `Dear <tenant>,` salutation and a one-line covering sentence open
the offer; an `Accepted by the tenant` / `For New Sinclair Property Management
LLC` table closes it. `t-out` throughout (never `t-esc`). `__manifest__`
bumped to 20.0.1.65.0.

**Verified.** Odoo 20 Community, local build against template `v1`:
`TestLeadToTenancy` 13/13; full `c2p_property_lease` suite **795 passed, 0
failed, 0 error**. The report test
(`test_the_offer_prints_the_rent_and_the_security_cheque`) now also asserts the
salutation (`Dear Enquiring Person`) and the acceptance header
(`Accepted by the tenant`) render — it fails against the pre-NS-038 template,
which had neither. PDF rendered through wkhtmltopdf and read back for layout.
Enterprise 20, Odoo.sh: **NOT RUN** (no Enterprise/Odoo.sh in this container).
The eleven pre-push gates: all green.

**Reconciliation.** No requirement-matrix or decision change — NS-038 refines
the NS-036 deliverable (BR-037), it does not add a requirement.

**Remaining decisions.** None. Whether a landlord-provided tenant-quotation
template should instead be matched was checked (Titan, 31 Dec): none exists —
every "quotation" from the client is landlord-side or an e-invoicing vendor
quote — so the house-style letter stands.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
