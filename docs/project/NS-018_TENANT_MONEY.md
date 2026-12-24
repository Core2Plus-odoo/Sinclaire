# NS-018. The tenant money cycle reaches the accounts

**Task.** The audit of 23 December 2026 found that activating a tenancy billed
nothing, that no cheque status ever reached the ledger, and that move-out dues
missed unpaid invoices. This closes those three, records deposits, and corrects
the dashboard's cheque figures.

**What was built**

- *Invoices.* Moving a tenancy into Active raises one draft invoice per agreed
  instalment. The rule is on the transition and not the button. Rent collected
  for a landlord is never invoiced as this company's. A tenancy that ends early
  has its later drafts cancelled. *Create Invoices* does the same for a tenancy
  already running.
- *Cheques.* Deposit posts the receipt and settles the instalment. Only a bank
  statement match clears it. A return reverses it. A replacement settles what
  the first cheque missed.
- *Deposits.* A draft invoice to a liability account finance chooses, without
  VAT. The settlement uses the deposit received, not the one agreed, and
  approving it drafts the credit note that releases it. A renewal carries the
  deposit forward.
- *Dues.* Read from the tenant's open receivable.
- *Dashboard.* Tenants' cheques only, and deposits are not rent.

**Also corrected**

- A 3-cheque tenancy could be refused activation for a rounding difference of
  0.01. The last instalment now takes the rounding.
- A cheque postponed under BR-187 would have had its instalment billed again.
- The cheque wizard named the wrong payee where a head lease has rent collected
  in the landlord's name.

**Not included.** Landlord rent and the cheques this company issues; the bank
charge on a returned cheque; invoices for penalties and maintenance charges,
which wait for their VAT treatment; correcting cheques already marked Cleared
without an entry.

**Known limits.**

- A cheque matched to the statement and then returned by the bank days later
  cannot be bounced: status_matrix §3 makes Cleared final. Finance unmatches
  and reverses it by hand.
- A deposit is dated the day it is recorded. One banked yesterday and recorded
  today is dated today.
- The agreed schedule is an annual one. A tenancy of any other length is billed
  for the instalments that start inside it, with a note asking finance to check
  them against the contract.

**To set before the first invoice is posted.** The income account of the
Security Deposit product, which must be a liability account (until
`20.0.1.47.0` this was a setting of this module; NS-020 moved it to the
product, where Odoo keeps the account of everything else it invoices), and
Odoo's own Deferred Revenue account: where the Accounting app is installed it
refuses to post an invoice carrying a period until that account is chosen. The
VAT on the two rent products must be confirmed as well (see
`data/product_data.xml`).

**Verified.** In this container against Odoo 20 Community: the four addons
install, and their test suites pass. One residential and one commercial tenancy
were also run start to refund on the UAE chart (`l10n_ae`), with the trial
balance checked. **NOT RUN:** anything on Enterprise. The income release over
the period and the three Subscriptions tests need the Accounting and
Subscriptions apps, which cannot be installed here.

**Remaining decisions.** OD-32, OD-33, OD-34.

**Next action.** One run on an Enterprise build before this reaches production;
then the two accounts above; then OD-32 to OD-34 from Sinclair's finance team.
