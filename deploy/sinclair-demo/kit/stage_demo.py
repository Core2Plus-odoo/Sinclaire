# ruff: noqa  -- run inside `odoo shell`, which provides `env`.
# Run inside `odoo shell` after setup_demo.py. Stages the records the run sheet
# uses, each driven through the real buttons as the role that owns the step, so
# nothing is in a state a user could not have reached. Invented data only.
import base64, logging
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

_l = logging.getLogger("demo")
U = {
    u.login: u
    for u in env["res.users"].search(
        [("login", "in", ["bd", "finance", "ceo", "admin.pm", "leasing", "leasing.manager", "accounts"])]
    )
}
PDF = base64.b64encode(b"%PDF-1.4\n% demo copy\n")
today = date.today()


def attach(line, user, name=None):
    att = (
        env["ir.attachment"]
        .with_user(user)
        .create(
            {
                "name": name or f"{line.requirement_id.name}.pdf",
                "datas": PDF,
                "mimetype": "application/pdf",
                "res_model": line._name,
                "res_id": line.id,
            }
        )
    )
    line.with_user(user).write({"attachment_ids": [(4, att.id)]})


def receive(lines, user):
    for l in lines:
        attach(l, user)
        l.with_user(user).action_receive()


landlord = env["res.partner"].search([("name", "=", "Demo Owner Holdings LLC")], limit=1) or env["res.partner"].create(
    {"name": "Demo Owner Holdings LLC", "is_company": True, "city": "Dubai"}
)
Opp = env["c2p.property.opportunity"]
common = {
    "landlord_id": landlord.id,
    "finance_user_id": U["finance"].id,
    "approver_user_id": U["ceo"].id,
    "admin_user_id": U["admin.pm"].id,
}

# A. Fresh opportunity: the live acquisition starts here.
if not Opp.search([("name", "=", "Al Qusais Residence")]):
    Opp.with_user(U["bd"]).create(
        dict(
            common,
            name="Al Qusais Residence",
            location="Al Qusais",
            plot_no="245-118",
            building_configuration="G+4",
            apartment_count=24,
            shop_count=2,
            indicative_annual_rent=1_200_000,
            source_note="Owner introduced by a broker; first viewing done.",
        )
    )

# B. Opportunity waiting on Admin, every mandatory document received.
name_b = "Muhaisnah Court"
b = Opp.search([("name", "=", name_b)])
if not b:
    b = Opp.with_user(U["bd"]).create(
        dict(
            common,
            name=name_b,
            location="Muhaisnah 4",
            plot_no="264-301",
            building_configuration="G+5",
            apartment_count=30,
            shop_count=3,
            indicative_annual_rent=1_550_000,
        )
    )
    receive(b.document_check_ids.filtered(lambda c: c.mandatory and c.stage == "sourcing"), U["bd"])
    b.with_user(U["bd"]).action_send_to_finance()
    for cat, amt in [
        ("dewa", 70000),
        ("cleaning", 32000),
        ("salary", 30000),
        ("insurance", 21000),
        ("lift", 18000),
        ("fire_safety", 16000),
        ("dcd", 9000),
        ("pest_control", 6000),
        ("waste", 9000),
        ("general", 15000),
        ("sourcing_commission", 36000),
    ]:
        env["c2p.operating.cost.line"].with_user(U["finance"]).create(
            {"opportunity_id": b.id, "category": cat, "annual_amount": amt}
        )
    b.with_user(U["finance"]).write({"proposed_annual_cost": 980_000, "cost_note": "3 years, 1 month grace."})
    b.with_user(U["finance"]).action_return_costing()
    b.with_user(U["bd"]).action_send_to_management()
    b.with_user(U["ceo"]).action_approve()
    b.with_user(U["bd"]).action_record_offer_sent()
    b.with_user(U["bd"]).action_record_acceptance()
    rest = b.document_check_ids.filtered(lambda c: c.mandatory and c.state == "required")
    cheques = rest.filtered(lambda c: c.requirement_id.code == "CHEQUE_COPIES")
    # Admin received the cheque copies himself, so his own Verify on that line
    # is refused live: the second check must be a second person.
    receive(rest - cheques, U["bd"])
    receive(cheques, U["admin.pm"])
    b.with_user(U["bd"]).action_hand_to_admin()

# C. A Draft unit with no DEWA number: Release is refused live.
bld = env["c2p.building"].search([], order="id", limit=1)
if not env["c2p.unit"].search([("name", "=", "DEMO-501")]):
    env["c2p.unit"].with_user(U["admin.pm"]).create(
        {
            "name": "DEMO-501",
            "building_id": bld.id,
            "unit_type": "1br",
            "floor": "5",
            "area_sqft": 780,
            "market_rent": 62000,
        }
    )

# D. A tenancy at Registration Pending with no cheques: Activate is refused live.
tenant = env["res.partner"].search([("name", "=", "Demo Tenant – Ahmed")], limit=1) or env["res.partner"].create(
    {"name": "Demo Tenant – Ahmed"}
)
if not env["c2p.lease"].search([("tenant_id", "=", tenant.id)]):
    unit = (
        env["c2p.unit"]
        .with_user(U["admin.pm"])
        .create(
            {
                "name": "DEMO-502",
                "building_id": bld.id,
                "unit_type": "1br",
                "floor": "5",
                "area_sqft": 790,
                "market_rent": 64000,
                "dewa_no": "6650502",
            }
        )
    )
    unit.with_user(U["leasing.manager"]).action_release()
    lease = (
        env["c2p.lease"]
        .with_user(U["leasing"])
        .create(
            {
                "tenant_id": tenant.id,
                "unit_id": unit.id,
                "date_start": today + timedelta(days=7),
                "date_end": today + relativedelta(years=1, days=6),
                "annual_rent": 64000,
                "security_deposit": 3200,
                "cheque_count": "4",
            }
        )
    )
    app = lease.document_check_ids.filtered(lambda c: c.mandatory and c.stage == "tenant_application")
    receive(app, U["leasing"])
    app.with_user(U["admin.pm"]).action_verify()
    for step in ("action_submit_for_approval",):
        getattr(lease.with_user(U["leasing"]), step)()
    lease.with_user(U["leasing.manager"]).action_approve()
    lease.with_user(U["leasing"]).action_send_for_signature()
    lease.with_user(U["leasing"]).action_mark_signed()
    lease.with_user(U["leasing"]).action_submit_registration()

# E. A running tenancy ending within 60 days, for the renewal alert.
live = env["c2p.lease"].search([("state", "=", "active")], order="id")
soon = live.filtered(lambda l: l.date_end and today < l.date_end <= today + timedelta(days=60))
if not soon:
    pick = live[0]
    pick.with_context(**{pick.LOADED_CONTEXT_KEY: True}).write({"date_end": today + timedelta(days=45)})
    soon = pick
env["c2p.lease"]._cron_lease_expiry_alerts()

# E2. Two tenancies that ended 40 and 75 days ago, so vacancy loss is real.
if not env["c2p.lease"].search_count([("state", "=", "expired")]):
    for lease, days in zip((live - soon)[-2:], (40, 75)):
        lease.with_context(**{lease.LOADED_CONTEXT_KEY: True}).write(
            {
                "date_start": today - timedelta(days=days) - relativedelta(years=1),
                "date_end": today - timedelta(days=days),
            }
        )
    env["c2p.lease"]._cron_expire_leases()
    env["c2p.unit"]._cron_refresh_vacancy()

# F. A move-out waiting for the Leasing Manager's settlement approval.
Move = env["c2p.lease.moveout"]
if not Move.search([]):
    target = (live - soon)[1:2]
    case = Move.with_user(U["leasing"]).create(
        {"lease_id": target.id, "move_out_date": today + timedelta(days=10), "request_channel": "form"}
    )
    case.with_user(U["accounts"]).action_calculate_dues()
    case.with_user(U["leasing.manager"]).action_approve_inspection()
    case.with_user(U["leasing"]).action_record_inspection()
    case.with_user(U["accounts"]).action_propose_settlement()

_l.warning(
    "staged: opp A=%s B=%s(%s) unit C=%s lease D=%s soon=%s moveouts=%s",
    Opp.search_count([("name", "=", "Al Qusais Residence")]),
    b.state,
    b.documents_progress,
    env["c2p.unit"].search([("name", "=", "DEMO-501")]).state,
    env["c2p.lease"].search([("tenant_id", "=", tenant.id)]).state,
    soon[:1].date_end,
    Move.search([]).mapped("state"),
)
