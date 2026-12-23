# NS-011 - Unit list from counts; costing workbook download and upload

**Date:** 23 December 2026 - **Module:** `c2p_property_lease` 20.0.1.38.0 - **Layer:** 2

## Task

Two requests from the owner while entering the first building on production
(stated counts: 80 apartments, 12 shops):

1. "Can we make it self-populated when they add the number of flats, how many
   studio, 1 BHK" - the unit list wanted ninety-two rows typed one at a time.
2. "Make a template for costing that can be uploaded."

And one defect met on the same screen: the building name, the only field a new
record cannot be saved without, had no label, and "Missing required fields"
did not say which.

## Implemented

- **Fill Unit List From Counts** (Building Details & Inventory): one row per
  unit type; how many, the area of one, floor, kitchen, bathrooms, balconies,
  and optionally a prefix and first number. Numbering carries on from the
  units already listed (001, 002 ... and S01 ... for shops and offices) unless
  a line says otherwise. The rows are written through the list, so the list's
  own rules apply and are not repeated: one row per unit number, closed once
  the units exist.
- **Costing Workbook (Excel)** (Building Calculation): downloads a workbook of
  three sheets - Terms, Expenses, Units - holding what the record has now, and
  uploads it back. The headings, the cost lines and the unit types are read
  from the models, so the file and its reader cannot disagree about a column.
  An upload is all or nothing: every problem is listed with its sheet and row,
  and nothing is written unless there are none. Units are matched by number -
  updated or added, never removed. Only what differs is written, as the person
  uploading: it is refused after costing, as the screen is, and it cannot
  enter a figure that person could not type.
- The client's words for unit types are understood: "1 BHK", "2bhk", "Studio".
- **Building Name** label on the form.
- `COSTING_OPEN_STATES`: the steps in which the costing can be changed.
- `CLAUDE.md`: a binary field holds a `BinaryValue` on Odoo 20.

No migration script: two transient models and no new stored column.

## Verified

- Local Odoo 20.0 Community: full suite of three addons, 682 tests, 0 failed; 21 new.
- In a browser on the local copy: both screens opened, 92 rows generated from
  four numbers, the workbook downloaded as a valid .xlsx.
- **NOT RUN:** Odoo Enterprise / Odoo.sh until built there.

## Found on the way

- Business Development cannot create or change cost lines; Finance can. The
  upload respects that. Whether the landlord's asking rent should be enterable
  by Business Development at the lead stage is still the owner's to say.

## Next action

Wave 2 of the move from the trial: Commercial Offer with revisions, agreed
payment schedule, handover report, printed.

## Addendum, same day - the wizard holds to the stated counts

**Reported from production.** The first run of the wizard put twelve against
every type on a building stated as 80 apartments and 12 shops. The list then
read 48 apartments and 24 shops (offices count with shops), and the owner
asked how "listed" could differ from "stated".

**Implemented.**

- The wizard refuses a run that would take the list past either stated count,
  and names both pairs of numbers. A list shorter than the stated counts is
  still allowed: it is built floor by floor. The reconciliation before Finance
  (BR-016) is unchanged and remains the control; this is the same rule met
  earlier.
- "Still To List" for apartments and for shops and offices, live as the
  numbers are typed.
- The shops still to list arrive filled in. The apartments do not: the stated
  count does not say how they split by type.
- "Start The List Again" removes the rows already listed and writes the list
  afresh, in the same write, so a refusal leaves the old rows in place.
- On the form the four counts read Apartments Stated / Listed and
  Shops & Offices Stated / Listed, and a listed count that differs is red.

**Verified.** Local Odoo 20.0 Community: 16 tests in `TestUnitListFromCounts`
(5 new), 563 in the module, 0 failed. Four of the new tests fail with the
refusal switched off. The wizard was opened and run in a browser. Enterprise:
NOT RUN.
