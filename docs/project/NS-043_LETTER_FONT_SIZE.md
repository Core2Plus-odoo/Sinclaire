# NS-043 — A readable font size for the letter documents

**Task.** The letter documents printed at the ~9 pt report default, which reads
small for a formal letter. Raise them to a readable body size.

**Repository status.** Branch `ns-043-letter-font-size` off `main`
(20.0.1.69.0, with NS-042). One module: `c2p_property_lease` → 20.0.1.70.0.

**Standard-first.** Rung 4 — a scoped `<style>` in a shared QWeb template,
t-called by each letter report. No change to `web.external_layout`, no new model,
no override of the company font family (Lato, from the Document Layout) or the
layout colours. Only the size changes.

**Implemented.**
- `report/letter_style.xml`: `report_letter_style` — a `<style>` scoped to the
  `.o_report_letter` wrapper so it touches nothing else: body 11 pt, `h2` 18 pt,
  `h4` 13 pt, the main tables 11 pt.
- The five letter report templates (tenancy offer, owner LOI, the two NOCs, the
  management contract) carry `o_report_letter` on their `.page` div and t-call
  the style. One style, one place.
- `report/letter_style.xml` registered in `__manifest__` before the reports;
  version → 20.0.1.70.0.

**Verified.** Odoo 20 Community, local build against template `v1`: full
`c2p_property_lease` suite **803 passed, 0 failed** (a second test in
`test_report_paperformat.py` walks all five reports and asserts each t-calls the
style; a letter report that stops calling it fails). The rendered HTML carries
the `.o_report_letter` wrapper and the 11 pt rule (asserted directly).
Enterprise 20 / Odoo.sh: **NOT RUN**.

**Note on the preview.** The local wkhtmltopdf is unpatched: it renders a serif
fallback (live uses Lato) and smart-shrinks the page, so it does **not** show the
font size faithfully. The CSS is correct and injected; the true size renders on
Odoo.sh. Confirm and fine-tune against the live print.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh; verify the size
on the live print and adjust the one value if needed.
