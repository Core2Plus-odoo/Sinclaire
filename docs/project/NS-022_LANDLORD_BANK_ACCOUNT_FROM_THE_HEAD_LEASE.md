# NS-022. A landlord's bank account could not be created from the head lease

**Task.** Found by C2P on the production database, 24 December 2026. On a
draft head lease the banner asked for the landlord's bank account (BR-027);
choosing *Create* in that field and saving failed with "Missing required field
'Partner' (partner_id) for model 'Bank Account'". There is no Partner box on
the window to fill.

**Cause.** In Odoo 20 the bank account form shows the holder only in developer
mode and otherwise takes it from `default_partner_id` in the context. The
field on the head lease limited the *choice* to the landlord's accounts and
passed nothing for a *new* one. The form was correct on Odoo 19, where the
holder was an ordinary visible field, and nothing in the 19 to 20 port opens
that window.

**Repository status before.** `main` at `b80a0fc`, `c2p_property_lease`
`20.0.1.48.0`, deployed.

**Impact.** One attribute on one field in `views/head_lease_views.xml`;
`20.0.1.49.0`. No model change.

**Which rung.** 4, unchanged: a standard record (the bank account) chosen from
our form. The fix is the standard way to pre-fill it.

**Looked for elsewhere.** The only other field that points at a bank account
is *Deposited Into* on the cheque register, which is shown in a list that is
not editable, so no account is created from it.

**Verified.** In this container against Odoo 20 Community: a test reads the
form the user is served, takes the context off the field, and creates an
account with it and an account number only; the account belongs to the
landlord. With the attribute removed the test fails. The head lease tests pass
on a database upgraded from `20.0.1.48.0`.

**NOT RUN.** The window itself was not opened and saved in a browser, here or
on the staging build: that is the one step the person who found it will repeat
on production.

**Until it is deployed.** The account can be added on the landlord's contact,
Accounting tab, and then chosen on the head lease.

**Remaining decisions.** None.

**Next action.** C2P's decision on the merge.
