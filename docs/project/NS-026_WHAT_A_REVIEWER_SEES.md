# NS-026. What a reviewer sees first

**Task.** The client's reviewers were given access on 24 December 2026. Four
things on the first screens they would open were wrong in ways no test had
noticed. All four were seen on C2P's walk-through that day and held over; they
are fixed here before the first reviewer signed in.

1. **Icons.** Thirty-six buttons drew a dash where an icon belonged, and the
   twelve card labels of the Command Center drew nothing. Odoo 20 ships no Font
   Awesome, and every one of them still carried an `fa-` name from 19.
2. **The Command Center was titled `c2p.ceo.dashboard,NewId_0x...`** at the top
   left of the page and on the browser tab. Its company box also cut the
   company's name short.
3. **A landlord was called a tenant, or a customer.** Landlord Cheques on a
   head lease opened the tenant register, which heads the party "Tenant". The
   two Landlord Cheques menus opened Odoo's own payment list, which heads it
   "Customer" and shows neither the cheque's state nor the register's buttons.
   The workspace's menu searched with the Collections search, which asks for
   the "Tenant".
4. **The head lease's banner did not name subleasing.** A draft head lease says
   what it still lacks before it can be activated. Subleasing permission was
   not on that list, so a head lease with everything else in place showed no
   banner, read as ready, and was refused by Activate for a reason the screen
   had never given.

**Standard first.** Nothing here is new of ours.

- The icons are Odoo's own set, named as Odoo's own views name them (rung 1).
- The title is Odoo's `display_name`, computed (rung 4).
- The landlord's list is one inherited view of the register's list, on Odoo's
  `account.payment` (rung 4). No model and no field.
- The company box uses Odoo's own multi-company group (rung 1).
- The banner gains one row in a list that already existed.

**Repository status before.** `main` at `b18a805`. `c2p_property_lease`
`20.0.1.51.0`, `c2p_ceo_command_center` `20.0.1.2.9`, `sinclaire_workspace`
`20.0.1.8.2`, all deployed.

**Impact.** `c2p_property_lease` `20.0.1.52.0`, `c2p_ceo_command_center`
`20.0.1.2.10`, `sinclaire_workspace` `20.0.1.8.3`. No model, no stored field, no
change of schema and no change to data. An upgrade reloads views.

One behaviour changes. Activate on a head lease whose agreement does not permit
subleasing is now refused by the list, with the other missing items, where it
used to be refused by the constraint alone. The constraint is unchanged and
still stops the write.

## What was implemented

**Icons.** Every `icon="fa-..."` and every `<i class="fa fa-..."/>` in the three
modules is now a Material Symbol name. Each name was checked against the
ligatures in the icon font Odoo 20 ships, because a name the font does not have
draws its own letters.

| Was | Is | Was | Is |
| --- | --- | --- | --- |
| `fa-check` | `check` | `fa-times` | `close` |
| `fa-inbox` | `inbox` | `fa-ban` | `block` |
| `fa-university` | `account_balance` | `fa-money` | `payments` |
| `fa-file-text-o` | `description` | `fa-handshake-o` | `handshake` |
| `fa-building-o` | `business` | `fa-key` | `key` |
| `fa-flag` | `flag` | `fa-exclamation-triangle` | `warning` |
| `fa-sign-out` | `logout` | `fa-refresh` | `refresh` |
| `fa-undo` | `undo` | `fa-unlock` | `lock_open` |
| `fa-bar-chart` | `bar_chart` | `fa-pie-chart` | `pie_chart` |
| `fa-table` | `table` | `fa-list` | `format_list_bulleted` |
| `fa-line-chart` | `show_chart` | `fa-hourglass-half` | `hourglass_top` |
| `fa-th-large` | `grid_view` | `fa-calendar-o` | `calendar_today` |

`tools/validate_manifests.py` now refuses an `fa-` icon and a Font Awesome
class by name. It does not check that a new name exists: the set is the font's,
and the font is Odoo's.

**The Command Center.** `c2p.ceo.dashboard` computes its `display_name` as
"Command Center". The page is a form on a record that is never saved, and a
model with no name field titles such a record by its technical name and its
temporary id. The company box is shown only to users with more than one
company; the field stays on the page for everyone, because every figure is
computed from it.

Its three cheque figures now open the register's lists. They opened Odoo's
payment list, as the menus did.

**The landlord's cheque list** (`view_landlord_cheque_list`). The register's
list, inherited in primary mode: the party is headed "Landlord", the head lease
is a column, and the columns that describe a tenant's cheque are left out (the
unit and building, who signed it, whether it is a third party's, whose funds it
is, the instalment invoice). The row buttons are the register's own, not a
copy, so `tools/tests/test_pdc_buttons.py` still checks one set. A search of its
own (`view_landlord_cheque_search`) asks for the landlord and the head lease.

Both views carry priority 90 and are bound to their actions by name, so neither
can become the list or the search Odoo picks for a payment opened anywhere
else.

Used by: Landlord Cheques on the head lease, both Landlord Cheques menus, and
the Command Center's landlord figure.

**The cheque status column** was headed "Pdc State" on every cheque list and in
every tracked change, the label Odoo derives from a field with none. The field
is named "Cheque Status". Seen when the landlord's list was first looked at on
the staging build.

**The activation list.** `HEAD_LEASE_REQUIREMENTS` gains "Subleasing permitted
by the landlord agreement". The banner and the button both read that list, so
the banner now names it and the button's refusal lists it with the rest. The
field's help says what to do when the agreement forbids it.

This is the recurring defect of this codebase: a rule that stood in one place
(the constraint) and a list that claimed to be every reason (the banner), with
nothing asserting that they agreed.

## What was left alone

- **Writing `state` on a head lease skips the activation list.** The list is
  read by the button only. Subleasing and overlap are constraints and do stop
  the write; the other nine items do not. It is a control gap, it is not
  something a reviewer sees, and closing it needs a look at what the data
  loader relies on first.
- **A building made from an acquisition** still arrives without an analytic
  account, and its units without a DEWA number. Each is typed before a unit can
  be released.
- **The Command Center's Cheque Register analysis** opens on a pivot of tenant
  and landlord cheques together. Its list is still Odoo's own; either register
  list would mislabel half the rows.
- **The words on the row buttons** (Received, Deposit) are the tenant register's
  and are shown on a landlord's cheque too.

## Verified

In this container, against Odoo 20 **Community** built from source, on a
database upgraded from `c2p_property_lease` `20.0.1.50.0`:

- The four modules' tests, 852 in all, pass on the final commit: none failed,
  none errored, and six were skipped where they need an Enterprise app
  (Subscriptions, deferred expenses). Nine are new, and one existing test
  changed what it expects.
- The eleven new and changed tests were run against the code as it was on
  `main`. Every one that names a defect fails there by assertion: the title
  reads `c2p.ceo.dashboard,NewId_0x...`; the head lease's list heads the party
  "Tenant"; the workspace's menu opens a list that heads it "Customer" and a
  search that asks for the "Tenant"; the cheque figures name no list; the head
  lease without subleasing permission reads as ready. Three tests that describe
  the new views error there, because the views do not exist. The three tests of
  what must still be refused pass on both.
- `tools/validate_manifests.py` reports all forty-eight icons on the views as
  they were, and none now.
- The eleven pre-push gates pass.

**Verified on Enterprise**, 25 December 2026, on the Odoo.sh staging build,
which carries the Approvals app and the bridge module:

- The upgrade to the three new versions loaded without error. Its five
  warnings are all the standing `compute_sudo` notice.
- The Command Center is titled "Command Center" on the page and on the browser
  tab. Its card labels and its four Analyse buttons draw their icons, and the
  company box is not shown to a user with one company. Looked at on screen.
- A tenancy's three stat buttons draw their icons, and none of the seventy-three
  icons on that form carries an old name.
- A draft head lease without subleasing permission lists it in the banner.
- Landlord Cheques from a head lease and from both menus opens the landlord's
  list and search: Landlord, Head Lease, Cheque Status, with Deposit and Cancel
  drawn. Looked at on screen. The Command Center's three cheque figures return
  the register's list and the landlord's list.

**The column name needed an upgrade to appear, and that is hard rule 3 again.**
It was pushed to staging as a second commit under a version staging already
had. The build succeeded and the column still read "Pdc State": Odoo serves a
field's label from `ir.model.fields`, and only a module upgrade writes it
there. Upgrading the module by hand on staging produced the new name.
Production goes from `20.0.1.51.0` to `20.0.1.52.0` in one deploy, so its
upgrade runs.

**NOT RUN on Enterprise:** the Odoo test suite, which CI runs on Community;
and the company box as a user with two companies sees it, since the staging
database has one.

## Reconciliation

No requirement changes status. BR-022 (subleasing permission) and BR-027 (the
activation gate) are the same rules; the screen now gives the reason the rule
refuses for. Baseline counts are unchanged.

## Remaining decisions

None new.

## Next action

Merge on C2P's word. The upgrade reloads views and changes no data.
