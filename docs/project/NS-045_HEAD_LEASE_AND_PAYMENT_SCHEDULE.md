# NS-045 — Head Lease Agreement and Payment Schedule print from the deal

**Task.** The client's written points of 2 January 2027 (Business Development,
point 6) ask that, once the owner approves the offer, five documents are
produced from their templates: Head Lease Agreement, NOC for Ejari, NOC for
Advertisement, Management Contract Letter and Payment Schedule. Three printed
already (NS-039, NS-040). This adds the other two.

**Repository status.** Branch `ns-045-head-lease-and-payment-schedule` off
`main`. One module: `c2p_property_lease` → 20.0.1.71.0.

**Standard first.** Rung 4: two QWeb reports on a record we already own, in
the shape of the existing owner documents. Odoo has no standard record for a
head lease or its cheque appendix.

**Implemented.**
- `report/head_lease_documents.xml`: `report_head_lease_agreement` (the
  client's eighteen articles, with the owner, plot, location, configuration,
  unit counts, annual rent in figures and words, cheques a year, rent-free
  months, contract period and the security-cheque percentage from the deal)
  and `report_payment_schedule` (Appendix 2: period, grace, rent for the
  period, the undated security cheque, one row per instalment with the amount
  in figures and words, total, and the owner's acknowledgement). Both on the
  letter paper format and the shared letter style.
- `c2p.property.opportunity`: `lease_start_date`, `landlord_cheque_count`,
  the derived `lease_end_date`, and `_landlord_payment_schedule()`. The start
  and the cheque count are shown on the Building Finalization tab and are
  carried to the draft head lease at conversion, which until now dated it from
  the day of conversion and left the cheque count at its default.
- `LANDLORD_CHEQUE_OPTIONS` in `models/head_lease.py`: one list for the head
  lease and the acquisition, with a test that it matches `CHEQUE_PLAN`.

**Not carried over from the template, on purpose.** The signatory's passport
number (personal data; a line is left for it) and a plot number left in the
template from a previous building.

**Decisions taken that the client should confirm.**
1. The schedule covers the whole term: cheques a year times the contract
   years, in equal amounts, the last taking the rounding. The client's form
   has twelve fixed rows and does not say how a multi-year term is laid out.
2. Cheque numbers, banks and dates print blank, as on the client's form. No
   rule for cheque dates around the rent-free months is written down.
3. "Initial deposit" prints as an empty row; the deal holds no such figure.
4. The agreement's end is the start plus the contract years and the rent-free
   months, the same derivation the conversion already used.

**Verified.** On a local Odoo 20 Community database (not part of the
container): `c2p_property_lease` full suite, 809 tests, 0 failed. Six are new
(`tests/test_head_lease_documents.py`); the letter-format tests now walk seven
reports. Both PDFs rendered from a sample deal and read. The local PDF engine
draws no letterhead; the letterhead on Odoo.sh is `NOT RUN` for these two.
The eleven repository gates pass.

**Reconciliation.** Sample deal: 850,000 a year, 3 years, 4 cheques a year →
12 instalments of 212,500 = 2,550,000; security cheque 5% = 42,500.

**Next action.** Merge on Muhammad Umer's word; then print both from a live
opportunity and check the letterhead.
