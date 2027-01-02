# NS-046 — Tenant Quotation form and the charges on an enquiry

**Task.** Client's written points of 2 January 2027, Leasing 1, 3, 4 and 13:
building and expected move-in date on the enquiry; commission, VAT on
commission, VAT on commercial rent; an advance payment section; an admin fee;
editable deposit and commission; the quotation in the client's own form.

**Repository status.** Branch `ns-046-tenant-quotation-form`, stacked on
NS-045 (PR #93). One module: `c2p_property_lease` → 20.0.1.72.0.

**Standard first.** Rung 4, fields on `crm.lead`. The VAT rate is not typed:
rent reads the tax on the commercial rent product and commission reads the
company's default sales tax, through `account.tax.compute_all`.

**Implemented.**
- `crm.lead`: Building (from the unit), Expected Move-in Date, Commission %
  and amount, VAT on commission, VAT on annual rent (commercial only), Ejari
  fee (default 250), Admin fee, Advance received (amount, date, reference),
  Due With The First Payment, Balance After Advance. Deposit and commission
  can be typed over; a change of rent or percentage recomputes them.
- `report_tenant_quotation_form`: the client's form, with a Print Quotation
  button. The Tenancy Offer letter is unchanged.
- Company setting "Commission Payable To", for the commission cheque's payee.
- Create Tenancy now starts from the quote: offered rent, plan, deposit,
  commission and the move-in date. Before, it took the unit's market rent.

**Decisions taken that the client should confirm.**
1. One Offer tab, not separate Residential and Commercial tabs: the only
   difference in the client's table is VAT on rent, which shows for a shop or
   office only.
2. VAT on commercial rent is charged with each rent cheque, not all up front.
3. Later cheque dates are the move-in date plus even intervals.
4. The admin fee has no default; it is typed.

**Not in this task.** Quotation approval by a named approver per building
(waiting on the client's building list), and the gate that holds a quotation
until the tenant's documents are verified.

**Verified.** Local Odoo 20 Community database: `c2p_property_lease` full
suite, 815 tests, 0 failed; six new in `tests/test_tenant_quotation.py`.
Repository gates pass. Not yet run on Odoo.sh.

**Reconciliation.** Flat at 90,000 in 4 cheques, admin fee 500, tax 5%:
22,500 + 4,500 deposit + 4,500 commission + 225 VAT + 250 Ejari + 500 =
32,475. Shop, no admin fee: 22,500 + 1,125 + 4,500 + 4,500 + 225 + 250 = 33,100.
