# NS-047 — Controls and fields from the client's points of 2 January 2027

**Task.** Six of the client's written points that need a rule or a field, not
a document: Leasing 6, 8 and 12; Business Development 1, 2 and 8.

**Repository status.** Branch `ns-047-controls-and-fields`, stacked on NS-046
(PR #94). `c2p_property_lease` → 20.0.1.73.0; `sinclaire_workspace` →
20.0.1.8.5.

**Standard first.** Rung 2 for the to-do (an Odoo activity of a type of our
own); rung 4 for the constraint and the fields, on records we own.

**Implemented.**
- **Leasing 6.** A tenancy may not end after the building's Management
  Contract End. A constraint on the tenancy, so it holds on every path;
  buildings with no end date are not checked, finished tenancies are left.
- **Leasing 8.** Company setting "Utilities Officer". Entering the Ejari
  number leaves that person a "DEWA and Zeenar Registration" to-do; handing
  over the keys closes it. The keys were already held until the DEWA and
  Zeenar confirmation is verified.
- **Leasing 12.** `RENEWAL_ALERT_DAYS` is now (100, 90, 60, 30). The workspace
  renewal pipeline and the tenant dossier follow the outermost band; the view
  held a typed 90, which the existing drift tests caught.
- **Business Development 1.** Parking Spaces (a count) beside Parking.
- **Business Development 2.** Area can be typed in square metres on the unit
  list; square feet stays the stored figure.
- **Business Development 8.** View (front, side, back facing) on the unit list
  and the unit, carried at conversion.

**Decisions taken that the client should confirm.**
1. The 100-day reminder is added in front of 90/60/30, which the BRD
   specifies; none was removed.
2. Leasing 6 reads the building's Management Contract End for every building
   that has one, head-lease buildings included.

**Verified.** Local Odoo 20 Community database: `c2p_property_lease`,
`c2p_ceo_command_center` and `sinclaire_workspace` suites, 960 tests, 0
failed; nine new in `tests/test_client_points_controls.py`. Repository gates
pass. Not yet run on Odoo.sh.

**After merge, on live.** Set the Utilities Officer in Settings.
