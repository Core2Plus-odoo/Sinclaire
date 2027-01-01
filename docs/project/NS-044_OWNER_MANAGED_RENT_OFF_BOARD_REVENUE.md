# NS-044 — Owner-managed rent must not reach board revenue

**Task.** A client point (voice note, 31 Dec): on a management-contract building
the tenant cheques are the landlord's and New Sinclair earns only a management
fee, so that rent must not count as New Sinclair revenue — unlike a head lease,
where the tenant rent *is* the revenue. Make the board figures honour that.

**Repository status.** Branch `ns-044-owner-managed-board-revenue` off `main`.
One module: `c2p_ceo_command_center` → 20.0.1.2.11.

**What was already right, and what was not.** The building model already carries
the distinction (BRD §6.1): `operating_model` Head Lease vs Owner Management,
with `contracted_rent = let_rent if head_lease else 0` and the owner's rent held
as `managed_rent` — "owner funds, never this company's revenue". But the CEO
dashboard re-derived portfolio revenue by summing **every active lease's rent**
with no operating-model filter, so the moment a building is set to Owner
Management its tenant rent would still land in board income and margin. Latent
only because all live buildings are currently Head Lease — the exact "two
structures that must agree, and nothing asserts it" defect. (All tenant rent
reading as revenue today is the same cause seen from the data side: nothing is
classified Owner Management yet.)

**Implemented (`models/dashboard.py`).**
- Board **revenue** now sums the buildings' own `contracted_rent`
  (`Building._read_group(domain, [], ["contracted_rent:sum"])`) — one definition
  of what counts as this company's rent, already zero off Head Lease, instead of
  a second lease-sum. This drives income, gross margin, margin %, coverage.
- The rent **averages** (`avg_rent_per_unit`, `avg_rent_per_sqft`) take
  head-leased leases/area as the denominator, to match the numerator.
- **Rent at risk** (`expiring_rent`) is head-leased only; the expiry **counts**
  (`expiring_30/60/90`, `expiring_lease_count`, `active_lease_count`,
  `lease_at_risk_rate`) stay portfolio-wide — the company manages owner-managed
  tenancies, it just does not bank their rent.

**The gate.** A new test builds an Owner Management building with a let unit at
AED 500,000 and asserts board revenue equals the **sum of the buildings' own
`contracted_rent`** (so the managed rent is absent) — which fails against the
pre-fix board (it would read 620,000, not 120,000).

**Verified.** Odoo 20 Community, local build against template `v1`:
`c2p_ceo_command_center` suite — see run. Enterprise 20 / Odoo.sh: **NOT RUN**.

**Still on the client to do (setup, Monday):** classify the management-contract
buildings as Owner Management and enter a Management Fee % — then their rent
drops out of board revenue automatically and only the fee counts.

**Next action.** Merge on approval; deploys to `main` → Odoo.sh.
