# NS-039 — Owner document pack (Management Offer, Ejari NOC, Signage NOC)

**Task.** Turn the client's owner-facing Word templates into Odoo reports that
fill from the acquisition record instead of being typed by hand: the Management
Offer (LOI), the Ejari NOC (owner → RERA) and the Signage NOC (owner → Dubai
Municipality).

**Repository status.** Branch `ns-039-owner-document-pack` off `main`
(20.0.1.65.0). One module: `c2p_property_lease` → 20.0.1.66.0.

**Standard-first.** Rung 4 — QWeb reports on the existing `c2p.property.opportunity`
record, bound into the Print menu (`binding_model_id` + `binding_type`), the same
way `costing_summary` is; no header buttons, because the opportunity view loads
before the report action. Nothing is computed in the template — every variable is
a field already on the record (`plot_no`, `landlord_id`/`contact_name`, `location`,
`building_configuration`, `apartment_count`, `shop_count`, `indicative_annual_rent`,
the last of which the model's help text already said was "for the offer letter").
The 3% management fee and 5% commission are fixed in the client's wording.

**Implemented.** `report/owner_documents.xml` — three `ir.actions.report` + three
QWeb templates on `web.external_layout`, `t-out`/`t-field` throughout. The LOI
carries the client's full 12-clause wording with a two-column signature block
(New Sinclair | Owner); the two NOCs are owner-signed. Registered in `__manifest__`
after `tenancy_quotation.xml`; version bumped to 20.0.1.66.0.

**Verified.** Odoo 20 Community, local build against template `v1`: full
`c2p_property_lease` suite **798 passed, 0 failed** (3 new in
`tests/test_owner_documents.py`, each asserting a value only the record produces
— the plot, the owner, the 400,000 indicative rent — not just a heading).
`tests/__init__.py` imports the new file. All three PDFs rendered through
wkhtmltopdf and read back. Enterprise 20 / Odoo.sh: **NOT RUN**. The eleven
pre-push gates: all green.

**Remaining decisions.** None for this pack. Still to template, as their own
PRs: the Management Contract Letter (binds to `c2p.building` for `municipality_no`
+ a company-config signatory, EID and trade-licence kept out of this public repo),
the tenant Payment Schedule (Appendix 2, on `c2p.lease`'s cheque schedule), and
the full head-lease Draft Agreement.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
