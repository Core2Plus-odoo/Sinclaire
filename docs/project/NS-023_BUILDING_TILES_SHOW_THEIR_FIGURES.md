# NS-023. The building's tiles show their figures

**Task.** Found on the production database and noted on 23 December 2026,
fixed on the 24th while C2P was walking a building through: on the building
page the Occupancy, Coverage and Break-even tiles showed a label and no
number. The same figures were printed correctly in the field list below.

**Cause.** `sinclaire_workspace` puts the tiles above the sheet and then hides
the duplicated figures in the list, for every building that has tiles. That
second rule was written as a bare `//field[@name=...]`. Both rules are in one
inherited view and run in order, so by the time the second ran, the tile was
the first field of that name in the form. It hid the tiles and left the
duplicates: the opposite of what its comment says.

**Why no test caught it.** The existing test read the text of the rule and
counted four conditional swaps, which was true. Nothing read the form a user
is served. This is the repository's recurring defect in a view: a rule and
its target that must agree, with nothing asserting that they do.

**Repository status before.** `main` at `74ff626`, `sinclaire_workspace`
`20.0.1.8.1`, deployed.

**Impact.** `sinclaire_workspace` only, `20.0.1.8.2`. Four paths in one view
become `//sheet//field[...]`. Presentation layer; no model change.

**Verified.** In this container against Odoo 20 Community: a new test reads
the served form and asserts that each of the three tiles is unconditional and
that the one copy of each figure in the sheet is shown for brokerage only. With
the old path restored that test fails and the rest pass. The module's 109
tests pass on an upgraded database.

**Verified on Enterprise**, 24 December 2026: the Odoo.sh staging build took
the upgrade to `20.0.1.8.2`, and a head-lease building opened in a browser
shows a number on all five tiles (occupancy, gross margin, coverage,
break-even occupancy, vacant), where three had shown none.

**Remaining decisions.** None.

**Next action.** C2P's decision on the merge.
