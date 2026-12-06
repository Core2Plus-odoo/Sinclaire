# NS-001 — Standard-first re-classification of the not-started custom requirements

Task: NS-001, proposed in NS-000 §8 and matching §17.4 of the Master
Implementation Directive — *identify which requirements can be satisfied
immediately through standard configuration.*
Scope: the **85** contractual requirements classified `Cus` with status Not
started. Rows already Built or Partial are untouched.
Date: 6 December 2026.

**This is a recommendation, not a change to the matrix.** The Class column is
commercially meaningful — custom versus configuration changes what the client is
asked to pay for and what C2P maintains under OPL-1 — so under directive §12 that
is escalated, not decided here. The matrix is unchanged by this task.

> **Corrected 7 December 2026.** The first version of this document put 17 rows
> in the `Ext` bucket — *extend a module we already own* — and ten of them named
> no model this codebase has. They were classified from the requirement **text**
> while the matrix's own Model column already stated what each row attaches to.
> The headline said 67 of 85; it is **57**. The `Std/Cfg` and `Auto/Studio`
> buckets, which carry the commercial argument, are unaffected: the error moved
> rows between two buckets that are both C2P development.
>
> Two of the seventeen survive because the matrix was wrong rather than this
> document: BR-102's Model cell read `renewal` and BR-106's `termination
> workflow`, prose where a model name belongs, and both do extend wizards we own
> (`c2p.lease.renew`, `c2p.lease.terminate`). Those two cells are corrected in
> the matrix in the same commit, so the classification can be re-derived from it
> instead of read.
>
> Four of the 85 have since been built and merged — BR-045, BR-046, BR-115 and
> BR-072 — so the live pool is **81**. That those four rows still read *Not
> started* on the morning of 7 December is the second finding below.

---

## 1. Headline

| Proposed rung | Rows |
| --- | --- |
| Std/Cfg — standard Odoo, configured | **41** |
| Auto/Studio — native automation or Studio | **9** |
| Ext — extend a module we already own | **7** |
| Cus — genuinely new custom | **28** |

**57 of 85 move off new custom development.** 28 survive as new custom, and
four of those are the IFRS 16 set, which is an accounting-policy build rather
than a property one.

The matrix's own defence of `Cus` — that the BRD is mostly *refusals*, and
standard Odoo supplies records rather than refusals — holds for the control
requirements and does not hold at the volume claimed. The largest single
misclassification is the intercompany block (BR-054 to BR-061, eight rows): Odoo
handles company-to-partner linkage, mirrored documents, due-to/due-from and
allocation drivers natively, and seven of those eight are configuration.

## 2. The finding that changes the strategy

**32 of the 85 would be satisfied by a module that is not in the Odoo 19
Community tree.**

Verified by manifest lookup against `odoo/odoo` 19.0, with a deliberately
non-existent module as a control to prove a 404 means absent:

- **In Community:** `analytic`, `base_iban`, `l10n_ae`, `maintenance`, `purchase_requisition`
- **Not in Community:** `account_accountant`, `account_asset`, `account_budget`,
  `account_followup`, `account_inter_company_rules`, `account_reports`,
  `documents`, `helpdesk`, `hr_payroll`, `industry_fsm`, `l10n_ae_hr_payroll`,
  `quality_control`, `sale_commission`, `sale_subscription`, `sign`

Hard rule 2 forbids vendoring Enterprise source into this public repository, so
**CI cannot install any of them.** The consequence is not obvious and it is the
main output of this task:

> Standard-first does not reduce risk here. It **moves** it. Every row
> reclassified from `Cus` to standard-Enterprise stops being code we write and
> CI-test, and becomes behaviour we configure and *cannot* test in CI at all.

That is still the right trade — less OPL-1 code to write, maintain and support
for the life of the engagement, and no reinvention of what Odoo already does. But
it makes a licensed staging environment the **precondition of the standard-first
strategy**, not a process improvement alongside it. NS-000 called the missing
staging tier an S1 on release-readiness grounds. This task raises it: without
licensed staging, 32 of these 85 requirements have no test environment of any
kind.

## 3. Caveats carried forward

**Studio approvals sit on the button.** Nine rows are proposed as Studio approval
rules. This codebase learned the hard way that `state` fields are writable and
status-bar widgets write them directly, so a button-level approval guards
nothing. Each of the nine was checked for that: they gate an *action* — sending
an offer, changing a bank detail, reallocating cost — not a state transition. Any
row that turns out to gate a transition must come back to `Ext` with the rule on
the write. BR-072 is the one to watch, because off-standard terms approval sits
next to the lease state machine.

**Module names may have moved between versions.** A 404 proves the name is absent
from Community 19.0; it does not prove the feature is absent or that the name is
right. `account_budget` and `account_inter_company_rules` in particular have moved
between editions and names across versions. The mechanism column is a
*hypothesis to verify on a licensed instance*, which is the first thing staging
is for.

**Policy-blocked regardless of classification:** BR-050 and BR-116 wait on OD-02,
BR-134 on T1, the IFRS 16 set on A11 and Finance sign-off, and the payroll rows
(BR-145 to BR-148) on the commercial confirmation directive §11 requires before
HR and payroll are in scope at all.

**Not verified against the source documents — and this paragraph was wrong.**
Directive §3 lists building agreements, head leases, LOIs, NOCs, payment
schedules, unit details, profitability and landlord accounting workbooks, the
bank anticipation workbook, fund-flow projections, prepaid schedules, move-out
settlement calculations, the Requirements Traceability Register v001 and the
Master Business Blueprint v001. This task said none of them had been supplied.

**Almost all of them had been, on 26 and 30 November**, in three emails from
the client's project coordinator. This task was written on 6 December and
read the requirement text in the matrix instead, which §3 explicitly says is
not sufficient. The documents were found on 7 December; what they contain,
and the four places the build contradicts them, is recorded in
`sinclair-source-document-findings.md` in the project workspace.

The prediction in the original paragraph held. The first contradiction found
was break-even occupancy: the client computes it from landlord rent **plus**
operating expenses and this module computed it from landlord rent alone, in
three separate places. Corrected under BR-122. The remaining classifications
in §4 below have **not** been re-checked against the workbooks and should be
treated as provisional until they are.

Still genuinely missing: the Requirements Traceability Register v001, the
Master Business Blueprint v001, and the 17-item acquisition document
checklist that the building finalization note refers to without attaching
(OD-13).

---

## 4. Per-row recommendation

`CI` column: **E** means the proposed mechanism is Enterprise-only and cannot be
install-tested in CI; CE means it can.

### Std/Cfg — standard Odoo, configured — 41

| ID | Pri | Requirement | Proposed mechanism | CI |
| --- | --- | --- | --- | --- |
| BR-020 | Must | Contract versions (offer/LOI, draft, approved, signed, amended, renewed, expired, termin… | Documents versioning + Sign: retained versions, no overwrite | **E** |
| BR-026 | Must | Dated obligations and reminders: rent instalments, guarantee cheques, insurance, TPL, li… | Activities + scheduled actions on dated obligations | CE |
| BR-028 | Must | Head-lease landlord rent spread over the service period regardless of payment dates, fre… | Deferred expense/revenue in Accounting spreads over service period | **E** |
| BR-029 | Must | Owner-management fee as percentage or fixed amount, with basis, rate, period, limits, bi… | Recurring billing via sale_subscription (already a soft dependency) | **E** |
| BR-030 | Must | Brokerage commission earned when the reservation or memorandum is signed and evidence is… | Revenue recognition policy + CoA, not code | CE |
| BR-035 | Should | Duplicate-contact warning; unit matching by type, dates, price, furnishing, location | CRM duplicate/similar detection; unit matching via filters | CE |
| BR-037 | Must | Qualified enquiry flows into the Tenant Information Form without retyping; separate form… | CRM lead → customer conversion carries the data; no retyping | CE |
| BR-039 | Must | Identity numbers and copies restricted: role-based access, export control, retention, ma… | Field groups, record rules, per-group export control | **E** |
| BR-040 | Must | Duplicate applicant detection using permitted identifiers without exposing restricted va… | Partner duplicate detection on permitted identifiers | CE |
| BR-041 | Must | Quotation built from selected unit and approved offer, showing the full charge set, paye… | Sales quotation from product/unit with the full charge set | CE |
| BR-042 | Must | Amounts sourced from approved pricing/tax/fee/deposit/commission rules; manual override … | Pricelists, tax and fee rules supply the amounts | CE |
| BR-044 | Must | Quotation retains version, issue date, expiry, issuer, approver, delivery evidence, acce… | Quotation validity, versioning, acceptance and cancellation are native | **E** |
| BR-049 | Must | Brokerage workflow: leads, listings, requirements, mandates, authority documents, broker… | CRM pipeline: leads, stages, activities, viewings as meetings | CE |
| BR-050 | Must | Client funds (deposits, reservation amounts, sale proceeds) separately identified by cli… | Chart of accounts + analytic segregation (policy OD-02) | CE |
| BR-051 | Must | Reservation holds a unit for a defined start and expiry date/time with a responsible age… | Quotation with validity window holds the unit | CE |
| BR-052 | Must | Reservation fee, refundability, expiry, cancellation reason and conversion to lease reco… | Quotation fields + payment terms carry fee and refundability | CE |
| BR-054 | Must | Each company exists as an Odoo company and a linked intercompany partner; posting to its… | Inter-company transactions: company ↔ partner link is native | **E** |
| BR-055 | Must | Mirrored documents with source and counterpart references; duplicate counterpart prevent… | Inter-company mirrored documents with counterpart references | **E** |
| BR-056 | Must | Intercompany service fees and commissions with product, basis, period, rate, tax, analyt… | Products + effective-dated pricelists for inter-company fees | **E** |
| BR-057 | Must | Cost recharges by actual, headcount, time, area, usage, fixed percentage or approved dri… | Analytic distribution models apply the allocation driver | CE |
| BR-058 | Must | Separate due-to / due-from by counterparty and currency; netting requires approval and a… | Due-to/due-from via chart of accounts per counterparty | **E** |
| BR-059 | Must | One employing entity per employee; cross-company allocation reconciles to payroll and cr… | Standard HR: one employing company per employee | CE |
| BR-060 | Should | Asset, inventory, key and access-device transfers between entities with dispatch/receipt… | Inventory inter-company internal transfers with receipt confirmation | **E** |
| BR-061 | Must | Related-party classification, tax treatment, transfer-pricing basis and evidence per cat… | Partner related-party tag + fiscal position | CE |
| BR-080 | Must | Bilingual tenancy contract generated from approved lease data, retaining template versio… | QWeb report from lease data + translations + Sign | **E** |
| BR-082 | Must | Post-signature changes require an amendment or replacement version; the signed original … | Sign keeps the executed original immutable | **E** |
| BR-121 | Must | Where connectivity is unavailable, a controlled staff task records manual submission evi… | Activity or project task records the manual submission | CE |
| BR-125 | Must | Landlords do not use the portal; authorised staff send approved PDF or spreadsheet by em… | Standard email with mail.message as proof of sending | CE |
| BR-126 | Must | Commission calculated from approved rate, fixed amount, tier or contractual basis, retai… | sale_commission: rate, tier and basis | **E** |
| BR-127 | Must | Broker, co-broker and referral shares only from the deal-specific approved split; no sha… | sale_commission split plans | **E** |
| BR-128 | Must | Splits reconcile to the distributable amount | Commission plan arithmetic reconciles natively | **E** |
| BR-145 | Must | Employee bank and WPS data as restricted fields with maker-checker; IBAN structure and m… | base_iban validates IBAN (Community); field groups restrict | CE |
| BR-146 | Must | WPS SIF file with detail and control records; layout, data types, sequence, rounding and… | l10n_ae_hr_payroll generates the WPS SIF | **E** |
| BR-147 | Must | Payroll stages Draft → Input Complete → Calculated → Reviewed → Approved → Transfer File… | Payslip states + Studio approvals cover the stage list | **E** |
| BR-148 | Must | Rejected records corrected and resubmitted without regenerating an accepted file and wit… | Standard payslip correction and re-run | **E** |
| BR-150 | Must | Direct Odoo entry only during a documented outage, flagged as fallback, recording origin… | Helpdesk channel + a flagged fallback field | **E** |
| BR-154 | Must | Classification as major repair, minor/routine, tenant-caused damage, warranty, insurance… | Helpdesk/Maintenance categories carry the classification | **E** |
| BR-156 | Must | Track purchase requests, orders, supplier bills, petty cash, issued materials, commitmen… | Analytic accounting + budgets track commitment vs limit | **E** |
| BR-167 | Must | Actuals, commitments, forecasts and assumptions stored as distinct data types; forecast … | Budgets hold forecast; analytic holds actuals; neither posts | **E** |
| BR-172 | Must | Reports containing tenant, employee, bank, identity or cheque data use role-based access… | Record rules, export control and the access log | **E** |
| BR-177 | Must | Identity and bank documents restricted | Field groups and record rules on identity and bank documents | CE |

### Auto/Studio — native automation or Studio — 9

| ID | Pri | Requirement | Proposed mechanism | CI |
| --- | --- | --- | --- | --- |
| BR-002 | Must | Require approval for every daily-rental exception *(BRD's own ID)* — disabled by default… | Studio approval rule on the daily-rental exception action | **E** |
| BR-025 | Must | CEO approves limit creation/change, cross-building reallocation, excess spend and emerge… | Studio approval rule, CEO group, on limit change | **E** |
| BR-036 | Must | Approval required before sending offers below approved minimum rent, non-standard deposi… | Studio approval on the send action — no state field to bypass | **E** |
| BR-038 | Must | Configurable document checklist with Required / Received / Verified / Expired / Rejected… | Studio model for the checklist with its seven states | **E** |
| BR-053 | Must | Expired unpaid reservations auto-release after a configurable grace period, with notific… | Scheduled action releases expired unpaid reservations | CE |
| BR-064 | Must | Bank details and compensation require maker-checker | Studio approval rule on bank detail and compensation fields | **E** |
| BR-072 | Must | Leasing approval rule: Leasing Director or Leasing Manager approves any change from stan… | Studio approval on off-standard terms, before issue | **E** |
| BR-079 | Must | Preparer, reviewer and approver separate where configured | Studio approval chain for preparer / reviewer / approver | **E** |
| BR-157 | Must | Costs may not shift between buildings without CEO approval, reason and audit history | Studio approval on analytic reallocation between buildings | **E** |

### Ext — extend an existing module of ours — 7

Three of these were built and merged on 6 and 7 December — BR-045, BR-046
(PR #39) and BR-115 (PR #40) — which leaves four live. They are marked
**Built** below rather than removed, so the bucket still reconciles to 85.

| ID | Pri | Requirement | Proposed mechanism | CI |
| --- | --- | --- | --- | --- |
| BR-045 | Must (**Built**) | Third-party cheque undertaking: signed undertaking and management approval before the ch… | Extends the third-party cheque work already built for BR-047 | CE |
| BR-046 | Must (**Built**) | Validate payer against cheque details; block activation where undertaking or approval is… | Same model; payer validation and activation refusal | CE |
| BR-102 | Must | Proposal validated against approved market/rent-index and management rules; exceptions r… | Validation in the existing renewal wizard | CE |
| BR-106 | Must | Early termination as a separate workflow distinguishing immediate notice, notice subject… | Early-termination variants on the existing terminate wizard | CE |
| BR-112 | Must | Duplicate invoice generation prevented; schedule line linked to invoice and payment | Constraint on the existing invoice/schedule link | CE |
| BR-115 | Must (**Built**) | Physical custody and handover recorded with user, date/time and acknowledgement | Custody fields on the existing cheque register | CE |
| BR-116 | Must | Landlord-name cheques: collected and held by New Sinclair, deposited to the landlord's b… | Landlord-name cheques on the existing register (policy OD-02) | CE |

### Cus — genuinely new custom — 28

| ID | Pri | Requirement | Proposed mechanism | CI |
| --- | --- | --- | --- | --- |
| BR-023 | Must | Responsibility matrix per landlord agreement; major → landlord, minor/routine → New Sinc… | New responsibility-matrix model (OD-06) | CE |
| BR-024 | Must | Effective-dated monthly maintenance limit per building: amount, currency, warning thresh… | New effective-dated limit model | CE |
| BR-077 | Must | Stage-gated tenant file checklist across five stages — Sales and application, Accounts a… | New configurable checklist model, five stages | CE |
| BR-078 | Must | Checklist amounts reconcile to the approved quotation and lease schedule; no item comple… | Reconciliation on the new checklist model | CE |
| BR-081 | Must | Contract not generated from free-form retyped terms where approved structured values exi… | No standard notion of generating only from structured values | CE |
| BR-083 | Must | Residential and commercial tenancies use distinct clause sets, approval rules and checkl… | Distinct residential/commercial clause sets and approval rules | CE |
| BR-084 | Must | Clause library of legally approved, effective-dated clauses; addendum generated from str… | Effective-dated legal clause library | CE |
| BR-085 | Must | Conflicting or missing mandatory clauses detected and blocked before issue | Conflicting/missing mandatory clause detection | CE |
| BR-086 | Must | Exact clauses issued with each lease stored with it | Issued clause set stored with the lease | CE |
| BR-089 | Must | Handover template selected by building, unit type, bedroom/bathroom configuration, furni… | Handover template selection by unit configuration | CE |
| BR-090 | Must | Room instances generated from unit configuration, not fixed rows; must support more than… | Room instances generated from configuration, not fixed rows | CE |
| BR-091 | Should | Furnished inventory derived from the unit's approved furnishing package; brand alternati… | Furnishing package to item master with variants | CE |
| BR-092 | Must | Inspection header inherits tenant, building, unit, type, lease dates, contact, check-in … | Inspection header with meter readings and DEWA detail | CE |
| BR-093 | Must | Each item captures expected and observed quantity, Present/Not Present/Not Applicable, m… | Per-item expected/observed, condition, damage, charge | CE |
| BR-094 | Must | Condition scale New / Good / Fair / Damaged / Missing / Not Applicable; free-text Yes/No… | Six-point condition scale | CE |
| BR-095 | Must | Move-out compares against the immutable signed move-in baseline; a changed baseline requ… | Immutable move-in baseline and the correction workflow | CE |
| BR-097 | Must | Keys, cards, remotes, locks and devices tracked by type, identifier, quantity, issue/ret… | Key and access-device custody tracking | CE |
| BR-099 | Must | Warnings, breach notices, non-renewals and terminations follow approved workflow with ap… | New notice workflow, human-gated | CE |
| BR-104 | Must | Company-initiated non-renewal records the full fact set and approval; final permissible … | Non-renewal on the new notice workflow | CE |
| BR-129 | Must | Cancellations, failed completions, price changes, waivers, partial collections, refunds,… | New brokerage adjustment/reversal records | **E** |
| BR-130 | Must | Transaction closed only when documents and due diligence are complete, client funds sett… | Closure gate on the new brokerage records | CE |
| BR-134 | Must | Input VAT apportionment for mixed portfolios | Input VAT apportionment for mixed portfolios (blocked T1) | CE |
| BR-136 | Must | IFRS 16 lease assessment: population, contract, identified asset, commencement, enforcea… | IFRS 16 lease assessment | CE |
| BR-137 | Must | Initial measurement: liability from in-scope payments at the approved rate; ROU asset wi… | IFRS 16 initial measurement | CE |
| BR-138 | Must | Subsequent: interest, principal reduction, ROU depreciation, closing balances, current/n… | IFRS 16 subsequent measurement | CE |
| BR-139 | Must | IFRS 16 posted through dedicated statutory journals or an adjustment ledger identifiable… | IFRS 16 statutory journal separation | CE |
| BR-170 | Must | Imports reject invalid dates, duplicate document or cheque numbers, unknown building/uni… | Validation on a new import staging model | CE |
| BR-171 | Must | Source file, upload batch, row number, import user, upload time, validation result, post… | Batch and row audit on the new staging model | CE |

---

## 5. Recommendation

1. **Put the 41 Std/Cfg rows to the client as configuration, not development.**
   That is the commercial conversation, and it is a reduction in scope value, so
   it is the Managing Partner's to have, not mine to apply.
2. **Approve licensed staging before any of the 32 Enterprise-dependent rows are
   started.** They have no test environment otherwise.
3. **Start with the `Ext` rows.** They extend modules we already own, all seven
   are CI-testable, and they need no new environment. Three are done; the
   remaining four are the first executable work package under directive §16.
4. **Hold the 28 `Cus` rows** until the source workbooks in §3 are available. The
   handover-inspection set in particular (BR-089 to BR-097, seven rows) is
   specified in documents this session has not seen. Ten of the 28 arrived there
   by the correction at the head of this document and are new models rather than
   extensions, which is a larger build than the first version implied — the
   responsibility matrix, the five-stage checklist, the notice workflow, the
   brokerage adjustment records and the import staging model.

**Next work package — NS-002: the `Ext` rows that are not policy-blocked.**
BR-045, BR-046 and BR-115 were delivered under that heading. BR-102, BR-106 and
BR-112 remain; BR-116 waits on OD-02. After those the `Ext` bucket is empty and
there is no further work that needs neither a client decision nor a licensed
environment — which makes staging the gating item rather than a parallel one.
