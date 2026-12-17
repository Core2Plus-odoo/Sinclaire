# ruff: noqa  -- run inside `odoo shell`, which provides `env`.
# Run inside `odoo shell -d <db>`: exec(open('/kit/setup_demo.py').read())
# Builds the Sinclair demo: UAE company, sample portfolio (invented data only),
# one user per role, and the staged records the run sheet uses.
import os, logging
from datetime import date, timedelta

_l = logging.getLogger("demo")
PWD = os.environ["DEMO_PASSWORD"]
M = "c2p_property_lease"

co = env.company

ROLES = [
    ("bd", "Business Development", [f"{M}.group_brokerage_manager"]),
    ("finance", "Finance", [f"{M}.group_finance", "account.group_account_invoice"]),
    ("ceo", "Senior Management (CEO)", [f"{M}.group_ceo"]),
    ("admin.pm", "Admin / Property Management", [f"{M}.group_property_administrator"]),
    ("leasing", "Leasing Agent", [f"{M}.group_leasing_agent"]),
    ("leasing.manager", "Leasing Manager", [f"{M}.group_property_manager"]),
    ("accounts", "Accounts", [f"{M}.group_finance", f"{M}.group_property_manager", "account.group_account_invoice"]),
]
U = {}
for login, name, groups in ROLES:
    u = env["res.users"].with_context(active_test=False).search([("login", "=", login)])
    gids = [env.ref("base.group_user").id] + [env.ref(g).id for g in groups]
    vals = {
        "name": name,
        "login": login,
        "password": PWD,
        "group_ids": [(6, 0, gids)],
        "company_id": co.id,
        "company_ids": [(6, 0, [co.id])],
    }
    u = u.write(vals) and u if u else env["res.users"].create(vals)
    U[login] = u
_l.warning("users: %s", list(U))

env["c2p.sample.portfolio"].load()
env.cr.commit()
_l.warning(
    "portfolio: %s buildings, %s units, %s leases",
    env["c2p.building"].search_count([]),
    env["c2p.unit"].search_count([]),
    env["c2p.lease"].search_count([]),
)

# The stock admin/admin login must not survive on a public address.
env.ref("base.user_admin").password = PWD
env.cr.commit()
