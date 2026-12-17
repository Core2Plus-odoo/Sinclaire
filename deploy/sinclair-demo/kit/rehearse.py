# ruff: noqa  -- run inside `odoo shell`, which provides `env`.
# Dry run of the run sheet's click path, as each role, on a copy of the demo DB.
# Every "refuse" must raise; every "do" must succeed. Prints a pass/fail table.
import base64, logging, traceback
from datetime import date, timedelta
from odoo.exceptions import UserError, ValidationError, AccessError

_l = logging.getLogger("rehearsal")
U = {
    u.login: u
    for u in env["res.users"].search(
        [("login", "in", ["bd", "finance", "ceo", "admin.pm", "leasing", "leasing.manager", "accounts"])]
    )
}
PDF = base64.b64encode(b"%PDF-1.4\n% demo\n")
R = []


def do(label, fn):
    try:
        with env.cr.savepoint():
            fn()
        R.append(("ok  ", label, ""))
    except Exception as e:
        R.append(("FAIL", label, f"{type(e).__name__}: {str(e)[:160]}"))


def refuse(label, fn, expect=""):
    try:
        with env.cr.savepoint():
            fn()
        R.append(("FAIL", label, "was NOT refused"))
    except (UserError, ValidationError, AccessError) as e:
        msg = str(e).replace("\n", " ")
        R.append(("ok  " if expect.lower() in msg.lower() else "WARN", label, msg[:150]))


def receive(lines, user):
    for l in lines:
        a = (
            env["ir.attachment"]
            .with_user(user)
            .create({"name": "copy.pdf", "datas": PDF, "res_model": l._name, "res_id": l.id})
        )
        l.with_user(user).write({"attachment_ids": [(4, a.id)]})
        l.with_user(user).action_receive()


# 2. Acquisition, live part
A = env["c2p.property.opportunity"].search([("name", "=", "Al Qusais Residence")])
refuse("2.2 Send to Finance without Title Deed", lambda: A.with_user(U["bd"]).action_send_to_finance(), "Title Deed")
do(
    "2.3 Receive 3 ownership docs, Send to Finance",
    lambda: (
        receive(A.document_check_ids.filtered(lambda c: c.mandatory and c.stage == "sourcing"), U["bd"]),
        A.with_user(U["bd"]).action_send_to_finance(),
    ),
)
refuse("2.4 BD cannot Return Costing", lambda: A.with_user(U["bd"]).action_return_costing())


def cost():
    for cat, amt in [
        ("dewa", 60000),
        ("cleaning", 28000),
        ("salary", 30000),
        ("insurance", 18000),
        ("sourcing_commission", 30000),
    ]:
        env["c2p.operating.cost.line"].with_user(U["finance"]).create(
            {"opportunity_id": A.id, "category": cat, "annual_amount": amt}
        )
    A.with_user(U["finance"]).write({"proposed_annual_cost": 760000})
    A.with_user(U["finance"]).action_return_costing()


do("2.4 Finance costs and returns", cost)
R.append(("info", f"   break-even {A.breakeven_occupancy:.1f}%  suggested rent {A.suggested_annual_rent:,.0f}", ""))
do("2.5 Send to Management", lambda: A.with_user(U["bd"]).action_send_to_management())
refuse("2.5 Admin cannot approve terms", lambda: A.with_user(U["admin.pm"]).action_approve())
do("2.5 CEO approves", lambda: A.with_user(U["ceo"]).action_approve())
do(
    "2.6 Offer, owner wants changes, resubmit, accepted",
    lambda: (
        A.with_user(U["bd"]).action_record_offer_sent(),
        A.with_user(U["bd"]).action_negotiate(),
        A.with_user(U["bd"]).action_resubmit_offer(),
        A.with_user(U["bd"]).action_record_offer_sent(),
        A.with_user(U["bd"]).action_record_acceptance(),
    ),
)
R.append(("info", f"   A state {A.state}, rounds {A.negotiation_rounds}", ""))

B = env["c2p.property.opportunity"].search([("name", "=", "Muhaisnah Court")])
chq = B.document_check_ids.filtered(lambda c: c.requirement_id.code == "CHEQUE_COPIES")
refuse("2.7 Admin verifies what Admin received", lambda: chq.with_user(U["admin.pm"]).action_verify(), "someone else")
refuse(
    "2.7 BD cannot verify",
    lambda: (
        B.document_check_ids.filtered(lambda c: c.state == "received" and c != chq)[:1]
        .with_user(U["bd"])
        .action_verify()
    ),
)
refuse("2.8 Convert before verification", lambda: B.with_user(U["ceo"]).action_convert())
do(
    "2.7 Admin verifies the 13 others",
    lambda: (
        B.document_check_ids.filtered(lambda c: c.state == "received" and c != chq)
        .with_user(U["admin.pm"])
        .action_verify()
    ),
)
do("2.7 CEO verifies cheque copies", lambda: chq.with_user(U["ceo"]).action_verify())
do("2.8 Verify & Create Records", lambda: B.with_user(U["ceo"]).action_convert())
R.append(("info", f"   building {B.building_id.display_name}, head lease {B.head_lease_id.state}", ""))

# 3. Head lease and units
if B.head_lease_id:
    refuse(
        "3.1 Activate head lease with evidence missing",
        lambda: B.head_lease_id.with_user(U["admin.pm"]).action_activate(),
    )
C = env["c2p.unit"].search([("name", "=", "DEMO-501")])
refuse("3.2 Release unit without DEWA no.", lambda: C.with_user(U["leasing.manager"]).action_release(), "DEWA")
refuse(
    "3.2 Leasing agent cannot release",
    lambda: (C.with_user(U["admin.pm"]).write({"dewa_no": "6650501"}), C.with_user(U["leasing"]).action_release()),
)
do(
    "3.2 Leasing Manager releases after DEWA no.",
    lambda: (
        C.with_user(U["admin.pm"]).write({"dewa_no": "6650501"}),
        C.with_user(U["leasing.manager"]).action_release(),
    ),
)

# 4. Letting
D = env["c2p.lease"].search([("tenant_id.name", "=", "Demo Tenant – Ahmed")])
refuse("4.3 Activate with 4 cheques outstanding", lambda: D.with_user(U["leasing"]).action_activate(), "outstanding")
refuse("4.x Status written directly", lambda: D.with_user(U["leasing"]).write({"state": "active"}))


def exception():
    ex = (
        env["c2p.lease.cheque.exception"]
        .with_user(U["leasing"])
        .create(
            {
                "lease_id": D.id,
                "reason": "Tenant's company cheques arrive next week.",
                "conditions": "All 4 cheques within 7 days.",
                "deadline": date.today() + timedelta(days=7),
                "responsible_user_id": U["leasing"].id,
            }
        )
    )
    ex.with_user(U["leasing.manager"]).action_approve()


do("4.3a Leasing agent requests exception, manager approves", exception)
refuse("4.3b Leasing AGENT activates (access check)", lambda: D.with_user(U["leasing"]).action_activate())
do("4.3c Leasing MANAGER activates", lambda: D.with_user(U["leasing.manager"]).action_activate())
R.append(("info", f"   D state {D.state}, unit {D.unit_id.state}", ""))

# 6. Move-out and re-let
mo = env["c2p.lease.moveout"].search([("state", "=", "settlement_proposed")], limit=1)
refuse("6.2 Whoever proposed cannot approve", lambda: mo.with_user(U["accounts"]).action_approve_settlement())


def complete():
    mo.with_user(U["leasing.manager"]).action_approve_settlement()
    late = mo._unresolved_cheques()
    R.append(("info", f"   {len(late)} cheque(s) after move-out to return first", ""))
    late.with_user(U["accounts"]).action_pdc_cancel()
    mo.with_user(U["leasing"]).write(
        {
            "keys_returned": True,
            "dewa_clearance": True,
            "accounting_posted": True,
            "refund_settled": True,
            "tenant_acknowledged": True,
        }
    )
    mo.with_user(U["leasing.manager"]).action_complete()


do("6.2 Leasing Manager approves, Complete", complete)
R.append(("info", f"   move-out {mo.state}, unit {mo.lease_id.unit_id.state}", ""))


# 7. CEO dashboard
def dash():
    d = env["c2p.ceo.dashboard"].with_user(U["ceo"]).create({}) if "c2p.ceo.dashboard" in env else None
    if d is None:
        raise Exception("dashboard model not found: " + ", ".join(m for m in env.registry if "dashboard" in m))
    R.append(
        (
            "info",
            f"   occupancy {d.occupancy_rate:.1f}%  below cost {d.buildings_below_cost}  break-even {d.breakeven_occupancy:.1f}%  vacancy loss {d.vacancy_loss:,.0f}  cash gap {d.expected_cash_gap:,.0f}",
            "",
        )
    )


do("7 CEO command centre computes", dash)

lease6 = mo.lease_id
U6 = lease6.unit_id


def relet():
    l = (
        env["c2p.lease"]
        .with_user(U["leasing"])
        .create(
            {
                "tenant_id": env["res.partner"].create({"name": "Next Tenant"}).id,
                "unit_id": U6.id,
                "date_start": date.today(),
                "date_end": date.today() + timedelta(days=364),
                "annual_rent": U6.market_rent or 50000,
                "cheque_count": "1",
            }
        )
    )
    l.with_user(U["leasing"]).action_activate()


if mo.state == "done":
    refuse("6.3 Let the Vacant unit before turnaround", relet, "turnaround")
    do("6.3 Turnaround Complete", lambda: U6.with_user(U["leasing.manager"]).action_turnaround_complete())
R.append(("info", f"   vacant units with loss: {env['c2p.unit'].search_count([('vacancy_loss', '>', 0)])}", ""))
for s, l, m in R:
    print(f"{s} {l}" + (f"\n       {m}" if m else ""))
env.cr.rollback()
