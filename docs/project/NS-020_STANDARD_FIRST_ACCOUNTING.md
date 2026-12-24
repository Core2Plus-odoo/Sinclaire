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
  one posted in the tenth month owes nine months of cost on that day. What Odoo
  does with those months is Odoo's, and is recorded under *Verified* below.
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

**NOT RUN.** Anything on Enterprise. In particular Odoo's own spreading of a
landlord bill has not been seen with this code: not the entries it makes, not
the building on them, not a bill posted late, not a credit note.

**Remaining decisions.** OD-35, OD-36, OD-37, each reworded for this change.
OD-35 is now a question of when finance posts, not of code.

**Next action.** One run on the Enterprise staging build, with Odoo's deferred
expense settings filled in provisionally, before this reaches production.
