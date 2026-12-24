# NS-020. Landlord rent and the deposit move onto standard Odoo

**Task.** C2P's direction of 24 December 2026: standard Odoo first, and
everything already built is to be revisited against that. This is the first
package of the review, the accounting one. Two pieces merged in NS-018 and
NS-019 were this module doing what Odoo already does: the monthly charge of
landlord rent, and a setting for the account a security deposit is posted to.

**Repository status before.** `main` at `85b066f`, `c2p_property_lease`
`20.0.1.46.0`, deployed. On the production database no landlord bill had been
raised and no rent entry made (read on 24 December), so nothing posted has to
be converted.

**Impact.** `c2p_property_lease` only, `20.0.1.47.0`. Four settings, one field
and one constraint on journal entries, three fields and two buttons on the head
lease are removed; one product is added. Models, views, data and the migration
script together are 117 lines shorter. A database that had chosen a deposit
account keeps it.

**Which rung.** The ladder in `CLAUDE.md`, per piece:

| Piece | Before | Now | Rung |
| --- | --- | --- | --- |
| Landlord rent as a cost, month by month | our own entries, a constraint, a rebuild on every change | two dates on the bill line; Odoo's deferred expenses | 1, with the dates filled in by code |
| Where that cost is posted | a setting of this module | the product's expense account | 1 |
| Where rent paid ahead sits | a setting of this module | Odoo's deferred expense account | 1 |
| Rent paid ahead, rent charged to date | two computed figures on the head lease | Odoo's Deferred Expense report | 1 |
| Where a deposit is posted | a setting of this module | the product's income account | 1 |
| The bills themselves, one per cheque date | code on a vendor bill | unchanged | 4 |
| A cheque reaching the ledger | code on a payment | unchanged | 4 |

**What changed**

- *The cost.* The monthly rent entries are withdrawn, with the constraint that
  kept them to one a period, the Update Rent Entries button, the Rent Entries
  list and the two balances. A landlord bill line now carries the Head Lease
  Rent product, the building's analytic account and, where the Accounting app
  is installed, the lease's first and last day on Odoo's own
  `deferred_start_date` and `deferred_end_date`. Spreading the bill, posting
  each month, taking it back when a bill is reset and reporting what is still
  deferred are Odoo's.
- *Rent Charged From* stays, as the first day of that period (OD-36). A bill
  not yet posted follows a change to it or to the lease's dates. A posted bill
  is not touched: it is named in a note on the head lease, for finance to reset
  and post again.
- *Termination.* There are no entries of ours to stop. Finance is told how many
  bills are left standing, and settles them with the landlord.
- *The deposit.* A Security Deposit product. Its income account, per company,
  is where a deposit is posted, and a deposit is invoiced only when that
  account is a liability: the product form will take any account, and BRD §6.1
  will not. A deposit is released from the account or accounts it sits in, read
  from the ledger, which is not necessarily where the product points on the day
  it is given back.
- *One reading of the deposit.* The figure on the tenancy and the credit note
  that releases it are drawn from the same lines. They were two separate
  filters.

**Deliberately not moved to set-up: VAT.** The system still puts no VAT on a
landlord bill (OD-37) or on a deposit. Reading the tax from the product was
tried on this branch and taken out again. In Odoo 20 a bill line takes the
product's taxes, or failing those the account's default ones
(`account.move.line._get_computed_taxes`), and Odoo gives a product the
company's default tax when it creates it, and every other company's as well
(`product.template.create`). So the product carries a tax nobody chose, and on
the test database every landlord bill came out with 15% on it. Once OD-37 is
answered the answer belongs in standard set-up, on a product for each treatment
or on the landlord's fiscal position.

**To set, before the first landlord bill is posted.** All standard screens.

- Head Lease Rent product: its expense account. Unset, the bill line takes the
  product category's, as any purchase does.
- Accounting, Settings, Deferred expenses: the account rent paid ahead sits in,
  the journal, *Based on* (days, to match the client's workbook), and whether
  the entries are made when a bill is posted or by finance at each close.
- Security Deposit product: its income account, a liability. The upgrade copies
  it from the old setting where one was chosen, and logs it.

**Known limits.**

- Without the Accounting app a landlord bill is an ordinary bill, and its whole
  amount is a cost on its own date. That app is Enterprise, so it stays a soft
  dependency (hard rule 2) and the three tests of the period skip without it.
- *Based on* is one setting for every deferred expense of the company.
- A bill is spread only once it is posted. Each bill carries the whole term, so
  one posted in the tenth month owes nine months of cost on that day. Odoo puts
  each of those months' share in its own month where that month is still open,
  and on the day of posting where it is locked (seen on Enterprise, below). So
  the months come out right the first time only if finance posts every bill of
  a head lease when it starts. Each keeps its own date and due date, and Odoo
  posts a bill dated ahead.
- Odoo puts the building on both lines of every entry it makes, the prepaid one
  as well as the cost. The total of a building's analytic account therefore
  shows the whole bill at once. A profit figure by building has to be read from
  the cost and income accounts, not from the analytic total. Nothing here reads
  the analytic total today; the reports still to be built must not.
- A head lease that ends early goes on being spread until finance credits or
  resets its bills.
- Unchanged from NS-019: the cheque wizard proposes one year of equal cheques;
  a bill that no longer agrees with its cheques is reported and not corrected;
  a landlord cheque is posted when somebody marks it presented.

**Verified.** In this container against Odoo 20 Community:

- The four addons install and upgrade, and their suites pass: 796 tests, 0
  failed, 6 skipped (three need Subscriptions, three need the Accounting app).
- The three that need the Accounting app were also run against a stand-in
  module declaring Odoo's two date fields and nothing else. That exercises this
  module's side — the dates are filled in, a draft follows a change, a posted
  bill is left and named — and none of Odoo's.
- Every control added or kept here was removed in turn, and the test written
  for it failed: sixteen cases, among them no VAT on a bill whose product and
  account both carry the default tax, no VAT on a deposit whose product does,
  an income account refused for a deposit, and a release split across two
  accounts.
- A copy of a `20.0.1.46.0` database with the deposit setting filled was
  upgraded: the account arrived on the product for that company, the four
  setting columns were dropped, and the log names the company, the account and
  how to undo it.
- One head lease and one tenancy were run on the UAE chart (`l10n_ae`): four
  draft bills with no tax, on the product's cost account and the building;
  cheque presented, cleared, returned and made good; the period moved; a
  deposit invoiced, paid and released; trial balance nil. The changed screens
  opened without a page error.
- The repository gates and `tools/tests` pass.

**Verified on Enterprise**, 24 December 2026: the Odoo.sh staging build,
rebuilt as a fresh copy of production on this branch's commit, worked by hand
through the same actions a user has. Set there for the run and nowhere else: a
cost account on the Head Lease Rent product, a prepaid account as Odoo's
deferred expense account, *Based on* days, and the Batch Payment app.

- *The upgrade.* `20.0.1.46.0` to `20.0.1.47.0` over production's data: 152
  modules loaded, no error. Four warnings, all the `compute_sudo` message on
  the acquisition costing fields that every build has carried since before this
  work. The log shows the deposit account carried onto the product.
- *Bills.* Activating a head lease with four cheques raised four draft bills:
  the product, its cost account, the building, no tax, and the lease's first
  and last day on Odoo's two fields.
- *Odoo's spread.* Posting one bill of 300,000 made Odoo create thirteen
  entries of its own: the whole bill moved to prepaid, then twelve monthly
  charges by days (25,479.45 for a 31-day month, 23,013.70 for February), the
  last taking the rounding, 300,000.00 in all. The months already past were
  posted in their own months; the rest wait as drafts that post on their date.
  None carries this module's stamp.
- *A bill posted late into a locked month.* With a lock date set after two of
  the months, their shares were posted on the day of posting and the locked
  months were not touched. The lock date was removed afterwards.
- *A bill dated ahead.* A bill dated the following month posted, and the
  months before its date were charged in those months against prepaid, which
  is the accrued balance BR-028 expects.
- *Taking a bill back.* Reset to Draft removed all thirteen of its entries. A
  credit note made with Odoo's own wizard carried the head lease and the same
  period, and Odoo spread it as the mirror of the bill.
- *Rent Charged From.* The draft bill followed the new date; the posted ones
  kept theirs and were named in the note on the head lease.
- *A landlord cheque.* Presented, it posted the payment and the bill showed In
  Payment. Clearing it by hand was refused. Matched to a statement line in
  Odoo's Bank Matching screen, it cleared by itself and the bill showed Paid.
- *A deposit.* Create Invoices drafted it on the Security Deposit product to
  the carried liability account with no tax. Paid and matched to the bank, the
  tenancy showed it held. Terminating the tenancy drafted the credit note out
  of the same account, and posting it left nothing held.
- *Batch Payment.* Two deposited tenant cheques were put in one batch and one
  statement line was matched to the batch in Bank Matching. Both cheques
  cleared by themselves. No code was needed.
- *Reports.* Odoo's Deferred Expense report showed the rent account with what
  was charged before the period, in it, and still to come. Every posted line in
  the database summed to nil.
- *Ending early.* Terminating the head lease touched no bill and left the note
  counting them.

**NOT RUN.**

- The three automated tests that need the Accounting app have not run on
  Enterprise: there is no test run on the staging build. What they assert was
  done by hand, above.
- Odoo's scheduled posting of the entries dated ahead. Scheduled actions are
  switched off on a staging build.
- Odoo's other way of making these entries, by finance at each close and
  grouped. Only the default, on posting, was run.
- An outgoing batch of landlord cheques.

**Seen on the way, not part of this change.** In Odoo 20 an ordinary payment
registered on a journal whose payment method has no outstanding account makes
no entry of its own: the invoice shows In Payment and stays open until the bank
line is matched. So a deposit paid by transfer counts as held on its tenancy
only once the bank confirms it. A cheque from the register is not affected,
because the register posts it. This is how NS-018 has behaved on Enterprise
since it was deployed.

**Remaining decisions.** OD-35, OD-36, OD-37, each reworded for this change.
OD-35 is now a question of when finance posts, not of code.

**Next action.** C2P's decision on the merge. Then, on production and on
standard screens: the cost account on the Head Lease Rent product, Odoo's
deferred expense account and basis, and the Batch Payment app if it is wanted.
