{
    "name": "C2P Property: Decisions in Approvals",
    "version": "20.0.1.0.0",
    "category": "Services/Real Estate",
    "summary": "Cheque exceptions, cheque holds and third-party undertakings are "
    "decided in Odoo's Approvals app, by the people named on three approval types",
    "author": "C2P Consultants",
    "website": "https://www.core2plus.com",
    "license": "OPL-1",
    # The one module in this repository that names an Enterprise app in
    # `depends`. c2p_property_lease still has no dependency on Approvals, so it
    # installs and is tested on Community exactly as before; what lives here is
    # the part a registry check cannot carry, because the rules have to sit on
    # Approvals' own records and a model that may not exist cannot be
    # inherited. The price is stated rather than hidden: CI cannot install
    # this module (tools/ci_addons.py lists it as skipped and says why), so
    # its tests run on a database that has Approvals and nowhere else.
    "depends": [
        "c2p_property_lease",
        "approvals",
    ],
    "data": [
        "data/approval_category_data.xml",
        "views/approval_request_views.xml",
        "views/cheque_request_views.xml",
    ],
    # Installed together with Approvals wherever the property module is, so the
    # app cannot be present with the rules below missing from its records.
    "auto_install": True,
    "installable": True,
}
