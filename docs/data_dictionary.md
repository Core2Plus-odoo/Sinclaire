# Data dictionary

Required by BRD §8.3.4, which closes with: *"The developer shall confirm actual
model names and installed Odoo edition/version, identify which fields are
standard versus custom, and return a final data dictionary… No proposed `x_`
field shall be treated as approved until blueprint sign-off."*

This document is that return. It has two halves:

1. **The naming decision and BRD mapping** — hand-written, below. This is what
   needs sign-off.
2. **The as-built field list** — generated from the module source by
   `tools/gen_data_dictionary.py`, between the markers near the end. Never
   edited by hand; CI fails if it drifts from the code.

**Edition and version confirmed:** Odoo **19.0 Enterprise** on Odoo.sh. Python
3.12 in CI; Odoo 19.0 itself requires ≥ 3.10.

---

## 1. The `x_` prefix: recommended against, with reasons

The BRD's §8.3.4 and §8.3.5 mapping tables propose names like
`x_property_building`, `x_building_code`, `x_property_lease`. The BRD marks
these as *proposed* and asks the developer to confirm. **The recommendation is
not to adopt the `x_` prefix, and not to rename the models already built.**

| | BRD proposal | Recommendation |
| --- | --- | --- |
| Models | `x_property_building`, `x_property_unit`, `x_property_lease`, `x_property_contract` | `c2p.building`, `c2p.unit`, `c2p.lease`, `c2p.head.lease` |
| Fields | `x_building_code`, `x_annual_rent`, `x_unit_code` | `code`, `annual_rent`, `name` |

**Why.**

`x_` is Odoo's marker for fields and models created through **Studio**, in the
database, by a user — not written in a module. The BRD itself requires the
opposite: §8.3.4 says the property objects "require a dedicated Property
Management module". A module's fields are ordinary Python attributes; prefixing
them `x_` says "this was clicked into existence" about code that was not, and
every future developer reads that signal wrongly. `CONTRIBUTING.md` already
carries the rule: keep `x_` only where a field must stay Studio-compatible.

Two practical reasons on top. The models in the first column **already exist,
are installed on the production database and hold live data** — renaming them
is a migration with no functional gain. And `x_` on every field makes
`rec.x_annual_rent / rec.x_payment_count` the house style for the next 26 weeks,
which is noise in every line of code anyone writes.

**What is preserved instead.** Section 3 below maps every BRD-proposed name to
its implemented name, so the BRD's mapping tables remain traceable. Nothing is
lost but the prefix.

**This needs sign-off**, per §8.3.4. If the client requires the `x_` convention
for a reason not visible here — a Studio-based support model, an existing
internal standard — say so and it will be applied to new fields; the existing
models should still not be renamed.

---

## 2. Columns, and which are not yet fillable

§8.3.4 asks for: field label, technical name, model, type, length, selection
values, mandatory condition, default, source, validation, security group,
import key, reporting use, migration rule.

The generated section carries label, technical name, model, type, mandatory,
default, selection values, comodel, computed/stored and tracked — everything
derivable from the field definition.

Four columns are **not** derivable and are not guessed here:

| Column | Why it is blank | Unblocked by |
| --- | --- | --- |
| Security group | No role-to-field mapping has been agreed | **OD-06** |
| Import key | Depends on the agreed migration identifiers | **OD-09** |
| Reporting use | Follows the report catalogue | `report_catalogue.md` |
| Migration rule | Depends on source data shape and volumes | **OD-09** |

`length` is omitted deliberately: Odoo `Char` fields have a `size` only when one
is set, and none here set one. A column of empty cells would imply a constraint
that does not exist.

---

## 3. BRD proposed name → implemented name

Traceability from the §8.3.4 / §8.3.5 mapping tables to the code. **Built**
means it exists today; **planned** means the BRD requires it and it is not built
yet, so the implemented name is the intended one and may still change at build.

### Building — BRD `x_property_building` → `c2p.building`

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `name` | `name` | built |
| `x_building_code` | `code` | built |
| `x_owner_id` | `owner_id` | built |
| `company_id` | `company_id` | built |
| `x_analytic_account_id` | `analytic_account_id` | built |
| `active` | `active` | built |
| `x_entrance_location` | `entrance_location` | planned |
| `x_plot_number` | `plot_number` | planned |
| `x_municipality_number` | `municipality_number` | planned |
| `x_declared_residential_units` | `declared_residential_units` | planned |
| `x_declared_commercial_units` | `declared_commercial_units` | planned |
| `x_operating_model` | `operating_model` | planned |

Control-total rule (§8.3.4): the declared counts are **control totals, not
calculated occupancy**. Unit import reconciles created residential and
commercial units against them and reports mismatches.

### Unit — BRD `x_property_unit` → `c2p.unit`

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `x_unit_code` | `name` | built |
| `x_building_id` | `building_id` | built |
| `x_unit_type_id` | `unit_type` | built — selection, not a model |
| `x_status` | `state` | built — **4 of 10 BRD states**, see `status_matrix.md` |
| `x_market_rent` | `market_rent` | built |
| `x_area_sqft` | `area_sqft` | built |
| `x_floor` | `floor` | planned |
| `x_permitted_use` | `permitted_use` | planned |
| `x_area_sqm` | `area_sqm` | planned — **one controlled source, the other computed** (§8.3.4) |
| `x_kitchen_type` | `kitchen_type` | planned |
| `x_bath_count`, `x_balcony_count` | `bath_count`, `balcony_count` | planned |
| `x_dewa_premise_number` | `dewa_premise_number` | planned |
| `x_furnishing_status` | `furnishing_status` | planned |
| `x_minimum_rent` | `minimum_rent` | planned — drives the price-override block, BR-036 |

### Head lease / management contract — BRD `x_property_contract`

The BRD maps one object. **The recommendation is two**, because the BRD itself
describes two different economic relationships (§4.1.1):

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `x_property_contract` (operating model = head lease) | `c2p.head.lease` | built |
| `x_property_contract` (operating model = owner management) | `c2p.management.contract` | planned |

Under a head lease Sinclair owns the tenancy income and carries vacancy; under
owner management the landlord owns the income and Sinclair earns a fee and
never touches the money. Sharing one model would mean one record whose
accounting, payee, cheque custody, statement and profitability behaviour all
fork on a selection field — and the client-money rule in §6.3.1 would be a
conditional branch rather than a structural separation. Two models keep owner
funds unable to reach company revenue by construction.

Field mapping for the built head lease:

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `x_building_id` | `building_id` | built |
| `partner_id` | `landlord_id` | built |
| `x_contract_amount` / `x_annual_commitment` | `annual_amount` | built |
| `date_start`, `date_end` | `date_start`, `date_end` | built |
| `state` | `state` | built |
| `x_operating_model` | on the building | built |
| `x_grace_period_days` | `grace_period_days` | planned |
| `x_renewal_status`, `x_notice_date` | `renewal_status`, `notice_date` | planned |
| `x_expected_annual_revenue` | `contracted_rent` (computed, live) | built — **computed from live data, never an editable field** (§8.3.4) |

### Tenancy — BRD `x_property_lease` → `c2p.lease`

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `partner_id` | `tenant_id` | built |
| `x_unit_id` | `unit_id` | built |
| `date_start`, `date_end` | `date_start`, `date_end` | built |
| `x_annual_rent` | `annual_rent` | built |
| `x_payment_count` | `cheque_count` | built |
| `x_security_deposit` | `security_deposit` | built |
| `state` | `state` | built — **5 of 12 BRD states** |
| `x_ejari_number`, `x_ejari_status` | `ejari_number`, `ejari_status` | planned |
| `x_monthly_rent` | `monthly_rent` | planned |
| `x_renewal_intention` | `renewal_intention` | planned |
| `x_previous_lease_id` | `previous_lease_id` | planned |
| `x_dewa_clearance_status` | `dewa_clearance_status` | planned |

### Payment instrument — BRD `x_payment_instrument`

The BRD proposes a dedicated custody object. **Implemented as fields on
`account.payment`**, which already carries partner, amount, currency, journal
and the accounting link, and gives tenant and landlord cheques one register —
which §6.2 asks for.

| BRD proposed | Implemented | Status |
| --- | --- | --- |
| `x_instrument_number` | `cheque_no` | built |
| `x_maturity_date` | `maturity_date` | built |
| `state` | `pdc_state` | built — **4 of 7 BRD states**; `expected`, `replaced`, `cancelled` missing |
| `x_is_undated` | `is_undated` | planned — **undated cheques are never cleared cash** (§6.2) |
| `x_custody_location_id` | `custody_location_id` | planned |
| `x_replacement_instrument_id` | `replacement_instrument_id` | planned |
| `x_cleared_date`, `x_returned_date` | `cleared_date`, `returned_date` | planned |
| `x_payee_id` | `payee_id` | planned — landlord-name cheques, §6.3.1 |

### Compliance — BRD `x_property_compliance` → `c2p.property.compliance`

Planned in full. One typed model for insurance, TPL, lift, fire, Civil Defence,
BMS and AMCs, per §8.3.4's instruction to "use the same model" for all of them,
with 90/60/30-day activities and a hard block on contract activation where
mandatory cover is missing or expired.

### Remaining planned models

Named here so the BRD mapping resolves; fields will be added as each is built.

| BRD proposed | Implemented | Phase |
| --- | --- | --- |
| `x_property_amenity` | `c2p.property.amenity` | S2 |
| `x_contract_recognition_line` | `c2p.contract.recognition.line` | S2 |
| `x_tenancy_checklist`, `x_tenancy_checklist_line` | `c2p.tenancy.checklist`, `.line` | S2 |
| `x_partner_document` | `c2p.partner.document` | S2 |
| `x_lease_clause`, `x_clause_set`, `x_lease_addendum` | `c2p.lease.clause`, `c2p.clause.set`, `c2p.lease.addendum` | S3 |
| `x_handover_template`, `x_handover_template_line` | `c2p.handover.template`, `.line` | S3 |
| `x_property_handover`, `x_handover_item` | `c2p.property.handover`, `c2p.handover.item` | S3 |
| `x_property_meter`, `x_meter_reading` | `c2p.property.meter`, `c2p.meter.reading` | S3 |
| `x_access_item`, `x_access_custody_line` | `c2p.access.item`, `c2p.access.custody.line` | S3 |
| `x_tenant_fitout` | `c2p.tenant.fitout` | S3 |
| `x_property_listing`, `x_brokerage_mandate` | `c2p.property.listing`, `c2p.brokerage.mandate` | S3 |
| `x_property_requirement` | `c2p.property.requirement` | S3 |
| `x_brokerage_transaction` | `c2p.brokerage.transaction` | S3 |
| `x_commission_entitlement`, `x_commission_split` | `c2p.commission.entitlement`, `c2p.commission.split` | S3 |
| `x_unit_pricing_scenario` | `c2p.unit.pricing.scenario` | S3 |
| `x_salary_transfer_batch`, `x_salary_transfer_line` | `c2p.salary.transfer.batch`, `.line` | S4 |
| `x_employee_letter_request` | `c2p.employee.letter.request` | S4 |
| (IFRS 16) | `c2p.lease.accounting` | S4 |

Three BRD proposals are **deliberately not custom models**:

- `x_employee_number` → `hr.employee.barcode` or a plain field on `hr.employee`;
  the BRD offers both and standard is enough.
- Payroll objects → `hr.payslip.run`, `hr.payslip`, `hr.payslip.line` as the BRD
  maps them. Standard Odoo Payroll, not a parallel model.
- `x_routing_code`, `x_payroll_identifier` → fields on `res.partner.bank` and
  `hr.employee`, not a new object.

---

## 4. Rules that apply to every field

From §8.3.4's cross-template services and §8.4:

- Every model holding money or company data carries `company_id` with
  `_check_company_auto = True` and a multi-company record rule.
- Every posted revenue, expense, deposit, receivable, payable and bank line
  carries company, partner, account, currency, the **building analytic account**
  and unit/lease analytic dimensions where applicable.
- Identity, bank and salary fields are restricted, masked on export, and their
  export is logged. Creation and change of bank details requires maker-checker.
- Forecast and scenario values are a **distinct data type and never post** to
  the ledger.
- Import staging retains template ID, workbook, worksheet, source row, batch,
  uploader, validation result, target model, target record and rejection reason.

---

## 5. As-built fields

<!-- BEGIN GENERATED: as-built fields -->

<!-- Generated by tools/gen_data_dictionary.py. Do not edit by hand.
     On a merge conflict here, do NOT resolve it line by line: keep
     either side, run `python tools/gen_data_dictionary.py`, and commit
     the result. The CI gate verifies this section matches the source. -->

Generated by `tools/gen_data_dictionary.py` from the module source. Do not edit between the markers — edit the field definition and regenerate.

**On a merge conflict in this section**, do not resolve it line by line: keep either side, re-run the generator, and commit that. Two branches that each add a field both rewrite this file, so conflicts here are routine and never meaningful.

**39 models, 780 fields** as built today.

### `account.move`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_building_id` | Building | Many2one |  |  | c2p.building |  |  |
| `c2p_head_lease_id` | Head Lease | Many2one |  |  | c2p.head.lease |  |  |
| `c2p_instalment_date` | Instalment | Date |  |  |  |  |  |
| `c2p_instrument_id` | Schedule Line | Many2one |  |  | account.payment |  |  |
| `c2p_is_deposit` | Security Deposit | Boolean |  |  |  |  |  |
| `c2p_lease_id` | Tenancy | Many2one |  |  | c2p.lease |  |  |

### `account.payment`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `bounce_charge` |  | Monetary |  |  |  |  |  |
| `bounce_reason` |  | Char |  |  |  |  |  |
| `bounced_date` |  | Date |  |  |  |  |  |
| `building_id` |  | Many2one |  |  | related: lease_id.building_id |  |  |
| `cheque_bank` | Drawn On | Char |  |  |  |  |  |
| `cheque_no` | Cheque No. | Char |  |  |  |  |  |
| `collection_alert` | Needs Attention | Char |  |  |  | _compute_collection (not stored) |  |
| `collection_bucket` | Bucket | Selection |  |  | missing, overdue, due_soon, later, bounced, settled, closed | _compute_collection (not stored) |  |
| `collection_tone` |  | Selection |  |  | ok, warn, critical | _compute_collection (not stored) |  |
| `custody_event_ids` | Custody Trail | One2many |  |  | c2p.cheque.custody.event |  |  |
| `custody_since` |  | Datetime |  |  |  | _compute_custody (stored) |  |
| `custody_user_id` | Held By | Many2one |  |  | res.users | _compute_custody (stored) |  |
| `days_to_maturity` | Days | Integer |  |  |  | _compute_collection (not stored) |  |
| `deposited_on` |  | Date |  |  |  |  |  |
| `drawer_partner_id` | Drawer | Many2one |  |  | res.partner |  |  |
| `funds_label` | Funds | Char |  |  |  | _compute_funds_label (not stored) |  |
| `has_bounced` | Ever Bounced | Boolean |  |  |  |  |  |
| `head_lease_id` | Head Lease | Many2one |  |  | c2p.head.lease |  |  |
| `hold_request_ids` | Hold Requests | One2many |  |  | c2p.cheque.hold.request |  |  |
| `instalment_invoice_ids` | Instalment Invoices | One2many |  |  | account.move |  |  |
| `is_landlord_cheque` |  | Boolean |  |  |  | _compute_is_landlord_cheque (stored) |  |
| `is_on_hold` |  | Boolean |  |  |  | _compute_is_on_hold (stored) |  |
| `is_owner_funds` | Owner Funds | Boolean |  |  |  | _compute_payee (stored) |  |
| `is_pdc` | Post-Dated Cheque | Boolean |  |  |  | _compute_is_pdc (stored) |  |
| `is_third_party` |  | Boolean |  |  |  | _compute_third_party (stored) |  |
| `lease_id` | Lease | Many2one |  |  | c2p.lease |  |  |
| `maturity_date` |  | Date |  |  |  |  |  |
| `operating_model` | Operating Model | Selection |  |  | related: building_id.operating_model |  |  |
| `original_due_date` |  | Date |  |  |  | _compute_is_on_hold (stored) |  |
| `owner_deposit_bank_id` | Deposited Into | Many2one |  |  | res.partner.bank |  |  |
| `payee_partner_id` | Payee | Many2one |  |  | res.partner | _compute_payee (stored) |  |
| `pdc_state` | Cheque Status | Selection |  | held | dynamic |  | yes |
| `replacement_payment_id` | Replaced By | Many2one |  |  | account.payment |  |  |
| `unit_id` |  | Many2one |  |  | related: lease_id.unit_id |  |  |

### `approval.request`

extension of a standard model — `c2p_property_approvals`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_linked_label` | Raised From | Char |  |  |  | _compute_c2p_linked_label (not stored) |  |

### `c2p.approval.linked.mixin`

custom model — `c2p_property_approvals`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `approval_request_id` | Approval Request | Many2one |  |  | approval.request |  |  |
| `approval_request_status` | Approval Status | Selection |  |  | related: approval_request_id.request_status |  |  |

### `c2p.bank.facility`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `active` |  | Boolean |  | True |  |  |  |
| `available_amount` |  | Monetary |  |  |  | _compute_available (stored) |  |
| `bank_id` | Bank | Many2one | yes |  | res.partner |  |  |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `facility_type` |  | Selection | yes | overdraft | overdraft, cheque_discounting, term_loan, guarantee, other |  |  |
| `journal_id` |  | Many2one |  |  | account.journal |  |  |
| `limit_amount` | Limit | Monetary | yes |  |  |  |  |
| `name` |  | Char | yes |  |  |  |  |
| `review_date` |  | Date |  |  |  |  |  |
| `utilisation_pct` | Utilised % | Float |  |  |  | _compute_available (stored) |  |
| `utilised_amount` | Utilised | Monetary |  |  |  |  |  |

### `c2p.building`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `active` |  | Boolean |  | True |  |  |  |
| `addendum_commercial` | Tenancy Addendum (Commercial) | Html |  |  |  |  |  |
| `addendum_residential` | Tenancy Addendum (Residential) | Html |  |  |  |  |  |
| `amenities` | Amenities | Text |  |  |  |  |  |
| `analytic_account_id` | Analytic Account | Many2one |  |  | account.analytic.account |  |  |
| `breakeven_occupancy` | Break-even Occupancy % | Float |  |  |  | _compute_head_lease (not stored) |  |
| `city` |  | Char |  | Dubai |  |  |  |
| `code` |  | Char | yes |  |  |  |  |
| `commercial_unit_count` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `commercial_variance` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `community` |  | Char |  |  |  |  |  |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `contracted_rent` | Contracted Annual Rent | Monetary |  |  |  | _compute_unit_stats (stored) |  |
| `coverage_ratio` | Coverage | Float |  |  |  | _compute_head_lease (not stored) |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `declared_commercial_units` | Declared Commercial Units | Integer |  |  |  |  |  |
| `declared_residential_units` | Declared Residential Units | Integer |  |  |  |  |  |
| `declared_unit_count` | Declared Units | Integer |  |  |  | _compute_declared (stored) |  |
| `dld_owner_no` | Owner No. (DLD) | Char |  |  |  |  |  |
| `expected_cash_gap` | Expected Cash Gap | Monetary |  |  |  | _compute_head_lease (not stored) |  |
| `gross_margin` |  | Monetary |  |  |  | _compute_head_lease (not stored) |  |
| `handover_condition` | Handover Condition | Selection |  |  | shell, fitted, furnished |  |  |
| `handover_date` | Handed Over On | Date |  |  |  |  |  |
| `head_lease_cost` | Landlord Cost Per Year | Monetary |  |  |  | _compute_head_lease (not stored) |  |
| `head_lease_id` | Current Head Lease | Many2one |  |  | c2p.head.lease | _compute_head_lease (not stored) |  |
| `head_lease_ids` | Head Leases | One2many |  |  | c2p.head.lease |  |  |
| `makani_no` | Makani No. | Char |  |  |  |  |  |
| `managed_rent` | Rent Administered for the Owner | Monetary |  |  |  | _compute_unit_stats (stored) |  |
| `management_end_date` | Management Contract End | Date |  |  |  |  |  |
| `management_fee` | Management Fee | Monetary |  |  |  | _compute_owner_statement (stored) |  |
| `management_fee_pct` | Management Fee % | Float |  |  |  |  | yes |
| `management_start_date` | Management Contract Start | Date |  |  |  |  |  |
| `municipality_no` | Municipality No. | Char |  |  |  |  | yes |
| `name` |  | Char | yes |  |  |  | yes |
| `net_to_owner` | Net Remitted To Owner | Monetary |  |  |  | _compute_owner_statement (stored) |  |
| `never_let_count` | Empty, Never Let | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `occupancy_rate` | Occupancy % | Float |  |  |  | _compute_unit_stats (stored) |  |
| `occupied_count` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `operating_cost_ids` | Operating Costs | One2many |  |  | c2p.operating.cost.line |  |  |
| `operating_model` |  | Selection | yes | head_lease | dynamic |  | yes |
| `owner_id` | Landlord | Many2one | yes |  | res.partner |  | yes |
| `plot_no` | Plot No. | Char |  |  |  |  | yes |
| `portfolio_alert` | Needs Attention | Char |  |  |  | _compute_portfolio_alert (not stored) |  |
| `portfolio_money` |  | Monetary |  |  |  | _compute_portfolio_money (not stored) |  |
| `portfolio_money_display` | Card Figure | Char |  |  |  | _compute_portfolio_money (not stored) |  |
| `portfolio_money_label` |  | Char |  |  |  | _compute_portfolio_money (not stored) |  |
| `portfolio_tone` |  | Selection |  |  | ok, warn, critical | _compute_portfolio_alert (not stored) |  |
| `potential_rent` | Market Rent of All Units | Monetary |  |  |  | _compute_unit_stats (stored) |  |
| `residential_unit_count` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `residential_variance` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `street` |  | Char |  |  |  |  |  |
| `unit_count` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `unit_ids` | Units | One2many |  |  | c2p.unit |  |  |
| `unit_variance` | Variance | Integer |  |  |  | _compute_unit_stats (stored) |  |
| `units_reconciled` |  | Boolean |  |  |  | _compute_unit_stats (stored) |  |
| `vacancy_loss` | Vacancy Loss To Date | Monetary |  |  |  | _compute_unit_stats (stored) |  |
| `vacant_count` |  | Integer |  |  |  | _compute_unit_stats (stored) |  |

### `c2p.ceo.dashboard`

custom model — `c2p_ceo_command_center`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `active_lease_count` |  | Integer |  |  |  | _compute_leases (not stored) |  |
| `avg_rent_per_sqft` | Rent per sq ft | Float |  |  |  | _compute_portfolio (not stored) |  |
| `avg_rent_per_unit` | Average Rent | Monetary |  |  |  | _compute_portfolio (not stored) |  |
| `bounce_rate` | Bounce Rate % | Float |  |  |  | _compute_cheques (not stored) |  |
| `breakeven_occupancy` | Break-even Occupancy % | Float |  |  |  | _compute_underwriting (not stored) |  |
| `building_count` |  | Integer |  |  |  | _compute_portfolio (not stored) |  |
| `buildings_below_cost` | Buildings Below Cost | Integer |  |  |  | _compute_underwriting (not stored) |  |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `contracted_rent` |  | Monetary |  |  |  | _compute_portfolio (not stored) |  |
| `coverage_ratio` | Coverage | Float |  |  |  | _compute_underwriting (not stored) |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `date_from` |  | Date | yes | lambda self: fields.Date.context_today(self).replace(month=1, day=1) |  |  |  |
| `date_to` |  | Date | yes | fields.Date.context_today |  |  |  |
| `expected_cash_gap` | Expected Cash Gap | Monetary |  |  |  | _compute_underwriting (not stored) |  |
| `expiring_30` | Within 30 Days | Integer |  |  |  | _compute_leases (not stored) |  |
| `expiring_60` | 31-60 Days | Integer |  |  |  | _compute_leases (not stored) |  |
| `expiring_90` | 61-90 Days | Integer |  |  |  | _compute_leases (not stored) |  |
| `expiring_lease_count` | Expiring in 90 Days | Integer |  |  |  | _compute_leases (not stored) |  |
| `expiring_rent` | Rent at Risk | Monetary |  |  |  | _compute_leases (not stored) |  |
| `facility_available` | Headroom | Monetary |  |  |  | _compute_cash (not stored) |  |
| `facility_limit` | Facility Limit | Monetary |  |  |  | _compute_cash (not stored) |  |
| `facility_utilisation` | Facilities Used % | Float |  |  |  | _compute_cash (not stored) |  |
| `funding_gap` |  | Monetary |  |  |  | _compute_cash (not stored) |  |
| `gross_margin` |  | Monetary |  |  |  | _compute_underwriting (not stored) |  |
| `head_lease_cost` | Committed to Landlords | Monetary |  |  |  | _compute_underwriting (not stored) |  |
| `landlord_bounced_count` | Our Cheques Bounced | Integer |  |  |  | _compute_landlord_cheques (not stored) |  |
| `landlord_due_30` | Due in 30 Days | Monetary |  |  |  | _compute_landlord_cheques (not stored) |  |
| `landlord_due_90` | Due in 90 Days | Monetary |  |  |  | _compute_landlord_cheques (not stored) |  |
| `landlord_outstanding` | Issued, Not Cleared | Monetary |  |  |  | _compute_landlord_cheques (not stored) |  |
| `lease_at_risk_rate` | Portfolio at Risk % | Float |  |  |  | _compute_leases (not stored) |  |
| `margin_pct` | Margin % | Float |  |  |  | _compute_underwriting (not stored) |  |
| `net_position_90` | Net 90-Day Position | Monetary |  |  |  | _compute_cash (not stored) |  |
| `never_let_count` | Empty, Never Let | Integer |  |  |  | _compute_underwriting (not stored) |  |
| `occupancy_rate` | Occupancy % | Float |  |  |  | _compute_portfolio (not stored) |  |
| `occupied_count` |  | Integer |  |  |  | _compute_portfolio (not stored) |  |
| `overdue_receivable` | Overdue | Monetary |  |  |  | _compute_income (not stored) |  |
| `pdc_bounced_amount` | Bounced | Monetary |  |  |  | _compute_cheques (not stored) |  |
| `pdc_bounced_count` |  | Integer |  |  |  | _compute_cheques (not stored) |  |
| `pdc_cleared_amount` | Cleared | Monetary |  |  |  | _compute_cheques (not stored) |  |
| `pdc_cleared_count` |  | Integer |  |  |  | _compute_cheques (not stored) |  |
| `pdc_deposited_amount` | Deposited | Monetary |  |  |  | _compute_cheques (not stored) |  |
| `pdc_deposited_count` |  | Integer |  |  |  | _compute_cheques (not stored) |  |
| `pdc_ever_bounced_count` | Ever Bounced | Integer |  |  |  | _compute_cheques (not stored) |  |
| `pdc_expected_amount` | Cheques Expected | Monetary |  |  |  | _compute_cheques (not stored) |  |
| `pdc_expected_count` |  | Integer |  |  |  | _compute_cheques (not stored) |  |
| `pdc_held_amount` | Cheques in Hand | Monetary |  |  |  | _compute_cheques (not stored) |  |
| `pdc_held_count` |  | Integer |  |  |  | _compute_cheques (not stored) |  |
| `rent_invoiced` |  | Monetary |  |  |  | _compute_income (not stored) |  |
| `tenant_inflow_90` | Tenant Cheques In | Monetary |  |  |  | _compute_cash (not stored) |  |
| `unit_count` |  | Integer |  |  |  | _compute_portfolio (not stored) |  |
| `vacancy_loss` | Vacancy Loss To Date | Monetary |  |  |  | _compute_underwriting (not stored) |  |
| `vacant_count` |  | Integer |  |  |  | _compute_portfolio (not stored) |  |
| `vacant_market_rent` | Revenue Foregone | Monetary |  |  |  | _compute_portfolio (not stored) |  |

### `c2p.cheque.custody.event`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `acknowledged` |  | Boolean |  |  |  |  |  |
| `acknowledgement_note` |  | Text |  |  |  |  |  |
| `company_id` |  | Many2one |  |  | related: payment_id.company_id |  |  |
| `counterparty_id` | Counterparty | Many2one |  |  | res.partner |  |  |
| `event` |  | Selection | yes |  | dynamic |  |  |
| `from_state` |  | Char | yes |  |  |  |  |
| `lease_id` | Tenancy | Many2one |  |  | related: payment_id.lease_id |  |  |
| `occurred_on` |  | Datetime | yes | fields.Datetime.now |  |  |  |
| `payment_id` | Cheque | Many2one | yes |  | account.payment |  |  |
| `to_state` |  | Char | yes |  |  |  |  |
| `user_id` | Recorded By | Many2one | yes | lambda self: self.env.user | res.users |  |  |

### `c2p.cheque.hold.request`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `company_id` |  | Many2one |  |  | related: payment_id.company_id |  |  |
| `currency_id` |  | Many2one |  |  | related: payment_id.currency_id |  |  |
| `days_postponed` |  | Integer |  |  |  | _compute_days_postponed (stored) |  |
| `decided_by_id` | Decided By | Many2one |  |  | res.users |  | yes |
| `decision_date` |  | Datetime |  |  |  |  |  |
| `decision_note` |  | Text |  |  |  |  |  |
| `lease_id` | Tenancy | Many2one |  |  | related: payment_id.lease_id |  |  |
| `new_date` | Requested New Date | Date | yes |  |  |  | yes |
| `original_date` | Original Due Date | Date | yes |  |  |  |  |
| `payment_id` | Cheque | Many2one | yes |  | account.payment |  | yes |
| `penalty_amount` |  | Monetary |  | 0.0 |  |  |  |
| `reason` |  | Text | yes |  |  |  |  |
| `request_date` |  | Date | yes | fields.Date.context_today |  |  | yes |
| `requested_by_id` | Requested By | Many2one |  |  | res.users |  |  |
| `state` |  | Selection | yes | requested | dynamic |  | yes |

### `c2p.cheque.undertaking`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `approved_by_id` | Decided By | Many2one |  |  | res.users |  | yes |
| `cheque_count` |  | Integer |  |  |  | _compute_cheque_ids (not stored) |  |
| `cheque_ids` | Cheques Covered | Many2many |  |  | account.payment | _compute_cheque_ids (not stored) |  |
| `company_id` |  | Many2one |  |  | related: lease_id.company_id |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `decision_date` |  | Datetime |  |  |  |  |  |
| `decision_note` |  | Text |  |  |  |  |  |
| `drawer_account_reference` | Account Reference | Char |  |  |  |  |  |
| `drawer_bank` | Payer's Bank | Char |  |  |  |  | yes |
| `drawer_partner_id` | Payer | Many2one | yes |  | res.partner |  | yes |
| `identity_reference` | Identity Document Reference | Char |  |  |  |  |  |
| `lease_id` | Tenancy | Many2one | yes |  | c2p.lease |  | yes |
| `payer_emirates_id` | Payer's Emirates ID | Binary |  |  |  |  |  |
| `payer_passport` | Payer's Passport | Binary |  |  |  |  |  |
| `payer_visa` | Payer's UAE Visa | Binary |  |  |  |  |  |
| `relationship` |  | Selection | yes |  | dynamic |  | yes |
| `relationship_note` |  | Char |  |  |  |  |  |
| `responsibility_accepted` | Responsibility Accepted | Boolean |  |  |  |  |  |
| `responsibility_note` |  | Text |  |  |  |  |  |
| `signed_date` |  | Date |  |  |  |  |  |
| `state` |  | Selection | yes | draft | dynamic |  | yes |
| `submit_date` |  | Date | yes | fields.Date.context_today |  |  |  |
| `submitted_by_id` | Submitted By | Many2one |  |  | res.users |  |  |
| `tenant_id` | Tenant | Many2one |  |  | related: lease_id.tenant_id |  |  |
| `undertaking_signed` | Signed Undertaking Held | Boolean |  |  |  |  | yes |

### `c2p.document.check`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `attachment_ids` | Copies | Many2many |  |  | ir.attachment |  |  |
| `category` |  | Char |  |  | related: requirement_id.category |  |  |
| `company_id` |  | Many2one |  |  | res.company | _compute_company_id (stored) |  |
| `expires_on` |  | Date |  |  |  |  |  |
| `lease_id` |  | Many2one |  |  | c2p.lease |  |  |
| `level` |  | Integer |  |  |  | _compute_level (stored) |  |
| `mandatory` |  | Boolean |  |  | related: requirement_id.mandatory |  |  |
| `note` |  | Text |  |  |  |  |  |
| `opportunity_id` |  | Many2one |  |  | c2p.property.opportunity |  |  |
| `received_by_id` | Received By | Many2one |  |  | res.users |  |  |
| `received_on` |  | Datetime |  |  |  |  |  |
| `requirement_id` |  | Many2one | yes |  | c2p.document.requirement |  |  |
| `sequence` |  | Integer |  |  | related: requirement_id.sequence |  |  |
| `stage` |  | Selection |  |  | related: requirement_id.stage |  |  |
| `state` |  | Selection | yes | required | dynamic |  | yes |
| `subject` |  | Selection |  |  | related: requirement_id.subject |  |  |
| `verified_by_id` | Verified By | Many2one |  |  | res.users |  |  |
| `verified_on` |  | Datetime |  |  |  |  |  |
| `waiver_approved_by_id` | Waiver Approved By | Many2one |  |  | res.users |  |  |
| `waiver_reason` |  | Text |  |  |  |  |  |

### `c2p.document.requirement`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `active` |  | Boolean |  | True |  |  |  |
| `applies_to` |  | Selection | yes | all | dynamic |  |  |
| `category` |  | Char |  |  |  |  |  |
| `code` |  | Char | yes |  |  |  |  |
| `company_id` |  | Many2one |  |  | res.company |  |  |
| `mandatory` |  | Boolean |  | True |  |  |  |
| `name` |  | Char | yes |  |  |  |  |
| `note` | What Is Needed | Text |  |  |  |  |  |
| `sequence` |  | Integer |  | 10 |  |  |  |
| `stage` | Needed By | Selection | yes | takeover | dynamic |  |  |
| `subject` |  | Selection |  |  | dynamic | _compute_subject (stored) |  |

### `c2p.handover.snag`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `building_id` |  | Many2one |  |  | related: opportunity_id.building_id |  |  |
| `company_id` |  | Many2one |  |  | related: opportunity_id.company_id |  |  |
| `location` | Where | Char |  |  |  |  |  |
| `name` | What Is Wrong | Char | yes |  |  |  | yes |
| `opportunity_id` |  | Many2one | yes |  | c2p.property.opportunity |  |  |
| `raised_by_id` | Raised By | Many2one |  |  | res.users |  |  |
| `raised_on` |  | Date |  |  |  |  |  |
| `resolution_note` | How It Was Put Right | Char |  |  |  |  |  |
| `resolved_by_id` | Resolved By | Many2one |  |  | res.users |  |  |
| `resolved_on` |  | Date |  |  |  |  |  |
| `state` |  | Selection | yes | open | dynamic |  | yes |
| `unit_id` | Unit | Many2one |  |  | c2p.unit |  |  |

### `c2p.head.lease`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `activation_blockers` | Still Missing | Char |  |  |  | _compute_activation (not stored) |  |
| `agreement_ref` | Agreement Reference | Char |  |  |  |  | yes |
| `annual_amount` | Annual Amount Payable | Monetary | yes |  |  |  | yes |
| `annualised_cost` | Annual Cost After Grace | Monetary |  |  |  | _compute_term (stored) |  |
| `bill_count` |  | Integer |  |  |  | _compute_bill_count (not stored) |  |
| `breakeven_occupancy` | Break-even Occupancy % | Float |  |  |  | _compute_margin (stored) |  |
| `building_id` |  | Many2one | yes |  | c2p.building |  | yes |
| `cheque_count` | Paid In | Selection | yes | DEFAULT_LANDLORD_CHEQUES | dynamic |  |  |
| `cheque_count_issued` |  | Integer |  |  |  | _compute_cheque_position (not stored) |  |
| `collection_party` | Rent Collected In The Name Of | Selection |  |  | dynamic |  | yes |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `contracted_rent` | Contracted Tenant Rent | Monetary |  |  | related: building_id.contracted_rent |  |  |
| `contracting_party` | Tenancy Contracts Signed By | Selection |  |  | dynamic |  | yes |
| `coverage_ratio` | Coverage | Float |  |  |  | _compute_margin (stored) |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `date_end` |  | Date | yes |  |  |  | yes |
| `date_signed` | Signed On | Date |  |  |  |  | yes |
| `date_start` |  | Date | yes | fields.Date.context_today |  |  | yes |
| `ejari_date` | Ejari Registered On | Date |  |  |  |  |  |
| `ejari_no` | Ejari No. | Char |  |  |  |  | yes |
| `escalation_pct` | Escalation % | Float |  |  |  |  |  |
| `free_period_days` | Rent-Free Days | Integer |  |  |  | _compute_free_period_days (stored) |  |
| `grace_months` | Rent-Free Months | Float |  |  |  |  |  |
| `gross_margin` |  | Monetary |  |  |  | _compute_margin (stored) |  |
| `instalment_amount` |  | Monetary |  |  |  | _compute_instalment (stored) |  |
| `insurance_expiry` | Insurance Expires | Date |  |  |  |  | yes |
| `is_activatable` |  | Boolean |  |  |  | _compute_activation (not stored) |  |
| `landlord_bank_id` | Landlord Bank Account | Many2one |  |  | res.partner.bank |  |  |
| `landlord_id` | Landlord | Many2one | yes |  | res.partner |  | yes |
| `margin_pct` | Margin % | Float |  |  |  | _compute_margin (stored) |  |
| `may_appoint_legal` | May Appoint Legal Representatives | Boolean |  |  |  |  |  |
| `may_place_signage` | May Market And Place Signage | Boolean |  | True |  |  |  |
| `may_pursue_arrears` | May Pursue Arrears | Boolean |  | True |  |  |  |
| `may_register_ejari` | May Register Ejari | Boolean |  | True |  |  |  |
| `move_ids` | Landlord Bills | One2many |  |  | account.move |  |  |
| `name` |  | Char |  | New |  |  |  |
| `outstanding_amount` | Still to Clear | Monetary |  |  |  | _compute_cheque_position (not stored) |  |
| `paid_amount` | Cleared | Monetary |  |  |  | _compute_cheque_position (not stored) |  |
| `payment_ids` | Landlord Cheques | One2many |  |  | account.payment |  |  |
| `potential_rent` | Market Rent of All Units | Monetary |  |  | related: building_id.potential_rent |  |  |
| `recognition_start` | Rent Charged From | Date |  |  |  |  | yes |
| `renewal_ids` | Renewed By | One2many |  |  | c2p.head.lease |  |  |
| `renewal_of_id` | Renewal Of | Many2one |  |  | c2p.head.lease |  |  |
| `security_deposit` |  | Monetary |  |  |  |  |  |
| `state` |  | Selection | yes | draft | draft, active, expired, terminated |  | yes |
| `sublease_permitted` | Subleasing Permitted | Boolean |  |  |  |  |  |
| `term_months` | Term (Months) | Float |  |  |  | _compute_term (stored) |  |

### `c2p.landlord.cheque.line`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `amount` |  | Monetary | yes |  |  |  |  |
| `cheque_no` | Cheque No. | Char |  |  |  |  |  |
| `currency_id` |  | Many2one |  |  | related: wizard_id.currency_id |  |  |
| `maturity_date` |  | Date | yes |  |  |  |  |
| `wizard_id` |  | Many2one | yes |  | c2p.landlord.cheque.register |  |  |

### `c2p.landlord.cheque.register`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `company_id` |  | Many2one |  |  | related: head_lease_id.company_id |  |  |
| `currency_id` |  | Many2one |  |  | related: head_lease_id.currency_id |  |  |
| `first_cheque_no` | First Cheque No. | Char |  |  |  |  |  |
| `first_maturity` |  | Date | yes |  |  |  |  |
| `head_lease_id` |  | Many2one | yes |  | c2p.head.lease |  |  |
| `journal_id` |  | Many2one | yes |  | account.journal |  |  |
| `line_ids` |  | One2many |  |  | c2p.landlord.cheque.line |  |  |
| `standing_note` |  | Char |  |  |  | _compute_standing_note (not stored) |  |

### `c2p.lease`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `annual_rent` |  | Monetary | yes |  |  |  | yes |
| `below_floor_approved` | Below-Floor Rent Approved | Boolean |  |  |  |  | yes |
| `building_id` |  | Many2one |  |  | related: unit_id.building_id |  |  |
| `cheque_count` | Payment Cheques | Selection | yes | 4 | 1, 2, 3, 4, 6, 12 |  |  |
| `cheque_cover` | Rent Covered by Cheques | Monetary |  |  |  | _compute_cheque_cover (stored) |  |
| `cheque_exception_count` |  | Integer |  |  |  | _compute_cheque_exceptions (not stored) |  |
| `cheque_exception_ids` | Cheque Exceptions | One2many |  |  | c2p.lease.cheque.exception |  |  |
| `cheque_shortfall` |  | Monetary |  |  |  | _compute_cheque_cover (stored) |  |
| `cheques_complete` |  | Boolean |  |  |  | _compute_cheque_cover (stored) |  |
| `cheques_expected` |  | Integer |  |  |  | _compute_cheque_cover (stored) |  |
| `cheques_received` |  | Integer |  |  |  | _compute_cheque_cover (stored) |  |
| `commission` |  | Monetary |  |  |  |  |  |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `date_end` |  | Date | yes |  |  |  | yes |
| `date_start` |  | Date | yes | fields.Date.context_today |  |  | yes |
| `days_to_expiry` |  | Integer |  |  |  | _compute_days_to_expiry (not stored) |  |
| `deposit_received` | Deposit Held | Monetary |  |  |  | _compute_billing (not stored) |  |
| `dewa_no` | DEWA Premise No. | Char |  |  |  |  |  |
| `document_check_ids` | Tenant File | One2many |  |  | c2p.document.check |  |  |
| `documents_outstanding` |  | Char |  |  |  | _compute_documents_outstanding (not stored) |  |
| `ejari_date` | Ejari Registered On | Date |  |  |  |  |  |
| `ejari_no` | Ejari No. | Char |  |  |  |  | yes |
| `event_count` |  | Integer |  |  |  | _compute_events (not stored) |  |
| `event_ids` | Events | One2many |  |  | c2p.tenancy.event |  |  |
| `floor_rent` | Unit Floor Rent | Monetary |  |  | related: unit_id.floor_rent |  |  |
| `has_open_cheque_exception` |  | Boolean |  |  |  | _compute_cheque_exceptions (not stored) |  |
| `instalment_amount` |  | Monetary |  |  |  | _compute_instalment (stored) |  |
| `invoice_count` |  | Integer |  |  |  | _compute_billing (not stored) |  |
| `invoice_ids` | Invoices | One2many |  |  | account.move |  |  |
| `is_commercial` |  | Boolean |  |  |  | _compute_is_commercial (stored) |  |
| `keys_handed_over_by_id` | Keys Handed Over By | Many2one |  |  | res.users |  |  |
| `keys_handed_over_on` | Keys Handed Over | Date |  |  |  |  | yes |
| `lead_id` | Enquiry | Many2one |  |  | crm.lead |  |  |
| `moveout_count` |  | Integer |  |  |  | _compute_moveout_count (not stored) |  |
| `moveout_ids` | Move-Outs | One2many |  |  | c2p.lease.moveout |  |  |
| `name` |  | Char |  | New |  |  |  |
| `open_adverse_event_count` |  | Integer |  |  |  | _compute_events (not stored) |  |
| `operating_model` | Operating Model | Selection |  |  | related: building_id.operating_model |  |  |
| `owner_id` | Landlord | Many2one |  |  | related: building_id.owner_id |  |  |
| `payment_ids` | Cheques | One2many |  |  | account.payment |  |  |
| `pdc_count` |  | Integer |  |  |  | _compute_pdc (not stored) |  |
| `pdc_pending` | Cheques Outstanding | Monetary |  |  |  | _compute_pdc (not stored) |  |
| `renewed_from_id` |  | Many2one |  |  | c2p.lease |  |  |
| `security_deposit` |  | Monetary |  |  |  |  |  |
| `state` |  | Selection | yes | draft | dynamic |  | yes |
| `subscription_id` | Rent Subscription | Many2one |  |  | sale.order |  |  |
| `subscriptions_available` |  | Boolean |  |  |  | _compute_subscriptions_available (not stored) |  |
| `tenant_id` | Tenant | Many2one | yes |  | res.partner |  | yes |
| `tenant_kind` | Tenant Is | Selection | yes |  | individual, company | _compute_tenant_kind (stored) | yes |
| `undertaking_ids` | Third-Party Undertakings | One2many |  |  | c2p.cheque.undertaking |  |  |
| `unit_id` |  | Many2one | yes |  | c2p.unit |  | yes |

### `c2p.lease.cheque.exception`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `activation_date` |  | Datetime |  |  |  |  |  |
| `approval_date` |  | Datetime |  |  |  |  |  |
| `approved_by_id` | Decided By | Many2one |  |  | res.users |  | yes |
| `company_id` |  | Many2one |  |  | related: lease_id.company_id |  |  |
| `conditions` |  | Text | yes |  |  |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `deadline` |  | Date | yes |  |  |  | yes |
| `decision_note` |  | Text |  |  |  |  |  |
| `expected_cheque_count` |  | Integer |  |  |  |  |  |
| `is_overdue` |  | Boolean |  |  |  | _compute_outstanding (not stored) |  |
| `lease_id` |  | Many2one | yes |  | c2p.lease |  | yes |
| `missing_amount` |  | Monetary |  |  |  |  |  |
| `missing_cheque_count` |  | Integer |  |  |  |  |  |
| `outstanding_amount` |  | Monetary |  |  |  | _compute_outstanding (not stored) |  |
| `outstanding_cheque_count` |  | Integer |  |  |  | _compute_outstanding (not stored) |  |
| `reason` |  | Text | yes |  |  |  |  |
| `received_cheque_count` |  | Integer |  |  |  |  |  |
| `requested_by_id` | Requested By | Many2one | yes | lambda self: self.env.user | res.users |  |  |
| `responsible_user_id` | Responsible | Many2one | yes |  | res.users |  | yes |
| `state` |  | Selection | yes | draft | dynamic |  | yes |
| `tenant_id` |  | Many2one |  |  | related: lease_id.tenant_id |  |  |
| `unit_id` |  | Many2one |  |  | related: lease_id.unit_id |  |  |

### `c2p.lease.moveout`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `accounting_posted` | Credit Notes And Charges Posted | Boolean |  |  |  |  | yes |
| `building_id` |  | Many2one |  |  | related: lease_id.building_id |  |  |
| `company_id` |  | Many2one |  |  | related: lease_id.company_id |  |  |
| `completed_by_id` | Closed By | Many2one |  |  | res.users |  |  |
| `completed_on` |  | Datetime |  |  |  |  |  |
| `completion_blockers` | Still Open | Char |  |  |  | _compute_completion_blockers (not stored) |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `deposit_held` |  | Monetary |  |  |  |  |  |
| `dewa_clearance` | DEWA Clearance Received | Boolean |  |  |  |  | yes |
| `dues_by_id` | Dues Calculated By | Many2one |  |  | res.users |  |  |
| `inspected_by_id` | Inspected By | Many2one |  |  | res.users |  |  |
| `inspection_approved_by_id` | Inspection Approved By | Many2one |  |  | res.users |  | yes |
| `inspection_approved_on` |  | Datetime |  |  |  |  |  |
| `inspection_date` |  | Date |  |  |  |  | yes |
| `inspection_notes` |  | Text |  |  |  |  |  |
| `keys_returned` |  | Boolean |  |  |  |  | yes |
| `lease_id` |  | Many2one | yes |  | c2p.lease |  | yes |
| `maintenance_charges` |  | Monetary |  |  |  |  |  |
| `move_out_date` |  | Date | yes |  |  |  | yes |
| `outstanding_rent` |  | Monetary |  |  |  |  |  |
| `penalty_amount` |  | Monetary |  |  |  |  |  |
| `penalty_reason` |  | Char |  |  |  |  |  |
| `refund_settled` | Refund Paid Or Balance Collected | Boolean |  |  |  |  | yes |
| `request_channel` |  | Selection | yes | form | dynamic |  |  |
| `request_date` |  | Date | yes | fields.Date.context_today |  |  |  |
| `settlement_amount` |  | Monetary |  |  |  |  |  |
| `settlement_approved_by_id` | Settlement Approved By | Many2one |  |  | res.users |  | yes |
| `settlement_approved_on` |  | Datetime |  |  |  |  |  |
| `settlement_by_id` | Settlement Prepared By | Many2one |  |  | res.users |  |  |
| `state` |  | Selection | yes | requested | dynamic |  | yes |
| `tenant_acknowledged` | Tenant Acknowledgement Received | Boolean |  |  |  |  | yes |
| `tenant_id` |  | Many2one |  |  | related: lease_id.tenant_id |  |  |
| `unit_id` |  | Many2one |  |  | related: lease_id.unit_id |  |  |

### `c2p.lease.renew`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `cheque_count` |  | Selection |  |  | related: lease_id.cheque_count |  |  |
| `currency_id` |  | Many2one |  |  | related: lease_id.currency_id |  |  |
| `current_rent` | Current Rent | Monetary |  |  | related: lease_id.annual_rent |  |  |
| `date_end` |  | Date | yes |  |  |  |  |
| `date_start` |  | Date | yes |  |  |  |  |
| `increase_pct` | Increase % | Float |  |  |  | _compute_increase (not stored) |  |
| `lease_id` |  | Many2one | yes |  | c2p.lease |  |  |
| `new_rent` |  | Monetary | yes |  |  |  |  |
| `rera_warning` |  | Char |  |  |  | _compute_increase (not stored) |  |

### `c2p.lease.terminate`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `currency_id` |  | Many2one |  |  | related: lease_id.currency_id |  |  |
| `date_termination` |  | Date | yes | fields.Date.context_today |  |  |  |
| `deduction` | Deductions | Monetary |  |  |  |  |  |
| `deduction_reason` |  | Char |  |  |  |  |  |
| `deposit_held` | Deposit Held | Monetary |  |  | related: lease_id.deposit_received |  |  |
| `lease_id` |  | Many2one | yes |  | c2p.lease |  |  |
| `refund_amount` |  | Monetary |  |  |  | _compute_refund (not stored) |  |

### `c2p.operating.cost.line`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `annual_amount` |  | Monetary | yes |  |  |  |  |
| `building_id` |  | Many2one |  |  | c2p.building |  |  |
| `category` |  | Selection | yes | dewa | dynamic |  |  |
| `company_id` |  | Many2one |  | lambda self: self.env.company | res.company |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `note` |  | Char |  |  |  |  |  |
| `opportunity_id` |  | Many2one |  |  | c2p.property.opportunity |  |  |

### `c2p.operating.cost.mixin`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `annual_operating_cost` |  | Monetary |  |  |  | _compute_annual_operating_cost (stored) |  |
| `company_id` |  | Many2one |  | lambda self: self.env.company | res.company |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `target_margin_pct` | Target Margin % | Float |  | DEFAULT_TARGET_MARGIN_PCT |  |  |  |

### `c2p.opportunity.costing.upload`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `opportunity_id` |  | Many2one | yes |  | c2p.property.opportunity |  |  |
| `template_file` | Template | Binary |  |  |  | _compute_template_file (not stored) |  |
| `template_name` |  | Char |  |  |  | _compute_template_file (not stored) |  |
| `upload_file` | Filled-In Workbook | Binary |  |  |  |  |  |
| `upload_name` |  | Char |  |  |  |  |  |

### `c2p.opportunity.unit.generate`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `adding_commercial` | Shops And Offices To Add | Integer |  |  |  | _compute_adding (not stored) |  |
| `adding_residential` | Apartments To Add | Integer |  |  |  | _compute_adding (not stored) |  |
| `line_ids` | Units To Add | One2many |  |  | c2p.opportunity.unit.generate.line |  |  |
| `listed_apartments` | Apartments Listed | Integer |  |  | related: opportunity_id.listed_apartment_count |  |  |
| `listed_shops` | Shops And Offices Listed | Integer |  |  | related: opportunity_id.listed_shop_count |  |  |
| `opportunity_id` |  | Many2one | yes |  | c2p.property.opportunity |  |  |
| `remaining_apartments` | Still To List | Integer |  |  |  | _compute_adding (not stored) |  |
| `remaining_shops` | Still To List (shops) | Integer |  |  |  | _compute_adding (not stored) |  |
| `replace_existing` | Start The List Again | Boolean |  |  |  |  |  |
| `stated_apartments` | Apartments Stated | Integer |  |  | related: opportunity_id.apartment_count |  |  |
| `stated_shops` | Shops And Offices Stated | Integer |  |  | related: opportunity_id.shop_count |  |  |

### `c2p.opportunity.unit.generate.line`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `area_sqft` | Area Each (sq ft) | Float |  |  |  |  |  |
| `balconies` |  | Integer |  |  |  |  |  |
| `bathrooms` |  | Integer |  |  |  |  |  |
| `first_number` |  | Char |  |  |  |  |  |
| `floor` |  | Char |  |  |  |  |  |
| `floors` |  | Integer |  | 1 |  |  |  |
| `kitchen` |  | Selection |  |  | dynamic |  |  |
| `prefix` |  | Char |  |  |  |  |  |
| `quantity` | How Many | Integer |  |  |  |  |  |
| `total` | Units | Integer |  |  |  | _compute_total (not stored) |  |
| `unit_type` |  | Selection | yes |  | dynamic |  |  |
| `wizard_id` |  | Many2one | yes |  | c2p.opportunity.unit.generate |  |  |

### `c2p.pdc.register`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `bank_name` | Drawn On | Char | yes |  |  |  |  |
| `currency_id` |  | Many2one |  |  | related: lease_id.currency_id |  |  |
| `first_cheque_no` |  | Char | yes |  |  |  |  |
| `first_maturity` |  | Date | yes | fields.Date.context_today |  |  |  |
| `journal_id` | PDC Journal | Many2one | yes |  | account.journal | _compute_journal_id (stored) |  |
| `lease_id` |  | Many2one | yes |  | c2p.lease |  |  |
| `line_ids` | Cheques | One2many |  |  | c2p.pdc.register.line |  |  |
| `payee_is_landlord` |  | Boolean |  |  |  | _compute_payee_hint (not stored) |  |
| `payee_partner_id` | Cheques Payable To | Many2one |  |  | res.partner | _compute_payee_hint (not stored) |  |
| `standing_note` |  | Char |  |  |  | _compute_standing_note (not stored) |  |

### `c2p.pdc.register.line`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `amount` |  | Monetary | yes |  |  |  |  |
| `bank_name` | Drawn On | Char |  |  |  |  |  |
| `cheque_no` |  | Char | yes |  |  |  |  |
| `currency_id` |  | Many2one |  |  | related: wizard_id.currency_id |  |  |
| `drawer_partner_id` | Signed By | Many2one |  |  | res.partner |  |  |
| `maturity_date` |  | Date | yes |  |  |  |  |
| `wizard_id` |  | Many2one |  |  | c2p.pdc.register |  |  |

### `c2p.property.opportunity`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `access_cards_received` | Access Cards Received | Integer |  |  |  |  |  |
| `actual_income` | Actual Income (let units) | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `actual_profit` | Actual Profit | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `admin_user_id` | Admin Owner | Many2one |  |  | res.users |  | yes |
| `annual_total_cost` | Total Annual Cost | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `apartment_count` | Apartments | Integer |  |  |  |  |  |
| `approval_status` | Management Decision | Selection |  |  | pending, approved, rejected | _compute_approval_status (stored) |  |
| `approved_by_id` | Approved By | Many2one |  |  | res.users |  |  |
| `approved_on` |  | Datetime |  |  |  |  |  |
| `approver_user_id` | Approver | Many2one |  |  | res.users |  | yes |
| `avg_cost_per_unit` | Average Cost Per Unit | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `avg_rent_per_apartment` | Average Rent Per Apartment | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `breakeven_occupancy` | Break-Even Occupancy % | Float |  |  |  | _compute_breakeven (stored) |  |
| `budget_breakeven_pct` | Break-Even On Budget % | Float |  |  |  | _compute_building_result (not stored) |  |
| `budget_income` | Budgeted Income | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `budget_profit` | Budgeted Profit | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `budget_profit_pct` | Budgeted Profit % | Float |  |  |  | _compute_building_result (not stored) |  |
| `building_configuration` |  | Char |  |  |  |  |  |
| `building_id` |  | Many2one |  |  | c2p.building |  |  |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `contact_email` | Email | Char |  |  |  |  |  |
| `contact_name` | Agent / Owner Name | Char |  |  |  |  | yes |
| `contact_phone` | Phone | Char |  |  |  |  |  |
| `contact_role` | Speaking To | Selection |  | owner | owner, agent |  |  |
| `contract_years` |  | Float | yes | DEFAULT_CONTRACT_YEARS |  |  | yes |
| `cost_note` | Finance's Recommendation | Text |  |  |  |  |  |
| `cost_per_sqft` | Cost Per Sq Ft (term) | Float |  |  |  | _compute_breakeven (stored) |  |
| `cost_per_sqft_annual` | Cost Per Sq Ft (year) | Float |  |  |  | _compute_breakeven (stored) |  |
| `costed_by_id` | Costed By | Many2one |  |  | res.users |  |  |
| `costed_on` |  | Datetime |  |  |  |  |  |
| `costing_term_months` | Costing Term (months) | Float |  |  |  | _compute_breakeven (stored) |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `decision_note` | Management Remarks | Text |  |  |  |  |  |
| `document_check_ids` | Owner's Documents | One2many |  |  | c2p.document.check |  |  |
| `documents_complete` | Owner's Documents Verified | Boolean |  |  |  | _compute_documents_progress (stored) |  |
| `documents_outstanding` |  | Char |  |  |  | _compute_documents_progress (stored) |  |
| `documents_progress` | Documents | Char |  |  |  | _compute_documents_progress (stored) |  |
| `expense_months` | Months Of Expenses | Float |  |  |  |  |  |
| `expenses_for_term` | Operating Cost For The Term | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `finance_user_id` | Finance Reviewer | Many2one |  |  | res.users |  | yes |
| `fixed_rent_reduction` | Fixed Reduction Per Unit | Monetary |  |  |  |  |  |
| `furnishing` |  | Selection |  |  | furnished, unfurnished |  | yes |
| `grace_months` | Rent-Free Months | Float |  |  |  |  | yes |
| `handed_over_by_id` | Handover Completed By | Many2one |  |  | res.users |  |  |
| `handed_over_on` | Handover Completed On | Datetime |  |  |  |  |  |
| `handover_date` |  | Date |  |  |  |  | yes |
| `handover_document_ids` | Handover Documents | Many2many |  |  | ir.attachment |  |  |
| `handover_next_steps` | Still To Do | Text |  |  |  | _compute_handover_next_steps (not stored) |  |
| `handover_remarks` |  | Text |  |  |  |  |  |
| `has_gym` | Gym | Boolean |  |  |  |  |  |
| `has_parking` | Parking | Boolean |  |  |  |  |  |
| `has_pool` | Swimming Pool | Boolean |  |  |  |  |  |
| `head_lease_id` |  | Many2one |  |  | c2p.head.lease |  |  |
| `income_variance` | Actual Less Budgeted Income | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `indicative_annual_rent` | Indicative Annual Rent | Monetary |  |  |  |  |  |
| `indicative_margin` |  | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `indicative_margin_pct` | Profit Margin % | Float |  |  |  | _compute_breakeven (stored) |  |
| `inspected_by_id` | Inspection By | Many2one |  |  | res.users |  | yes |
| `inspection_date` |  | Date |  |  |  |  | yes |
| `inspection_media_count` | Photos / Videos Attached | Integer |  |  |  | _compute_inspection_media_count (not stored) |  |
| `inspection_media_ids` | Photos / Videos | Many2many |  |  | ir.attachment |  |  |
| `inspection_remarks` |  | Text |  |  |  |  |  |
| `inspection_status` |  | Selection | yes | pending | dynamic |  | yes |
| `keys_received` | Keys Received | Integer |  |  |  |  |  |
| `landlord_cheque_count` | Landlord Paid In (per year) | Selection |  | DEFAULT_LANDLORD_CHEQUES | dynamic |  |  |
| `landlord_deposit_amount` | Security Cheque to Landlord | Monetary |  |  |  | _compute_landlord_deposit (stored) |  |
| `landlord_deposit_pct` | Security Cheque % of Annual Rent | Float |  | DEFAULT_LANDLORD_DEPOSIT_PCT |  |  |  |
| `landlord_id` | Owner | Many2one |  |  | res.partner |  | yes |
| `lease_end_date` | Agreement End | Date |  |  |  | _compute_lease_end_date (not stored) |  |
| `lease_start_date` | Agreement Start | Date |  |  |  |  | yes |
| `listed_apartment_count` |  | Integer |  |  |  | _compute_unit_list (stored) |  |
| `listed_area_sqft` | Total Area (sq ft) | Float |  |  |  | _compute_unit_list (stored) |  |
| `listed_shop_count` |  | Integer |  |  |  | _compute_unit_list (stored) |  |
| `location` | Area / Location | Char |  |  |  |  |  |
| `name` |  | Char | yes |  |  |  | yes |
| `negotiation_rounds` |  | Integer |  |  |  |  |  |
| `offer_sent_on` | Offer Sent | Date |  |  |  |  |  |
| `open_snag_count` | Open Snags | Integer |  |  |  | _compute_open_snag_count (stored) |  |
| `operating_cost_ids` | Operating Costs | One2many |  |  | c2p.operating.cost.line |  |  |
| `owner_response_on` | Owner Responded | Date |  |  |  |  |  |
| `parking_spaces` | Parking Spaces | Integer |  |  |  |  |  |
| `plot_no` | Plot No. | Char |  |  |  |  |  |
| `proposed_annual_cost` | Proposed Annual Cost | Monetary |  |  |  |  |  |
| `rejected_by_id` | Rejected By | Many2one |  |  | res.users |  |  |
| `rejected_on` |  | Datetime |  |  |  |  |  |
| `rent_for_term` | Landlord Rent For The Term | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `shop_count` | Shops | Integer |  |  |  |  |  |
| `snag_ids` | Snag List | One2many |  |  | c2p.handover.snag |  |  |
| `source_note` | How It Came To Us | Text |  |  |  |  |  |
| `sourced_by_id` | Sourced By | Many2one |  |  | res.users |  |  |
| `stage` |  | Selection |  |  | dynamic | _compute_stage (stored) |  |
| `state` |  | Selection | yes | sourced | dynamic |  | yes |
| `suggested_annual_rent` |  | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `term_expense_adjustment` | Adjustment To Term Expenses | Monetary |  |  |  |  |  |
| `term_rent_override` | Rent For The Term (negotiated) | Monetary |  |  |  |  |  |
| `term_total_cost` | Total Cost For The Term | Monetary |  |  |  | _compute_breakeven (stored) |  |
| `unallocated_cost` | Cost Not Carried By Any Unit | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `unit_cost_total` | Cost Carried By The Units | Monetary |  |  |  | _compute_building_result (not stored) |  |
| `unit_inventory_confirmed` |  | Boolean |  |  |  |  |  |
| `unit_inventory_confirmed_by_id` | Inventory Confirmed By | Many2one |  |  | res.users |  |  |
| `unit_inventory_confirmed_on` |  | Datetime |  |  |  |  |  |
| `unit_line_count` | Units Listed | Integer |  |  |  | _compute_unit_list (stored) |  |
| `unit_line_ids` | Unit List | One2many |  |  | c2p.property.opportunity.unit |  |  |
| `units_not_let` | Units Not Yet Let | Integer |  |  |  | _compute_building_result (not stored) |  |
| `vacant_discount_pct` | Discount For Vacant Units % | Float |  |  |  |  |  |
| `verified_by_id` | Documents Verified By | Many2one |  |  | res.users |  |  |
| `verified_on` |  | Datetime |  |  |  |  |  |

### `c2p.property.opportunity.unit`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `actual_margin` | Actual Margin | Monetary |  |  |  | _compute_actual (not stored) |  |
| `actual_rent` | Actual Rent | Monetary |  |  |  | _compute_actual (not stored) |  |
| `actual_state` | Unit Status | Selection |  |  | related: unit_id.state |  |  |
| `annual_cost` |  | Monetary |  |  |  | _compute_costing (not stored) |  |
| `area_sqft` | Area (sq ft) | Float |  |  |  |  |  |
| `area_sqm` | Area (sq m) | Float |  |  |  | _compute_area_sqm (not stored) |  |
| `asking_rent_annual` | Asking Rent (annual) | Monetary |  |  |  | _compute_costing (not stored) |  |
| `asking_rent_monthly` | Asking Rent (monthly) | Monetary |  |  |  | _compute_costing (not stored) |  |
| `balconies` |  | Integer |  |  |  |  |  |
| `bathrooms` |  | Integer |  |  |  |  |  |
| `budget_margin` | Budgeted Margin | Monetary |  |  |  | _compute_costing (not stored) |  |
| `budget_rent` | Budgeted Rent | Monetary |  |  |  | _compute_costing (not stored) |  |
| `company_id` |  | Many2one |  |  | related: opportunity_id.company_id |  |  |
| `cost_for_term` | Cost For The Term | Monetary |  |  |  | _compute_costing (not stored) |  |
| `currency_id` |  | Many2one |  |  | related: opportunity_id.currency_id |  |  |
| `dewa_no` | DEWA Premise No. | Char |  |  |  |  |  |
| `floor` |  | Char |  |  |  |  |  |
| `is_commercial` |  | Boolean |  |  |  | _compute_is_commercial (stored) |  |
| `kitchen` |  | Selection |  |  | dynamic |  |  |
| `market_rent` | Market Rent (annual) | Monetary |  |  |  |  |  |
| `monthly_cost` |  | Monetary |  |  |  | _compute_costing (not stored) |  |
| `name` | Unit No. | Char | yes |  |  |  |  |
| `note` |  | Char |  |  |  |  |  |
| `opportunity_id` |  | Many2one | yes |  | c2p.property.opportunity |  |  |
| `rent_less_fixed` | Rent Less Fixed Amount | Monetary |  |  |  | _compute_costing (not stored) |  |
| `rent_less_vacant_discount` | Rent Less Vacant Discount | Monetary |  |  |  | _compute_costing (not stored) |  |
| `rent_option_b` | Proposed Rent B | Monetary |  |  |  |  |  |
| `rent_option_c` | Proposed Rent C | Monetary |  |  |  |  |  |
| `rent_variance` | Actual Less Budget | Monetary |  |  |  | _compute_actual (not stored) |  |
| `sequence` |  | Integer |  | 10 |  |  |  |
| `typed_annual_cost` | Annual Cost (typed) | Monetary |  |  |  |  |  |
| `unit_id` | Unit | Many2one |  |  | c2p.unit |  |  |
| `unit_type` |  | Selection | yes | 1br | dynamic |  |  |
| `view_facing` | View | Selection |  |  | dynamic |  |  |

### `c2p.sample.loader`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `result` |  | Text |  |  |  |  |  |
| `with_accounting` | Include cheques and invoices | Boolean |  | True |  |  |  |

### `c2p.tenancy.event`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `action_taken` | Action | Text |  |  |  |  |  |
| `attachment_ids` | Evidence | Many2many |  |  | ir.attachment |  |  |
| `building_id` |  | Many2one |  |  | related: lease_id.building_id |  |  |
| `category` |  | Selection | yes |  | dynamic |  | yes |
| `company_id` |  | Many2one | yes | lambda self: self.env.company | res.company |  |  |
| `deadline` |  | Date |  |  |  |  | yes |
| `description` |  | Text |  |  |  |  |  |
| `event_date` |  | Date | yes | fields.Date.context_today |  |  | yes |
| `evidence_count` |  | Integer |  |  |  | _compute_evidence (stored) |  |
| `has_evidence` |  | Boolean |  |  |  | _compute_evidence (stored) |  |
| `is_adverse` |  | Boolean |  |  |  | _compute_flags (stored) |  |
| `is_open` |  | Boolean |  |  |  | _compute_flags (stored) |  |
| `is_overdue` |  | Boolean |  |  |  | _compute_flags (stored) |  |
| `lease_id` | Tenancy | Many2one | yes |  | c2p.lease |  | yes |
| `name` |  | Char |  | New |  |  |  |
| `renewal_impact` |  | Selection |  | none | dynamic |  | yes |
| `responsible_user_id` | Owner | Many2one | yes | lambda self: self.env.user | res.users |  | yes |
| `result` |  | Text |  |  |  |  |  |
| `seriousness` |  | Selection | yes | medium | dynamic |  | yes |
| `state` |  | Selection | yes | open | dynamic |  | yes |
| `summary` |  | Char | yes |  |  |  |  |
| `tenant_id` | Tenant | Many2one |  |  | related: lease_id.tenant_id |  |  |
| `unit_id` |  | Many2one |  |  | related: lease_id.unit_id |  |  |

### `c2p.tenancy.event.move`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `current_state` | Current Status | Selection |  |  | related: event_id.state |  |  |
| `event_has_evidence` |  | Boolean |  |  | related: event_id.has_evidence |  |  |
| `event_id` |  | Many2one | yes |  | c2p.tenancy.event |  |  |
| `move` | New Status | Selection | yes |  | dynamic |  |  |
| `reason` |  | Text |  |  |  |  |  |
| `reason_required` |  | Boolean |  |  |  | _compute_requirements (not stored) |  |
| `result` |  | Text |  |  |  |  |  |
| `result_required` |  | Boolean |  |  |  | _compute_requirements (not stored) |  |
| `wants_result` |  | Boolean |  |  |  | _compute_requirements (not stored) |  |

### `c2p.unit`

custom model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `area_sqft` | Area (sq ft) | Float |  |  |  |  |  |
| `balconies` |  | Integer |  |  |  |  |  |
| `bathrooms` |  | Integer |  |  |  |  |  |
| `building_id` |  | Many2one | yes |  | c2p.building |  |  |
| `company_id` |  | Many2one |  |  | related: building_id.company_id |  |  |
| `currency_id` |  | Many2one |  |  | related: company_id.currency_id |  |  |
| `current_lease_id` | Current Lease | Many2one |  |  | c2p.lease |  |  |
| `dewa_no` | DEWA Premise No. | Char |  |  |  |  |  |
| `enquiry_count` | Open Enquiries | Integer |  |  |  | _compute_enquiry_count (not stored) |  |
| `floor` |  | Char |  |  |  |  |  |
| `floor_rent` | Floor Rent (Annual) | Monetary |  |  |  |  |  |
| `floor_rent_daily` | Floor Rent (Daily) | Monetary |  |  |  |  |  |
| `floor_rent_monthly` | Floor Rent (Monthly) | Monetary |  |  |  |  |  |
| `is_lettable` | Available To Let | Boolean |  |  |  | _compute_is_lettable (stored) |  |
| `is_releasable` |  | Boolean |  |  |  | _compute_release_blockers (not stored) |  |
| `kitchen` |  | Selection |  |  | dynamic |  |  |
| `lease_end` | Lease Ends | Date |  |  | related: current_lease_id.date_end |  |  |
| `lease_ids` | Lease History | One2many |  |  | c2p.lease |  |  |
| `market_rent` | Market Rent (Annual) | Monetary |  |  |  |  |  |
| `market_rent_daily` | Market Rent (Daily) | Monetary |  |  |  |  |  |
| `market_rent_monthly` | Market Rent (Monthly) | Monetary |  |  |  |  |  |
| `name` | Unit No. | Char | yes |  |  |  |  |
| `release_blockers` | Missing Before Release | Char |  |  |  | _compute_release_blockers (not stored) |  |
| `release_checklist` | Readiness | Html |  |  |  | _compute_release_checklist (not stored) |  |
| `rera_index_high` | RERA Index High | Monetary |  |  |  |  |  |
| `rera_index_low` | RERA Index Low | Monetary |  |  |  |  |  |
| `state` |  | Selection | yes | draft | dynamic |  | yes |
| `state_before_block` |  | Selection |  |  | dynamic |  |  |
| `tenant_id` | Tenant | Many2one |  |  | related: current_lease_id.tenant_id |  |  |
| `unit_type` |  | Selection | yes | 1br | dynamic |  |  |
| `vacancy_basis` | Vacancy Measured From | Selection |  |  | dynamic | _compute_vacancy (stored) |  |
| `vacancy_days` |  | Integer |  |  |  | _compute_vacancy (stored) |  |
| `vacancy_loss` | Vacancy Loss | Monetary |  |  |  | _compute_vacancy (stored) |  |
| `vacancy_start` | Vacant Since | Date |  |  |  | _compute_vacancy (stored) |  |
| `view_facing` | View | Selection |  |  | dynamic |  |  |

### `crm.lead`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_admin_fee` | Admin Fee | Monetary |  |  |  |  |  |
| `c2p_advance_amount` | Advance Received | Monetary |  |  |  |  |  |
| `c2p_advance_date` | Advance Received On | Date |  |  |  |  |  |
| `c2p_advance_ref` | Advance Reference | Char |  |  |  |  |  |
| `c2p_balance_on_signing` | Balance After Advance | Monetary |  |  |  | _compute_first_payment (stored) |  |
| `c2p_building_id` | Building | Many2one |  |  | related: c2p_unit_id.building_id |  |  |
| `c2p_commission_pct` | Commission % | Float |  | DEFAULT_COMMISSION_PCT |  |  |  |
| `c2p_commission_vat` | VAT on Commission | Monetary |  |  |  | _compute_quotation_vat (stored) |  |
| `c2p_deposit_pct` | Security Deposit % | Float |  | 5.0 |  |  |  |
| `c2p_ejari_fee` | Ejari Fee | Monetary |  | DEFAULT_EJARI_FEE |  |  |  |
| `c2p_expected_move_in` | Expected Move-in Date | Date |  |  |  |  | yes |
| `c2p_first_payment_total` | Due With The First Payment | Monetary |  |  |  | _compute_first_payment (stored) |  |
| `c2p_is_commercial` | Commercial | Boolean |  |  |  | _compute_c2p_is_commercial (not stored) |  |
| `c2p_lease_count` |  | Integer |  |  |  | _compute_c2p_lease_count (not stored) |  |
| `c2p_lease_ids` | Tenancies | One2many |  |  | c2p.lease |  |  |
| `c2p_offer_cheques` | Payment Plan | Selection |  | 4 | 1, 2, 3, 4, 6 |  |  |
| `c2p_offer_commission` | Commission | Monetary |  |  |  | _compute_quotation_charges (stored) |  |
| `c2p_offer_deposit` | Security Deposit | Monetary |  |  |  | _compute_offer (stored) |  |
| `c2p_offer_instalment` | Per Cheque | Monetary |  |  |  | _compute_offer (stored) |  |
| `c2p_offer_rent` | Offered Annual Rent | Monetary |  |  |  |  |  |
| `c2p_offer_term_months` | Lease Term (months) | Integer |  | 12 |  |  |  |
| `c2p_offer_term_total` | Whole-Term Contract Value | Monetary |  |  |  | _compute_offer (stored) |  |
| `c2p_offer_valid_days` | Offer Valid (days) | Integer |  | 7 |  |  |  |
| `c2p_rent_vat` | VAT on Annual Rent | Monetary |  |  |  | _compute_quotation_vat (stored) |  |
| `c2p_unit_id` | Unit | Many2one |  |  | c2p.unit |  | yes |

### `res.company`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_acquisition_admin_user_id` | Default Admin Owner | Many2one |  |  | res.users |  |  |
| `c2p_acquisition_approver_user_id` | Default Approver | Many2one |  |  | res.users |  |  |
| `c2p_acquisition_finance_user_id` | Default Finance Reviewer | Many2one |  |  | res.users |  |  |
| `c2p_authorised_signatory_id` | Authorised Signatory | Many2one |  |  | res.users |  |  |
| `c2p_commission_payee_id` | Commission Payable To | Many2one |  |  | res.partner |  |  |
| `c2p_documents_hold_steps` | Hold a Step Until Its Documents Are In | Boolean |  | True |  |  |  |
| `c2p_documents_need_copy` | A Document Is Received With Its Copy | Boolean |  | True |  |  |  |
| `c2p_documents_second_person` | A Second Person Verifies Documents | Boolean |  | True |  |  |  |
| `c2p_ejari_officer_id` | Ejari Officer | Many2one |  |  | res.users |  |  |
| `c2p_signatory_eid` | Signatory Emirates ID | Char |  |  |  |  |  |
| `c2p_trade_licence` | Trade Licence No. | Char |  |  |  |  |  |
| `c2p_utilities_officer_id` | Utilities Officer | Many2one |  |  | res.users |  |  |

### `res.config.settings`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_acquisition_admin_user_id` |  | Many2one |  |  | related: company_id.c2p_acquisition_admin_user_id |  |  |
| `c2p_acquisition_approver_user_id` |  | Many2one |  |  | related: company_id.c2p_acquisition_approver_user_id |  |  |
| `c2p_acquisition_finance_user_id` |  | Many2one |  |  | related: company_id.c2p_acquisition_finance_user_id |  |  |
| `c2p_authorised_signatory_id` |  | Many2one |  |  | related: company_id.c2p_authorised_signatory_id |  |  |
| `c2p_commission_payee_id` |  | Many2one |  |  | related: company_id.c2p_commission_payee_id |  |  |
| `c2p_documents_hold_steps` |  | Boolean |  |  | related: company_id.c2p_documents_hold_steps |  |  |
| `c2p_documents_need_copy` |  | Boolean |  |  | related: company_id.c2p_documents_need_copy |  |  |
| `c2p_documents_second_person` |  | Boolean |  |  | related: company_id.c2p_documents_second_person |  |  |
| `c2p_ejari_officer_id` |  | Many2one |  |  | related: company_id.c2p_ejari_officer_id |  |  |
| `c2p_signatory_eid` |  | Char |  |  | related: company_id.c2p_signatory_eid |  |  |
| `c2p_trade_licence` |  | Char |  |  | related: company_id.c2p_trade_licence |  |  |
| `c2p_utilities_officer_id` |  | Many2one |  |  | related: company_id.c2p_utilities_officer_id |  |  |

### `res.partner`

extension of a standard model — `sinclaire_workspace`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `tenant_adverse_event_count` | Serious open events | Integer |  |  |  | _compute_tenant_events (not stored) |  |
| `tenant_alert` | Needs attention | Html |  |  |  | _compute_tenant_alert (not stored) |  |
| `tenant_bounce_rate` | Bounce rate | Float |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_cheque_breakdown` | Cheque register | Html |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_cheque_shortfall` | Cheque shortfall | Monetary |  |  |  | _compute_tenant_standing (not stored) |  |
| `tenant_cheque_tone` |  | Selection |  |  | ok, warn, critical | _compute_tenant_cheques (not stored) |  |
| `tenant_cleared_count` | Cleared | Integer |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_currency_id` |  | Many2one |  |  | res.currency | _compute_tenant_currency (not stored) |  |
| `tenant_custody_amount` | Value in hand | Monetary |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_custody_count` | Cheques in hand | Integer |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_deposit_held` | Deposit held | Monetary |  |  |  | _compute_tenant_standing (not stored) |  |
| `tenant_event_breakdown` | Event history | Html |  |  |  | _compute_tenant_events (not stored) |  |
| `tenant_event_count` | Events logged | Integer |  |  |  | _compute_tenant_events (not stored) |  |
| `tenant_ever_bounced_count` | Ever bounced | Integer |  |  |  | _compute_tenant_cheques (not stored) |  |
| `tenant_lease_count` |  | Integer |  |  |  | _compute_tenant_tenure (not stored) |  |
| `tenant_lease_ids` | Tenancies | One2many |  |  | c2p.lease |  |  |
| `tenant_live_lease_count` |  | Integer |  |  |  | _compute_tenant_tenure (not stored) |  |
| `tenant_live_rent` | Contracted rent | Monetary |  |  |  | _compute_tenant_standing (not stored) |  |
| `tenant_open_event_count` | Open events | Integer |  |  |  | _compute_tenant_events (not stored) |  |
| `tenant_renewal_count` |  | Integer |  |  |  | _compute_tenant_tenure (not stored) |  |
| `tenant_since` |  | Date |  |  |  | _compute_tenant_tenure (not stored) |  |
| `tenant_tenure_display` | Tenant for | Char |  |  |  | _compute_tenant_tenure (not stored) |  |

### `sale.order`

extension of a standard model — `c2p_property_lease`

| Technical name | Label | Type | Req | Default | Selection / comodel | Stored compute | Tracked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `c2p_lease_id` | Lease | Many2one |  |  | c2p.lease |  |  |

<!-- END GENERATED -->
