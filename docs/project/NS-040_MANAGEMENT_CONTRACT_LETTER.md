# NS-040 — Management Contract Letter

**Task.** The client's management-contract letter to the Land Department / Ejari,
as an Odoo report that fills from the building and from a company-held signatory,
not typed by hand.

**Repository status.** Branch `ns-040-management-contract-letter` off `main`
(20.0.1.66.0, with NS-039). One module: `c2p_property_lease` → 20.0.1.67.0.

**Standard-first.** Rung 4-5 — a QWeb report on `c2p.building`, in the Print menu
(like the owner statement). The signatory, their Emirates ID and the trade licence
are **company configuration**, not code: the repo is public (hard rule 1), so no
name, EID or licence number is committed; the fields are entered in the live
database. `res.company` has no `company_registry` in v20, so the trade licence is
a field of our own (`c2p_trade_licence`). Nothing is computed in the template.

**Implemented.**
- `res.company` + `res.config.settings`: `c2p_authorised_signatory_id`,
  `c2p_signatory_eid`, `c2p_trade_licence`; shown in the Leasing settings block.
- `c2p.building`: `dld_owner_no`, `management_start_date`, `management_end_date`;
  shown on the building form by the municipality details.
- `report/management_contract.xml`: the letter, on `web.external_layout`,
  `t-out`/`t-field` throughout; building name, municipality number, owner, owner
  number, residential/commercial counts, management dates; the company signatory,
  EID and trade licence, each with a blank fallback when unset.
- Registered in `__manifest__`; version 20.0.1.67.0; data dictionary regenerated.

**Verified.** Odoo 20 Community, local build against template `v1`: full
`c2p_property_lease` suite **799 passed, 0 failed** (1 new test in
`tests/test_management_contract.py`, asserting the building, owner, signatory and
an obviously-fake EID render — a value only the data produces). PDF rendered
through wkhtmltopdf and read back. Enterprise 20 / Odoo.sh: **NOT RUN**. Eleven
pre-push gates: green.

**Note on letterhead.** The local wkhtmltopdf is unpatched and drops the report
header/footer, so previews show no letterhead; on Odoo.sh (patched engine) the
documents print on the company's configured Document Layout. "Proper format" on
live = the New Sinclair company Document Layout (logo, address, colours) set in
Settings; a one-time configuration, not code.

**Remaining decisions.** None for this letter. Still to template: the tenant
Payment Schedule (Appendix 2, on `c2p.lease`'s cheque plan) and the full
head-lease Draft Agreement.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
