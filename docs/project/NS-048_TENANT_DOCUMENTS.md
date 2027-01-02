# NS-048 — Tenant-side documents print from the tenancy

**Task.** Client's written points of 2 January 2027, Leasing 5, 9 and 11: the
tenancy contract and building addendums, the move-in documents and the
move-out request are to be produced in Odoo from the shared templates.

**Repository status.** Branch `ns-048-tenant-documents`, stacked on NS-047
(PR #95). One module: `c2p_property_lease` → 20.0.1.74.0.

**Standard first.** Rung 4: QWeb reports on records we own. The addendum
wording is data on the building, not a template per building.

**Implemented (`report/tenant_documents.xml`).**
- **Tenancy Contract Particulars** (tenancy): every field the official
  tenancy contract asks for, in its order.
- **Addendum to Tenancy Contract** (tenancy): the building's own wording,
  residential or commercial by the unit's type, with a shop falling back to
  the residential wording. Two rich-text fields on the building, on a new
  Tenancy Addendum tab.
- **Move-In Permit** and **Acknowledgement Receipt (Keys)** (tenancy).
- **Official Request for Move Out** (move-out record).

**Deliberately not built.** A reproduction of the tenancy contract form. The
client's blank is the Dubai Land Department's own form, with its marks; the
registered contract is issued on that form. The particulars sheet carries the
data for it.

**Not built, waiting on the client.** Move-Out Permit and Renewal Notice: no
template for either was in the six emails of 2 January.

**After merge, on live.** Enter the twelve addendum texts the client sent
(nine buildings; three have a commercial version) on their buildings.

**Verified.** Local Odoo 20 Community database: `c2p_property_lease` full
suite, 830 tests, 0 failed; six new in `tests/test_tenant_documents.py`; the
letter-format tests now walk thirteen reports. Repository gates pass. Not yet
run on Odoo.sh.
