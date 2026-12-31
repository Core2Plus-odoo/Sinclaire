{
    "name": "C2P Property & Lease Management",
    "version": "20.0.1.68.0",
    "category": "Services/Real Estate",
    "summary": "Underwritten buildings, tenancy leases, tenant and landlord "
    "cheque registers, and deal margin for UAE property management",
    "author": "C2P Consultants",
    "website": "https://www.core2plus.com",
    "license": "OPL-1",
    # sale_subscription (Enterprise) is a SOFT dependency on purpose: it cannot
    # be vendored into this repo or installed in CI, so hard-depending on it
    # would mean this module is never install-tested. Everything here works on
    # Community; the rent-subscription actions light up when Subscriptions is
    # present and refuse with a clear message when it is not.
    "depends": [
        "base",
        "mail",
        "account",
        "sale",
        "analytic",
        "contacts",
        "crm",
    ],
    "data": [
        "security/c2p_security.xml",
        "security/ir.access.csv",
        "data/product_data.xml",
        "data/ir_sequence.xml",
        "data/ir_cron.xml",
        "data/crm_stage_data.xml",
        "data/mail_activity_type_data.xml",
        "views/head_lease_views.xml",
        "views/bank_facility_views.xml",
        "wizard/landlord_cheque_register_views.xml",
        "data/document_requirement_data.xml",
        "views/document_requirement_views.xml",
        # Before the opportunity views: a button there opens this action.
        "wizard/opportunity_unit_generate_views.xml",
        "wizard/opportunity_costing_upload_views.xml",
        "views/property_opportunity_views.xml",
        "report/costing_summary.xml",
        "report/owner_statement.xml",
        "report/tenancy_quotation.xml",
        "report/owner_documents.xml",
        "report/management_contract.xml",
        "views/building_views.xml",
        "views/unit_views.xml",
        "views/lease_views.xml",
        "views/lease_cheque_exception_views.xml",
        "views/cheque_hold_request_views.xml",
        "views/cheque_undertaking_views.xml",
        "views/lease_moveout_views.xml",
        # Before the event views: their header buttons reference this
        # action by xmlid, and %(xmlid)d is resolved as the view loads.
        "wizard/tenancy_event_move_views.xml",
        "views/tenancy_event_views.xml",
        "views/account_payment_views.xml",
        "wizard/pdc_register_views.xml",
        "wizard/lease_renew_views.xml",
        "wizard/lease_terminate_views.xml",
        "wizard/sample_loader_views.xml",
        "views/crm_lead_views.xml",
        "views/menus.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "application": True,
    "installable": True,
}
