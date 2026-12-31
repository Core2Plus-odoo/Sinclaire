# NS-032 — only lettable units on the enquiry, and an availability board that reads at a glance

**Task.** On the leasing enquiry (standard `crm.lead`, extended here), the Unit
picker offered every unit, let ones included. The owner asked to (a) show only
available units when picking a unit for an enquiry, and (b) see units by
building with their status — available / occupied — in a visually clear way.

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.58.0.
Layer 2 (`c2p_property_lease`) — the enquiry extension, the unit model and the
unit views all live here. No workspace (layer 3) change. The units kanban
grouped by building already existed; this enhances it rather than adding one.

**Standard-first rung.** Rung 4 — a derived field and view attributes on
existing records (`crm.lead`, `c2p.unit`). No new model, no automation, no OWL
component (the Tenant 360 OWL lesson: a bespoke stacking-plan grid was
considered and set aside for the standard kanban).

**Implemented.**

- `unit.py`: `is_lettable` — a stored computed boolean, `state in EMPTY_STATES`,
  the set unit.py's own comment calls the one every screen must agree on. One
  source for "can this unit be let", so the enquiry domain and any availability
  filter cannot drift from a second hand-typed state list (the recurring defect
  here).
- `crm_lead_views.xml`: the enquiry's `c2p_unit_id` field now carries
  `domain="[('is_lettable', '=', True)]"` — the picker lists only units not
  currently let.
- `unit_views.xml`: the existing building-grouped kanban now colours **every**
  state by availability for a leasing reader — green = lettable and showable
  now (available / under marketing / viewing hold / vacant), amber = spoken for
  or coming free (reserved / notice), grey = let (contracted / occupied), red =
  out of service (blocked) — and each card shows area and annual rent. The
  colour map is cosmetic (no figure reads it), so a per-state map in the view is
  fine; `is_lettable` carries the one a calculation depends on.
- `__manifest__.py`: 20.0.1.58.0 → 20.0.1.59.0.
- `docs/data_dictionary.md`: regenerated for `is_lettable`.

**Verified.** Local Odoo 20 Community from source (not in the container).

- `test_unit_lettable.py` (2 tests): walks all ten `UNIT_STATES` via `new()` —
  so the unit write guard does not block checking a pure derivation — and
  asserts `is_lettable` equals membership in `EMPTY_STATES`; and that the
  lettable and earning groups do not overlap. Mutation — `is_lettable` given the
  narrower `(available, under_marketing, viewing_hold)` list — failed the walk
  on `reserved`, as intended.
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline:
  **0 failed, 0 error(s) of 779 tests.** The module upgraded clean, so both the
  kanban and the enquiry domain loaded (a bad arch fails the upgrade).
- The eleven pre-push gates pass.
- Enterprise staging: to be looked at on `Dec23` — a signed-in session is needed
  to see the board and the filtered picker, so that read is NOT RUN until then.

**Reconciliation.** No figure changed. The kanban's old colour map (occupied =
green) is replaced by availability semantics (available = green) because the
board's purpose is leasing availability, not landlord earning — a deliberate
change of meaning on one view, flagged here.

**Remaining decisions.** The enquiry picker uses `is_lettable` (EMPTY_STATES =
not currently let). Whether to also allow an enquiry on a unit under notice (a
waitlist) is an owner call; widening the domain to include `notice` is a
one-line change if wanted. A "Find a unit" button that opens the board and sets
the unit on click needs a small action/wizard and is left as a possible
follow-up — the domained picker plus the browsable board already cover the ask.

**Next action.** Push, open the PR, stage on `Dec23`, then present the merge
card. Nothing reaches `main` without the owner's word.
