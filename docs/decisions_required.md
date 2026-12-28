# Decisions required

Open questions that block delivery, or that would be answered wrongly if a
developer guessed. Each needs a named owner from the client side. Nothing here
is a technical unknown — these are business, legal, tax and audit judgements.

Status: **Open**, **Answered** (with the answer and who gave it), or **Closed —
built**.

---

## B. Blocking the Stage 1 blueprint

### B1. The BRD — Answered (received 6 October 2026)

`NSPM_requirements.docx`, "Business Requirements Document and User Guide —
Odoo Property Leasing, Management and Brokerage System". 12,700 words, 28
tables, sections 1–11. Stage 1 is unblocked and underway.

Two things it settles that the build brief had differently, and the BRD wins:

- The permitted cheque schedules are **1, 2, 3, 4, 6 and 12** (§9.2), and a
  non-standard schedule is blocked "until approved by the Leasing Director or
  Leasing Manager" — **both** roles, not one. See O2.
- The second entity is **Sinclair Real Estate Brokers LLC** (§11 OD-01). See N1.

### B2. Which document is the contract baseline — Answered

`NSPM_requirements.docx` as received 6 October 2026, sections 1–11. Requirement
IDs follow the §11.1 template: **BR-NNN**, seeded there with BR-001..BR-003.

## C. Client-money and regulatory treatment

### C1. Owner-management client money — Partly answered (OD-02)

**Confirmed by the BRD:** both head-lease and management-only arrangements
exist. Where tenant cheques are in the landlord's name, New Sinclair collects
them and deposits each into **the landlord's bank account on the applicable
rental due date**. The system records landlord/payee, linked tenant obligation,
due date, custody, deposit date, deposit evidence, and cleared or bounced
status. These cheques and their proceeds are owner funds and are **never** New
Sinclair rental revenue or company cash. Owner statements are issued half-yearly
or yearly per the approved landlord agreement.

**Still open, per OD-02:** the landlord bank-account record, deposit
authorisation, and exception handling for held or replaced cheques. Also still
needed and not in the BRD: the control account to use, and whether RERA imposes
a prescribed account structure.

**Owner:** Finance / client's auditor.

### C2. Brokerage client funds — Open

Deposits, reservation amounts and sale proceeds may sit in a company bank
account but must be separately identified, restricted and never recognised as
revenue. Same questions as C1, plus whether escrow rules apply to off-plan
proceeds.

**Owner:** Finance, with legal confirmation.

---

## T. Tax

### T1. Input VAT apportionment method for mixed portfolios — Open

Residential rent is exempt, commercial is standard-rated, so input VAT on a
mixed building is recoverable only in part. The FTA permits more than one
apportionment basis and the choice is the taxpayer's, subject to approval.

Needed: the basis (floor area, rental value, transaction count, or an approved
special method), whether a special method has been agreed with the FTA, and the
annual wash-up treatment. The mechanism will be built parameterised; the method
is not ours to choose.

**Owner:** Tax advisor.

### T2. Transfer pricing between the two companies — Open

Service fees, commissions and cost recharges between New Sinclair Property
Management LLC and Sinclair Real Estate Brokers LLC need an arm's-length basis
and supporting documentation under UAE corporate tax.

**Owner:** Tax advisor.

---

## A. IFRS 16 — every item here needs Finance and auditor sign-off

Statutory books apply IFRS 16; management accounts exclude it. The mechanism can
be built now; none of the following may be chosen by a developer, and a
confidently wrong schedule is worse than an unfinished one.

| # | Question | Owner |
| --- | --- | --- |
| A1 | Lease population — which contracts are in scope | Finance + auditor |
| A2 | Discount rate: incremental borrowing rate by term and currency, and its source | Finance + auditor |
| A3 | Enforceable term, and which renewal/termination options are reasonably certain | Finance |
| A4 | Exemptions taken: short-term, low-value, and the thresholds | Finance |
| A5 | Payment scope: which components are in the liability (fixed, in-substance fixed, variable) | Finance + auditor |
| A6 | Modification and remeasurement rules | Auditor |
| A7 | Transition method and date | Auditor |
| A8 | Chart-of-accounts mapping for ROU, liability, depreciation, finance cost | Finance |
| A9 | Cash-flow statement classification | Auditor |
| A10 | Disclosure set required | Auditor |

### A11. Sublease classification — Open, and specifically flagged

Sinclair head-leases buildings and sublets the units, which makes it an
**intermediate lessor**. Whether each sublease is a finance or operating lease
under IFRS 16 is a judgement with a material effect on the statutory position.
It is not a configuration value and will not be decided here.

**Owner:** Auditor.

---

## O. Operational policy

### O1. Maintenance responsibility where the contract is silent — Open

Major to landlord, minor and routine to Sinclair is the stated rule. The routing
for unclear cases needs a named approver and an escalation path.

### O2. Non-standard cheque schedules — Answered (§9.2)

1, 2, 3, 4, 6 and 12 are permitted. A non-standard schedule is blocked "until
approved by the **Leasing Director or Leasing Manager**" — either role may
approve. Built as of PR #10 for the schedule values themselves; the approval
gate needs the Pending Approval lease state, which does not yet exist.

Still open: whether the approval is per lease or a standing exception.

### O3. Mandate stage gate for brokerage — Open (§3.2)

The BRD confirms this is a **configurable stage gate, not one rule**: the stage
by which a completed mandate is required varies by transaction type, represented
party and deal circumstances, and progression past it is blocked unless an
authorised documented exception is approved.

Needed: the actual configuration — which stage per transaction type and
represented party — and who may authorise the exception.

### O4. Ejari submission — Open

No approved interface is available. Confirm that controlled manual submission
with evidence capture is acceptable for go-live.

### O5. Landlord DEWA accounts — Open

Around 120 DEWA accounts are in the landlords' names. How bills reach Sinclair
is unresolved, and it determines whether mailbox ingestion is viable at all.

**Owner:** Client operations.

---

## D. External dependencies outside our control

### D1. Banking host-to-host — Open

The bank's file specification, certification and test cycle are the bank's.
Until certification, the delivered path is WPS SIF generation plus portal upload
and statement import. **Needed: the bank's specification pack and a named
contact.**

### D2. DEWA — no third-party interface exists

The official DEWA interface is restricted to banks and collection agencies under
partnership agreement. We will not build against an API we cannot obtain. Bill
ingestion by monitored mailbox with AI-assisted extraction and a staged human
approval before posting is the delivered path. No extracted figure posts
unreviewed.

**Status: Closed — approach fixed.** Open only insofar as O5 is unresolved.

### D3. Company maintenance app — Open

Whether the provider exposes an API, and its authentication and request-ID
semantics. If there is no API, the outage-fallback path is built and the
dependency logged; the integration is not simulated.

---

## N. Naming and data

### N1. Second company's legal name — Answered (OD-01)

**Sinclair Real Estate Brokers LLC.** The build brief was right and the
September user guide ("Sinclair Real Estate") is wrong; the guide needs
correcting before it circulates.

Still open, per OD-01: legal registration and tax details for each entity,
intercompany agreements and pricing/allocation rules, opening due-to/due-from
balances, settlement/netting process, consolidation and elimination
requirement, and whether and when Seventh Heaven is activated. Seventh Heaven
stays **inactive** unless separately approved.

### N2. Sample data must not reach production templates

Tenant names, unit numbers, salaries and dates from the source workbooks must
appear in no production template, default or export. The sample portfolio loader
is for demonstration databases only.

**Note:** as of 16 September the production database was displaying sample
portfolio figures (6 buildings, 100 units, AED 7,622,400 contracted rent).
Confirm whether that was deliberate and whether it has been cleared.

---

## OD. BRD §11 items not covered above

The BRD's own open-decision table. OD-01 is answered at N1, OD-02 at C1, OD-03
partly at O2. The rest are carried here so §11 maps cleanly onto this register.

### OD-03. Product eligibility and commercial rules — Open

Precise yearly, monthly and daily eligibility, approval limits, pricing, deposit,
refund, cancellation and notice rules. Daily rentals are **exceptional** and need
explicit approval within expressly authorised properties (§1.1, §2.1).

Blocks: product configuration, the daily-rental exception workflow, and
acceptance scenario §9.2 "create a daily stay only through exception approval".

### OD-04. Portfolio counts and emirate priority — Partly answered

**Confirmed:** residential is primary; commercial and mixed-use are included;
Dubai is the current geography with later UAE expansion. **Still needed:**
current counts by property and use type, furnished inventory, and which emirates
follow Dubai.

### OD-05. Payment methods and custody controls — Open

Confirm PDC, bank transfer, card, cash, online payment and direct debit, and the
custody controls for each. §1.3 says all methods in the document apply at go-live
"subject to the applicable transaction, user access and approval controls" — the
controls themselves are not specified.

Blocks: journal design, reconciliation and audit requirements.

### OD-06. Approval matrix and segregation-of-duties rules — Open, and blocking

**This blocks two Stage 1 deliverables**: `approval_matrix.md` and
`role_access_matrix.md` cannot be completed without it. BRD §8.4 gives
principles only — least privilege, no self-approval of lease changes, supplier
changes, bank details, refunds, write-offs or payments above limit, restricted
identity and bank documents, full action logging. It does not give the limits,
the approvers, or the role-to-permission mapping.

The twenty roles are fixed by §2.3. What is missing is who approves what, and at
what value.

Every *(proposed)* role in `status_matrix.md` is waiting on this.

A case of the missing mapping, found on 28 December 2026 (NS-028): §4.2 gives
every enquiry an assigned agent, and the enquiries are Odoo's own CRM pipeline
(NS-017, NS-024), which opens only for somebody holding CRM's own user right.
None of this module's leasing roles carries it, so on a database set up by
role alone a Leasing Agent cannot open an enquiry assigned to them. Which of
the twenty roles work enquiries is the client's answer; giving a role the
right is then one line on its group, or a tick on each user until it is.

### OD-07. Required integrations and source systems — Open

§8.5 lists *possible* integrations: property portals, website forms, WhatsApp,
email, e-signature, payment gateway, UAE tenancy registration, bank statements,
Excel reporting, existing accounting or document systems. "The business must
confirm which integrations are required." For each approved one: owner, data
mapping, security, error handling, retry, monitoring, reconciliation.

Note §2.2 holds government portal submission, biometric devices and external
listing portals **out of scope** until feasibility and commercial terms are
agreed.

### OD-08. Templates, numbering, notification wording, retention — Open

Needed for contracting, communication and compliance. §8.3 catalogues the
templates required; the content, numbering rules and retention periods are the
client's.

### OD-09. Opening data volumes, quality, cutover date, retention — Open

Blocks `migration_plan.md` beyond its structure. §8.6 fixes the method —
extract, clean, de-duplicate, map, test load, reconcile, approve, final load,
archive, with no record or amount omitted without a documented reason — but not
the volumes or the date.

### OD-10. Service levels, support hours, backup/recovery, environments — Open

For the implementation and support agreement.

### N3. BR-018: who releases a unit — the two specs disagree

`docs/status_matrix.md` §1 gives **Draft → Available** to the **Property
Administrator**. `docs/requirement_response_matrix.md` BR-018 says in its
Approach column that *"release is a Leasing Manager action"*, and the code
follows the matrix: `c2p.unit._check_release` requires
`group_property_manager`.

Both documents are ours, so this is not a BRD conflict to be escalated — it is
a drift between two of our own specs, and CLAUDE.md says to flag rather than
resolve it silently. The code has not been changed: moving the gate to
Property Administrator would *widen* who can put a unit on the market, and
that is a control change, not a tidy-up.

Resolving it needs one line from the client, and it belongs with OD-06 since
it is a role-to-permission question. Whichever way it goes, the losing
document is corrected in the same change.

### OD-11. Cheque holds: who approves one — Open, and blocking BR-187

A hold defers money the business has already contracted for, so it is a credit
decision rather than an administrative one. Neither the BRD nor the client's
accounts workflow (§7.7) says who may grant it.

`group_property_manager` holds the gate meanwhile, because it is the closest
role this module defines and `decided_by_id` records the actual person, so
re-pointing it at the real role later loses no history. The refusal that a
request cannot be approved by whoever raised it does **not** wait on this
decision: it is the half of the control a wrong role mapping would not weaken.

Depends on OD-06, which owes the whole role-to-permission mapping.

NS-025 gave the answer somewhere to live without supplying it. A hold raised
while approvers are named on the Cheque hold approval type is decided by them,
in Odoo's Approvals app, and `group_property_manager` holds the gate only for a
hold raised while nobody is named. Who to name is OD-40.

### OD-12. Cheque holds: what penalty applies — Open

The client's workflow says a hold is recorded "including applicable penalties,
where approved" without stating when one applies, how it is calculated, or
whether it is waivable.

BR-187 therefore records an amount and does not derive one. Raising it as a
receivable is a charge under BR-110 and is deliberately not built until the
policy exists: a default of zero is visible as a decision not yet made, whereas
an invented formula would quietly become the policy.

The same decision owes whether a cheque may be held **more than once**, and
whether a repeat attracts a higher penalty. The mechanism allows it — an
approved hold is finished, so a tenant who needs more time raises a new
request — and no limit is enforced, because a limit invented here would become
the policy by default.

### OD-13. The acquisition document checklist — Answered 15 December 2026

The client sent *Document Checklist From Owner After The Finalization Of The
Building*: seventeen numbered items. It is seeded verbatim, in the client's
order, by `c2p_property_lease/data/document_requirement_data.xml`, and BR-038
is built against it for acquisitions.

What the list changed against the reconstruction from the 26 November
documents: it adds the **Floor Affection Plan**, the **AutoCAD file**,
**cheque copies** and a catch-all **Other documents**; it makes the insurance
certificate conditional ("if any"); it puts the **LOI – Head Lease Offer**
first; and it treats the unit list and the DEWA premise numbers as **one
item**. Two items are conditional and one is a catch-all; those three are
optional and never block. The other fourteen are mandatory.

Still open, and registered separately because it is a different question: the
list's title says it is collected *after* finalization, while the flow chart
has some ownership documents collected *before* Finance costs the building.
Which ones is OD-22.

---

### OD-14. "Average" operating expenses in unit costing — Open

`Workflow_Accounts Department.docx` §1.2 says to include "average maintenance,
DEWA, utilities and other operating expenses" in the unit cost. It does not
say averaged over what — a budget, the previous year's actuals, or a standing
rate per building.

BR-122 therefore holds the cost base as a table the client fills in per
building (`c2p.operating.cost.line`), so whatever they enter is the average
they meant. No formula derives it, because a formula invented here would
become the policy and would be invisible once the numbers looked plausible.

---

### OD-15. The target margin on unit pricing — Open

The Unit Costing workbook prices every unit at **cost x 1.2** on every
building sampled. Whether 20% is fixed across the portfolio, or varies by
building, unit type or location, is not stated anywhere.

`target_margin_pct` therefore defaults to 20 and is a field. A constant would
have made one building's commercial decision into the system's rule.

---

### OD-16. Renewal fee within the quoted band — Open

The management LOI §9 entitles the company to charge the tenant "**AED
500-1,000 per tenancy contract**" on renewal. What decides where a given
renewal falls in that band — unit type, rent, tenure, negotiation — is not
stated.

BR-126 records the amount charged and does not derive one. The first-year
commission in the same section is unambiguous at 5% of annual rent and needs
no decision.

---

### OD-17. Which management contract list is current — Answered from the data, confirmation still needed

The `Buildingwise PL.xlsx` workbook contains two sheets both headed "as on
11.04.2026" listing the 25 management contracts. They disagree on at least two
buildings, by 1.6m and 1.2m respectively.

A full read of the workbook on 12 December settles which is current, on four
pieces of internal evidence: the sheet tabbed `18-05-26 (2)` carries a renewed
contract for one building where the other still shows the expired term, adds
two columns the other lacks, corrects one contract value, and replaces a
placeholder revenue figure that in the older sheet is a formula pointing at a
*different* building's revenue.

The landlord payment schedule in `fundflow projectiom.xlsx` is the arbiter,
because it derives each contract value as the sum of its own instalments
rather than carrying a typed figure. Against it, **six contract values or
dates are wrong in both sheets**, and one building with a full instalment
schedule is **absent from both** — so the portfolio is 26 buildings, not 25.

What remains open is confirmation, not identification: the client should
confirm the six figures and that the 26th building belongs on the register.
Still migration data rather than a rule, so it blocks nothing in the build.

---

### OD-18. Is the rent-free period stated in months or in days — Open

`c2p.head.lease.grace_months` drives the landlord's annualised cost from
19.0.1.30.0, and therefore break-even, coverage and margin on every screen the
business uses to decide whether to take a building.

The client's management-contract list divides by months and carries halves —
39, 40, 40.5, 41.5 — and their cheque schedule takes the grace as gaps between
instalments rather than a rent-free stretch at the front. So the model stores
months. BRD §4.1.1 names the period in **days**, which is why
`free_period_days` is kept and derived from the months rather than typed
beside them.

The question is which the signed agreements actually state. It matters because
the conversion is not lossless in principle: the 19.0.1.30.0 migration turns
existing day values into months at 365/12, and that round-trips to the same day
count, but a figure that was decorative is now load-bearing. If the agreements
state days, the stored unit should be days and the months derived; if months,
it is already right.

Evidence received 15 December: the Payment Schedule (Appendix 2) states the
grace period as a **date range** - "Grace Period free of any rent [from] to
[to]" - and the head lease's Article One has a blank "Grace Period" beside the
contract period. A date range is the primary fact; both months and days derive
from it. That points towards storing grace start and end dates and deriving
`grace_months` from them, which would settle this question rather than pick a
side of it.

The mechanism is built either way and the direction of the derivation is a
one-line change. Until this is answered, a converted figure on a pre-existing
head lease is an estimate standing in for a fact, and new records should have
the months entered from the agreement.

---

### OD-19. Should the contract total be the stored figure rather than the annual amount — Open

`c2p.head.lease.annual_amount` is the nominal rent for a year. The client does
not hold that figure. They hold the **contract total** for the whole term, the
start and end dates, and the instalment schedule; the annual figures on their
contract list are derived from those.

For a term that is a whole number of paying years the two forms are
interchangeable. For the 15-, 26- and 27-month contracts in the portfolio there
is no well-defined "nominal annual rent" at all, and whoever enters the head
lease has to perform a division the client never performs.

Storing the contract total instead would remove that division, match the source
documents, and make the amortisation a single derivation from facts on the
record. It would also change a required field that the importer writes, the CEO
dashboard sums and the opportunity conversion populates, so it is a larger
change than 19.0.1.30.0 and is registered rather than taken.

Not blocking: `annual_amount` with `grace_months` produces the correct
annualised cost today for every term length. This is about which figure a user
is asked to type.

---

### OD-20. Should a never-let unit accrue vacancy loss — Open

`c2p.unit.vacancy_loss` from 19.0.1.31.0 follows the client's vacancy register
exactly: annual rent / 365 * days, counted from the date the last tenancy
**expired**. A unit no tenancy has ever ended on has no expiry date, so by that
formula its loss is zero.

That is right for the register they keep, which lists units that fell vacant.
It is wrong as an account of what a head-leased building costs. The company
pays the landlord from the first instalment whether or not a single unit is
let, so a newly acquired building's unlet stock is losing money from day one
— and reporting zero for it is the optimistic direction to be wrong in, which
is what the break-even corrections earlier this month were about.

The build does not decide this. It reports such units as `never_let` on the
unit, counts them as **Empty, Never Let** on the building and the board, and
leaves their loss at zero, so the exclusion is visible rather than silent. The
question for the client is whether those units should instead accrue from the
head lease's start, or from the date the unit was released for letting, or
stay out of the figure as their register keeps them.

The obvious technical answer — accrue from the head lease start — needs the
building's current head lease, which is a non-stored compute, and a stored
field cannot safely depend through one. So the answer also decides whether
that date has to be stored on the unit at release.

---

### OD-21. Vacancy loss at market rent or at the last tenancy's rent — Open

The client's vacancy register carries an "Amount" per unit and computes loss
from it, without saying which rent it is. 19.0.1.31.0 uses the unit's
**market rent**, because that is the figure the rest of the module already
treats as the cost of vacancy — the board's "vacant market rent" is defined on
it — and because it is the rent the unit would earn if let now.

The alternative is the rent the departing tenant paid. The two differ by
whatever the renewal uplift would have been, which the rent rolls show running
from about 3% to 13% per unit. On a building with a dozen units empty that is
not a rounding difference.

Not blocking: the formula is a one-argument change in `_compute_vacancy`. This
is about which figure the client means.

---

---

## Scope boundaries confirmed

### Payroll is out of scope — confirmed 12 December 2026

The Master Implementation Directive §11 held HR and payroll out of scope
pending commercial confirmation. That confirmation is given: **payroll is not
included.**

This needs saying to the client rather than only recording here, because
**their own process assumes the opposite.** §13 of the Accounts Department
workflow they supplied on 26 November puts payroll inside the Accounts
Department's process — monthly payroll from HR attendance, staff loans,
salary advances and deductions — and describes it as part of the month-end
cycle. Someone on their side is expecting it.

Two consequences for the build:

- Nothing in `BR-001`…`BR-187` covers payroll, so no requirement row changes
  and no gate notices the omission. The silence is correct and is easy to
  mistake for an oversight, which is why it is written down here.
- The Accounts workflow's month-end sequence references payroll as an input.
  Where a report or a close process depends on it, the dependency is on a
  figure the client will produce outside this system, not on a module.

Staff-cost figures already appear in the build as an **operating cost**
category — `salary`, the watchman — because the Head Lease Agreement Article
Four puts the watchman on New Sinclair and the costing workbook carries the
line. That is a building's cost base, not payroll: an annual figure the
client maintains per building, with no employee, attendance or deduction
behind it. The two should not be conflated in a conversation with the client.

### OD-22. Which owner's documents are needed before Finance costs a building — Open

The owner's checklist (OD-13) is titled "after the finalization of the
building", and the takeover workflow collects it at step 3, after the head
lease offer is agreed. The flow chart, however, has Business Development
"collect initial property and ownership documents" and "submit property
details and documents for evaluation" **before** Finance reviews "proposed
property and unit details".

So some of the seventeen are needed earlier than the rest, and the client has
not said which. The seed takes the three the flow chart's own words name —
**Title Deed**, **Owner's Documents**, and the **List of Units with Sizes and
DEWA Premise Numbers**, without which Finance has nothing to cost unit by
unit — and holds the hand-off to Finance until those are collected. The rest
are collected and verified during Documentation, the stage the client's BDM
workflow puts them in, and hold up the creation of records and the Handover.
(Until NS-016, 23 December 2026, they also held up entry to that stage.)

The stage is a field on each requirement, editable from Configuration, so the
answer is a data change, not a code change. Until it is confirmed, the split is
this document's reading of the flow chart and not the client's policy.

---

### OD-23. The owner's checklist for an owner-managed building, and the head-lease LOI — Open

The pack sent on 15 December mixes two operating models. The checklist's file
name says it is for "doing the head lease agreement", and item 1 is an
"LOI – **Head Lease** Offer". But the only LOI template in the pack is the
**Management** LOI: 3% management fee, tenancies in the owner's name, no rent
paid to the owner. No head-lease LOI template has been supplied.

Items 11, 13 and 14 (signed head lease, payment schedule, cheque copies) only
exist under a head lease. Applied to an owner-managed building they would hold
the acquisition up for ever on documents that will never be produced.

The pipeline converts every opportunity into a head-lease building today, so
the seeded list and the pipeline are consistent. They stop being consistent
the day an owner-managed building goes through it. Owed by the client: the
head-lease LOI template, and which of the seventeen an owner-managed building
needs. The mechanism will be a per-requirement operating-model filter; the
values are not invented here.

---

### OD-24. Site inspection: which statuses, and are photographs mandatory — Open

The Business Development workflow received on 22 December 2026 lists
"Inspection Status" and "Photos / Videos Upload" under Site Inspection and
says nothing more about either.

Built: three statuses — **Pending**, **Suitable**, **Not Suitable** — which is
the least that lets the stage end one way or the other. A building cannot
leave Site Inspection while Pending, and one found Not Suitable can only be
declined. Photographs and videos can be attached and are counted, and **none
is required**.

Owed by the client: the statuses they actually use, and whether an inspection
with no photograph should be allowed to move on. The statuses are a selection
and the photograph rule would be one line in the gate; neither is guessed.

---

### OD-25. Does an open snag hold up a handover — Open

The same workflow adds, in handwriting beside Building Handover, "Also add
snag list". It does not say what the list is for at the moment of handover.

Built: snags are recorded against the building, each with who raised it and
who resolved it. A handover **can be completed with snags still open**; they
are named in the handover log and stay on the building. It needs the handover
date and the unit inventory confirmation, and nothing else.

Owed by the client: whether any open snag — or a snag of some kind — should
stop the handover, and whether the keys and access cards received must match
a number stated somewhere. Both counts are recorded and neither is checked,
because nothing supplied says what they should equal.

---

### OD-26. "Expected Revenue" beside "Expected Rental Income" — Open

Building Calculation lists both, with Building Lease Cost, Operating Expenses
and Profit Margin. Two figures called income and revenue on one screen are
either the same number or one of them is net of something, and the document
does not say.

Built: Expected Rental Income is the indicative annual rent; Building Lease
Cost and Operating Expenses are what they already were (BR-122); the margin is
shown as an amount and, new, as a percentage of the rent. **No separate
Expected Revenue figure has been added**, because the only candidates are the
rent again or the margin again under a second name.

Owed by the client: what Expected Revenue is, in terms of the other four.

---

### OD-27. Vacancy, bad-debt and discount allowances in an acquisition costing — Open

The costing workbook's EXPENSES sheet lists eleven expense lines and no
allowance. Three other documents carry allowances the costing does not:

- the projected fund-flow sheets deduct a **vacancy loss** and a **bad debt**
  line, each written as a percentage of income;
- the building-wise P&L has columns for **current vacancy loss**, **expected
  vacancy loss** and **other indirect expense** between revenue and net profit;
- the management-contract list has a **maximum discount %** column per building;
- Accounts workflow 1.4 asks for the "expected occupancy level" before a
  building lease is finalised.

Built: none of them. An acquisition is costed on landlord rent plus the
operating lines, against full indicative rent, and break-even is reported as
the occupancy that covers it. Applying an allowance would move every margin
shown to management, and the percentages in the fund-flow sheets are a
cash-forecast convention from one year's sheet, not a stated underwriting rule.

Owed by the client: whether an acquisition costing should assume less than
full occupancy; if so, the vacancy and bad-debt percentages to use and whether
they vary by building; whether "maximum discount %" is an input to the costing
or a limit on Leasing afterwards; and whether a share of indirect (office)
expense is charged to a building at this stage.

---

### OD-28. "Initial deposit" beside the 5% security cheque — Open

Payment Schedule (Appendix 2) has a row **Initial Deposit** and, under it, a
row **Undated Security Cheque (5%)**, followed by up to twelve instalments. The
landlord's acknowledgement at the foot mentions only "the above 5% deposit".
Head Lease Art. 18 defines the security cheque and nothing else.

Built: the acquisition record carries the security cheque - 5% of the annual
rent by default, editable, returnable, kept out of the cost base - and passes
it to the head lease on conversion. **No Initial Deposit figure has been
added.** The schedule's twelve instalment rows are covered: a head lease can
already be paid in 1, 2, 3, 4, 6 or 12 cheques.

Owed by the client: whether Initial Deposit is a second sum (and if so whether
it is returnable, an advance against the first instalment, or a cost), or a
heading for the security cheque row beneath it.

---

### OD-29. Four things the costing sheets do differently from each other — Open

The unit costing (NS-010) follows the workbook's method. On four points the
sheets do not agree among themselves, so each is an input on the record and
none is a rule:

1. **The margin.** Asking rent is cost plus 20% on some sheets and plus 10% on
   others. Built: the record's target margin, default 20, editable.
2. **Months of expenses.** One sheet spreads the rent over the term and the
   expenses over one month more. Built: "Months Of Expenses", empty meaning
   the whole term.
3. **Shops and typed costs.** Some sheets cost shops, or whole unit types, at
   typed figures and not by area; on one, the typed costs add up to less than
   the building's. Built: a typed annual cost per unit, and the difference
   shown as "Cost Not Carried By Any Unit" rather than left invisible.
4. **The sourcing commission.** It is on the expenses sheet and so is
   multiplied by the term like a yearly expense, though it is paid once.
   Built: a cost line like the others, which reproduces the sheet.

Owed by the client: when the margin is 20% and when 10%; whether the extra
month of expenses is intended; whether shops are always costed at a flat
figure and what that figure is based on; and whether the commission is a
yearly or a one-off cost.

---

### OD-30. Business Development enters the costing before Finance — Open

The client's flow chart puts costing in Finance's lane, after the hand-off.
On 23 December 2026 C2P decided, while entering the first building, that
Business Development may enter the lease cost and the running costs from the
lead, and that Finance confirms them (NS-013). That is a departure from the
chart as drawn, made by the supplier, and it is the client's to confirm.

Built so that either answer is a one-line change:

- before the hand-off (New Building Lead, Site Inspection, Building Details &
  Inventory) Business Development can enter and change the lease cost and the
  cost lines;
- from With Finance on they can read them and not change them;
- "costed" is still a step only Finance can take.

**Asked of the client:** should Business Development enter cost figures at
all, or only the landlord's asking rent, with every cost left to Finance?

---

## Commercial columns are not a developer's to fill

BRD §9.1 requires the requirement-response matrix to carry **estimate, one-time
cost, recurring cost and optional cost** per requirement, so that the client can
evaluate like-for-like on functional alignment, completeness, risk, timeline,
support and total cost of ownership.

Those columns will be left empty in `requirement_response_matrix.md` with the
functional classification complete. Effort and price are C2P commercial
decisions, not inferences from a specification.

### OD-31. When each tenant document is enforced, and at renewal — Open

The swimlane lists the tenant's documents by stage and names no approval step.
Built on 23 December 2026 at C2P's direction (NS-016): application documents
before signing, application and contract documents before activation, move-in
documents before keys are handed over, move-out documents before the case
closes. A renewal keeps the verified application papers that are still in date
and asks for the contract documents again. Sinclair to confirm each point, and
whether an identity document must be verified afresh at renewal.

### OD-32. When a cheque enters the accounts, and how rent is invoiced — Open

C2P chose on 23 December 2026, to build NS-018: a tenant's cheque is posted when
it is **deposited**, not when it is received; rent is **one invoice per agreed
instalment**, raised as a draft for finance to post, with the income released
monthly by Odoo's deferred revenue. Sinclair's finance team to confirm both
before any real balance is loaded. Also theirs to supply: the Tenant Deposits
account, and the deferred revenue account and journal.

### OD-33. Is a commercial rent quoted with or without VAT — Open

A commercial invoice adds 5% to the agreed rent. The cheque schedule is drawn
from the agreed rent alone, so if that figure is before VAT, every commercial
cheque falls short of its invoice by the VAT. The system leaves the difference
owing, which is correct and probably not what anyone wants.

**Asked of the client:** is the agreed commercial rent before or after VAT, and
is the VAT collected on the same cheque, or on its own?

### OD-34. Rent for part of an instalment when a tenant leaves early — Open

Move-out dues include every instalment dated on or before the move-out date, in
full. The BRD does not say whether the days after the tenant leaves are credited
back, so nothing is calculated.

### OD-35. How landlord rent is booked — Open

Two of the client's own documents describe this differently.

- **BRD §4.1.2 (BR-028), §6.4.1 (BR-139, BR-141):** contractual landlord bills,
  and the rent "spread over the service period regardless of payment dates,
  free periods, deposits or PDCs", leaving a prepaid or accrued balance.
- **Accounts Department workflow §5.1–5.2:** "Record the total landlord rent
  for the full contract period as advance rental expense", then move it to
  rental expense monthly.

Both charge the same cost to the same months. They differ in the balance sheet:
under the workflow the whole unpaid contract is owed to the landlord, and held
as an advance, from the first day.

C2P chose the BRD's on 24 December 2026 and built NS-019 on it: one bill for
each cheque date, so that what is owed is what has fallen due and any VAT sits
on its own instalment. A landlord cheque enters the accounts when it is
presented, as a tenant's does when it is deposited (OD-32).

Since NS-020 the bills are drafts spread by Odoo's deferred expenses, and the
difference between the two shapes is no longer in the code. It is when finance
posts: each bill as it falls due is the BRD's shape; every bill of the contract
on its first day is the workflow's.

**Asked of the client:** which presentation Sinclair's finance team and its
auditor want. Also theirs to supply: the cost account and any tax on the Head
Lease Rent product, and Odoo's deferred expense account and journal.

### OD-36. Does a rent-free period delay the cost — Open

BR-028 spreads the rent over the service period "regardless of ... free
periods". The client's Landlord Rent and Lease Accounting workbook starts its
recording period once the free period has ended, and divides the rent by those
days alone. The client's management contract list does the opposite and spreads
the contract over every month of the term, rent-free ones included, which is
also what break-even and coverage are computed from here.

Built: every landlord bill carries the lease's first and last day as the
period its rent is for, the BRD's reading and the one the building's other
figures already use. **Rent Charged From** on the head lease lets finance state
a later first day, and a bill not yet posted follows it.

How the period is divided is Odoo's own setting (Accounting, Deferred expenses,
*Based on*: days, months or full months). It is one setting for every deferred
expense of the company, not one for rent. The client's workbook divides by
days.

**Asked of the client:** which rule applies, whether it is one rule or the
auditor's choice per agreement, and whether the company's other prepaid costs
can be divided on the same basis as rent, since Odoo has one setting for both.

### OD-37. VAT on landlord rent — Open

No VAT is put on a landlord bill. The client's schedules show one head lease
where VAT on a commercial shop is inside the instalment cheque, and the
portfolio mixes residential buildings, buildings with shops and single shops.
Which head leases carry VAT, on what share of a mixed building, and whether the
cheque is written with the VAT inside it, cannot be read off the agreement
record. BR-134 already makes the apportionment method the client's.

Until this is answered finance adds the VAT on the draft bill where the
landlord charges it. A bill posted without it under-claims; it does not
over-claim. The tax is deliberately not read from the Head Lease Rent product:
it is one product for every head lease, and Odoo gives a product the company's
default purchase tax when it creates it, so the product can carry a tax nobody
chose. Once this is answered the answer belongs in standard set-up, on a
product for each treatment or on the landlord's fiscal position, and the bill
can take it from there.

### OD-38. When the document hold, the second-person rule and the copy rule go back on — Open, and blocking go-live

BR-038 and BR-077 hold a step until its mandatory documents are in, and the
client's flow chart has one department collect a document and another verify
it. Both are built and both are on in a database nobody has configured.

On 24 December 2026 C2P asked for both to be relaxed for the period before the
client's people and papers are in the system, when one person walks a building
or a tenancy through with nothing to attach and no second login to verify with.
They were made company settings for that reason and not removed (NS-021):
*Hold a Step Until Its Documents Are In* and *A Second Person Verifies
Documents*, in Settings, Property Acquisition, Documents.

While the hold is off a database is not doing what BR-038 and BR-077 require.
Every step that passes with documents outstanding says so on its own record,
and switching either setting is noted on the company's contact, so the period
and its effects can be read back afterwards.

A third rule joined them on 26 December 2026 (NS-027): *A Document Is Received
With Its Copy*. A document cannot be marked Received or Verified until its copy
is attached to the checklist. NS-021 had left that one alone on purpose, and
the client's first reviewer was then stopped by it on 25 December, ticking a
document with no file to hand. C2P asked for it to be switchable for the review
period on the same footing: on in a database nobody has configured, switching
it noted on the company's contact, and a document marked with nothing attached
says so in its own history. BR-038 as catalogued asks for a checklist with a
verifier and a date, and BR-039 restricts who may see the copies; neither row
says in words that a document is not Received until its copy is attached. The
rule is this build's reading of what Received means, so it sits in this
decision with the second-person rule. If the BRD's own section 4.2.1 says more
than its row does, the BRD wins and the answer below settles it.

**Asked of the client:** confirmation that all three rules are to be on from
go-live, and whether any record created while they were off is to be brought
up to the rule first - its documents collected with their copies and verified
by a second person - or accepted as it stands.

### OD-39. Which stage wins an enquiry — Open

BR-033 names the eleven stages an enquiry passes through and does not say at
which one it counts as won. Odoo needs one stage marked so: it is where the
pipeline's expected revenue becomes won revenue, and what a report of won
enquiries counts.

The set-up marks the last, Moved In, as Odoo's own pipeline marks its last
(NS-024). Contract Signed is the other reading: the enquiry is commercially won
when the contract is signed, and Registration Pending and Moved In are then
delivery.

**Asked of the client:** whether an enquiry is won at Moved In or at Contract
Signed. Either way it is a tick on the stage in CRM's configuration and needs
no development.

### OD-40. Who is named on the three approval types, and how many must approve — Open

NS-025 moved the decision on a cheque exception, a cheque hold and a
third-party undertaking into Odoo's Approvals app. Each has an approval type
there, and each type is delivered with nobody named on it. Until somebody is, a
request is decided as before: on its own record, by a property manager who did
not raise it.

The BRD answers part of this and not the rest. §5.1 gives a cheque exception to
the Leasing Manager or the CEO (BR-075). §4.2.3 asks for management approval of
an undertaking without saying whose (BR-045). The accounts workflow §7.7 does
not say who grants a hold at all (BR-187, OD-11). None of them says how many
approvals are needed, or who stands in when the person named is away.

Two things hold whatever the answer. The person who raised a request is left
off it, and a type that then names too few others leaves that request on the
old rule rather than sending it to nobody. And an approval type belongs to one
company, so the second entity (BR-004) is not sent to the first one's approvers
and needs an answer of its own.

**Asked of the client**, for each of the three types: the people to name, and
whether one approval is enough. It is set-up in Approvals' own configuration and
needs no development. Depends on OD-06 for the roles behind the names.
