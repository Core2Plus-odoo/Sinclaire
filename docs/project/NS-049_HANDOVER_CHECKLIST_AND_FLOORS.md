# NS-049 — Handover says everything that is missing; unit rows repeat over floors

**Task.** Client's written points of 2 January 2027, Business Development 9
(the handover throws errors one after another and is hard to follow) and 3
(generate units from floors and units per floor).

**Repository status.** Branch `ns-049-handover-checklist` off `main`. One
module: `c2p_property_lease` → 20.0.1.75.0.

**Standard first.** Rung 4, on records and a wizard we own.

**Implemented.**
- **Handover.** `_handover_outstanding()` is the one list of what stands
  between a building and Handed Over. Complete Handover now refuses once,
  naming everything missing; it used to stop at the first. The Handover tab
  shows the same list in a "Still to do" box, with what does not hold the
  handover (keys, access cards, open snags) and what the head lease still
  needs before it can be activated. The Documentation tab shows the documents
  still to verify while the building is with Admin.
- **Unit generator.** A row gains Floors. Four flats on three floors from
  floor 1, first number 101, writes 101-104, 201-204, 301-304, each on its
  floor. Repeating needs a numeric floor and a first number.

**Decision taken that the client should confirm.** Each floor above adds 100
to the unit numbers. A building numbered another way is typed floor by floor,
as before.

**Not changed.** No rule was relaxed: the same facts are required, they are
only reported together.

**Verified.** Local Odoo 20 Community database: `c2p_property_lease` full
suite, 834 tests, 0 failed; four new. Repository gates pass. The lint fix for
an unused variable was made after that run; nothing else changed. Not yet run
on Odoo.sh.
