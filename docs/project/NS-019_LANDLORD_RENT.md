# NS-019. Landlord rent reaches the accounts

> **Withdrawn in part on 24 December 2026 (NS-020, `20.0.1.47.0`).** The bills,
> the cheques and the loaded head leases below stand. *The cost, by day* and
> *Amendments* do not: the monthly entries were this module doing what Odoo's
> deferred expenses already do, and they were removed with their three settings
> and the two balances on the head lease. Each bill line now carries the lease
> period and Odoo spreads it. `NS-020_STANDARD_FIRST_ACCOUNTING.md` has what
> replaced them, and what the client must set. The rest of this file is left as
> written, as the record of what was merged at `20.0.1.46.0`.

**Task.** A head lease could be activated, its cheques presented and cleared,
and the year closed, with no entry in the landlord's account and no rent in the
building's costs. This is the landlord's side of NS-018.

**What was built**

- *Bills.* Moving a head lease into Active raises one draft bill for each
  cheque date, for finance to post. The schedule is read from the cheques as
  issued and not worked out from the annual amount, because the real ones are
  not regular: a rent-free period is a longer gap between two cheques, a later
  year carries an uplift, and an instalment can be two cheques. *Create
  Landlord Bills* does the same for cheques issued later. No VAT is guessed
  (OD-37).
- *The cost, by day (BR-028).* A bill sits in a paid-ahead account. The rent
  is charged to the building in monthly entries at the money still to charge
  divided by the days still to run. Odoo posts each on its own date. Nothing
  is built until finance has posted something for the head lease.
- *Amendments.* A credit note, a cancelled bill, a new end date or a new start
  date for the charge rebuilds the entries not yet posted. A posted period is
  never changed.
- *Cheques.* Presenting a landlord cheque posts the payment and settles its
  bill. Only a bank statement match clears it. A return reverses it and the
  landlord is unpaid again; the cheque that makes it good pays the same bill.
  A cheque that matches no bill pays the oldest one unpaid.
- *Loaded head leases.* One created already active is not billed. A cheque
  presented before this system kept the accounts is not billed again; what was
  paid ahead at that point is posted as an opening balance stamped with the
  head lease, and is spread like any other.

**To set before the first landlord bill.** Three choices under Settings,
Property Acquisition, Landlord rent: the paid-ahead account, the rent cost
account and the journal. Without the first no bill is raised; without all three
no rent is charged.

**Not included.** The 5% undated security cheque, which is not a payment and
makes no entry; owner-managed buildings and owner statements; IFRS 16, which
BR-139 keeps in its own journal over these postings; the landlord's side of the
dashboard and the cash forecast.

**Known limits.**

- The cheque wizard proposes one year of equal cheques. A longer or irregular
  schedule is typed into it line by line.
- A bill that no longer agrees with its cheques is reported on the head lease
  and not corrected.
- Terminating a head lease stops the entries still to come and leaves the bills
  and any balance paid ahead for finance to settle.
- An entry dated before the day it is built is left as a draft for finance.
- A landlord cheque is posted when somebody marks it presented. Nothing marks
  it on its due date, so a statement line that arrives first finds no payment
  to match.

**Verified.** In this container against Odoo 20 Community: the four addons
install and their test suites pass, and one head lease was run on the UAE chart
(`l10n_ae`) through bills, the daily spread, a cheque presented, cleared,
returned and made good, with the trial balance checked. Each new control was
seen to fail before its fix. **NOT RUN:** anything on Enterprise.

**Remaining decisions.** OD-35, OD-36, OD-37. OD-18, OD-19 and OD-28 are
unchanged and still bear on this.

**Next action.** The three accounts, then one run on the Enterprise build.
