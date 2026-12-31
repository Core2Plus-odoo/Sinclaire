# NS-042 — A proper letter margin for the letter documents

**Task.** The letter-style documents (tenancy offer, owner LOI and the two NOCs,
management contract) printed with the invoice-tight side margins of the company
default, so the content hugged the page edge. Give them a proper, even letter
margin.

**Repository status.** Branch `ns-042-letter-paper-format` off `main`
(20.0.1.68.0, with NS-041). One module: `c2p_property_lease` → 20.0.1.69.0.

**Standard-first.** Rung 1 — a standard `report.paperformat` record and the
standard `paperformat_id` on each report action. No code, no override of the
`web.external_layout`; only the page margins change.

**Implemented.**
- `report/paperformat.xml`: `paperformat_property_letter` — A4 portrait, side
  margins 25 mm (even, formal letter width), top 40 mm / header spacing 35 mm (the euro
  A4 values the external layout is built for, so the body clears the letterhead),
  bottom 20 mm to clear the footer.
- `paperformat_id` set on the five letter reports: the tenancy offer, the three
  owner documents (LOI, Ejari NOC, Signage NOC) and the management contract. The
  owner statement and the internal costing keep the company default (they are
  statements, not letters).
- `report/paperformat.xml` registered in `__manifest__` before the report files
  that reference it; version → 20.0.1.69.0.

**Verified.** Odoo 20 Community, local build against template `v1`: full
`c2p_property_lease` suite **802 passed, 0 failed** (one new test walks all five
report actions and asserts each carries the letter paper format — so a letter
report added without it, or the format edited away from one, fails). Rendered the
tenancy offer and read it back: the content is now inset evenly from both edges.
Enterprise 20 / Odoo.sh: **NOT RUN**. The letterhead header renders server-side
on Odoo.sh (local wkhtmltopdf is unpatched); the side margins apply in both.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
