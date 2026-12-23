"""Shared test helpers.

This exists because BR-027 made the same seven fields necessary in three
different fixtures across two modules, and a fourth copy was about to be
written. Copied fixture setup drifts: one copy gets a new required field and
the others are fixed later, one failing test at a time, by whoever next runs
the suite.

These helpers build records that satisfy the gates rather than records that
bypass them, which is the point. A fixture that sidesteps a control tests the
world as it is not.
"""

from datetime import date

from odoo import fields
from odoo.tests.common import new_test_user


def building_vals(env, code, name=None, **kw):
    """A building complete enough to carry an active head lease.

    BR-021 and BR-027: without the plot and municipality references no head
    lease over this building can be activated, because a building nobody can
    identify to the municipality is one whose tenancies cannot be registered.
    """
    plan = env["account.analytic.plan"].search([], limit=1) or env["account.analytic.plan"].create(
        {"name": "Test Properties"}
    )
    vals = {
        "name": name or f"{code} Tower",
        "code": code,
        "plot_no": f"{code}-PLOT-{100 + len(code)}",
        "municipality_no": f"{600 + ord(code[0])}-{code}",
        "analytic_account_id": env["account.analytic.account"]
        .create({"name": name or f"{code} Tower", "plan_id": plan.id})
        .id,
    }
    vals.update(kw)
    return vals


def head_lease_vals(env, building, landlord, **kw):
    """A head lease that BR-027 will let you activate.

    Every value here stands for something a signed agreement would say. They
    are not placeholders chosen to satisfy a check: a fixture that fills
    `agreement_ref` with "x" would pass the gate while teaching the reader
    that the field does not matter.
    """
    bank = env["res.partner.bank"].search([("partner_id", "=", landlord.id)], limit=1) or env[
        "res.partner.bank"
    ].create(
        {
            "account_number": f"AE07 0331 {abs(hash((landlord.id, building.id))) % 10**12:012d}",
            "partner_id": landlord.id,
        }
    )
    vals = {
        "building_id": building.id,
        "landlord_id": landlord.id,
        "date_start": date(2026, 1, 1),
        "date_end": date(2026, 12, 31),
        "annual_amount": 400000.0,
        "cheque_count": "4",
        "agreement_ref": f"HLA-{building.code}-2026",
        "date_signed": date(2025, 12, 10),
        "landlord_bank_id": bank.id,
        "insurance_expiry": date(2027, 6, 30),
        "sublease_permitted": True,
        "contracting_party": "manager",
        # BR-022: tenant cheques are made out to this company unless a test
        # says otherwise. Spelled out rather than left NULL, because NULL
        # here is an unanswered question and this one has an answer.
        "collection_party": "manager",
    }
    vals.update(kw)
    return vals


def attach_copy(env, line, user):
    """A copy of the document, attached by `user`, as the checklist requires."""
    attachment = (
        env["ir.attachment"]
        .with_user(user)
        .create(
            {
                "name": f"{line.requirement_id.code}.pdf",
                "raw": b"%PDF-1.4 test copy",
                "mimetype": "application/pdf",
                "res_model": line._name,
                "res_id": line.id,
            }
        )
    )
    line.with_user(user).write({"attachment_ids": [(4, attachment.id)]})
    return attachment


def collect_documents(env, opportunity, user, stage=None):
    """Business Development's lane: attach each mandatory copy and receive it.

    BR-038. Through the same buttons a person uses, so a fixture cannot reach a
    state the gates would refuse to a user.
    """
    lines = opportunity.document_check_ids.filtered(lambda c: c.mandatory and c.state == "required")
    if stage:
        lines = lines.filtered(lambda c: c.stage == stage)
    for line in lines:
        attach_copy(env, line, user)
        line.with_user(user).action_receive()
    return lines


def verify_documents(opportunity, user):
    """Admin / Property Management's lane: verify what was received."""
    received = opportunity.document_check_ids.filtered(lambda c: c.state == "received")
    received.with_user(user).action_verify()
    return received


def walk_to_details(opportunity, user):
    """Stages 1 to 3 of the BDM workflow, through the buttons a person uses.

    Leaves the opportunity in Building Details & Inventory with a unit list
    that reconciles with its stated counts - the earliest point at which the
    hand-off to Finance can be asked for. As with the documents, the gates are
    exercised and not bypassed.
    """
    opp = opportunity.with_user(user)
    opp.write(
        {
            "contact_name": "Fixture Agent",
            "contact_phone": "+971 4 000 0000",
            "location": opp.location or "Bur Dubai",
        }
    )
    opp.action_start_inspection()
    opp.write(
        {
            "inspection_date": fields.Date.context_today(opp),
            "inspected_by_id": user.id,
            "inspection_status": "suitable",
        }
    )
    opp.action_record_inspection()
    lines = [
        {"name": f"A{number:03d}", "unit_type": "1br", "floor": "1", "area_sqft": 750.0}
        for number in range(1, opp.apartment_count + 1)
    ] + [
        {"name": f"S{number:02d}", "unit_type": "shop", "floor": "G", "area_sqft": 400.0}
        for number in range(1, opp.shop_count + 1)
    ]
    opp.write({"furnishing": "unfurnished", "unit_line_ids": [(0, 0, line) for line in lines]})
    return opportunity


def document_clerks(env):
    """The two people a tenant's file needs: one to collect, another to verify."""
    users = []
    for login, groups in (
        ("c2p_clerk_collect", "c2p_property_lease.group_property_user"),
        (
            "c2p_clerk_verify",
            "c2p_property_lease.group_property_user,c2p_property_lease.group_property_administrator",
        ),
    ):
        user = env["res.users"].search([("login", "=", login)])
        users.append(user or new_test_user(env, login=login, groups=groups, name=login))
    return users


def complete_tenant_file(lease, *stages):
    """Collect and verify a tenancy's mandatory documents through the buttons.

    BR-077. By default the two sets activation asks for.
    """
    env = lease.env
    collector, verifier = document_clerks(env)
    lease.sudo().action_build_tenant_file()
    wanted = stages or ("tenant_application", "tenant_contract")
    lines = lease.sudo().document_check_ids.filtered(lambda c: c.mandatory and c.stage in wanted and c.level < 2)
    for line in lines.sudo(False):
        if line.state != "received":
            attach_copy(env, line, collector)
        line.with_user(verifier).action_verify()
    return lines
