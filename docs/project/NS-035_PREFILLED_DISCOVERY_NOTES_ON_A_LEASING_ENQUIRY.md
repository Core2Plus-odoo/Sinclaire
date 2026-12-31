# NS-035 — a leasing enquiry opens with the discovery and verification questions

**Task.** The Notes tab on a leasing enquiry opened blank, so what the first
call should ask — budget, priorities, move-in date — and the documents a tenant
is verified against — EID, visa, passport, bank statement — were left to memory
and varied by agent. The owner asked to pre-fill them.

**Repository status.** Branch off `main` at `c2p_property_lease` 20.0.1.61.0.
Layer 2.

**Standard-first rung.** Rung 4 — a `default_get` on the existing `crm.lead`.
These are notes (free text), so a field per question would be a schema for
something that changes with how the team works; the prompts live in the Notes
the agent already uses.

**Implemented.**

- `unit_enquiry.py`: `LEASING_DISCOVERY_NOTES` — the first-call questions
  (budget, priorities, expected move-in, unit type and size, preferred
  building/area/floor, lease term and cheques, furnished or not, occupants, how
  they heard) and a verification list (Emirates ID, visa, passport, bank
  statement). `default_get` puts it in `description` for a new enquiry, only when
  the field is otherwise blank — it never writes over a note an import or a merge
  carried in.
- `__manifest__.py`: 20.0.1.61.0 → 20.0.1.62.0.

**Verified.** Local Odoo 20 Community from source.

- `test_lead_to_tenancy.py`: a new enquiry opens with Budget, Expected move-in
  date, Emirates ID and Bank statement in its Notes; a lead created with its own
  description keeps it and is not pre-filled.
- Full `c2p_property_lease` suite on an upgraded 20.0.1.53.0 baseline:
  **0 failed, 0 error(s) of 786 tests** — the default touches every lead's Notes
  and no existing test assumed a blank one.
- The eleven gates pass.
- Enterprise staging: `Dec23` — the Notes on screen need a signed-in session to
  look at, so that is NOT RUN.

**Reconciliation.** No figure changed. Only a new lead's blank Notes are filled.

**Remaining decisions.** The prefill fills every new lead's blank Notes (Sinclair
uses the CRM only for leasing). If a non-leasing pipeline is added later, gate it
to the leasing sales team. The question set is the starting one and is edited in
code; a team that wants to tune it often would be a reason to move it to a
setting.

**Next action.** Push, PR, stage on `Dec23`, present the merge card.
