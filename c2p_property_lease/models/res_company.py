from odoo import fields
from odoo import models

# The document controls a company can switch. One tuple, read by the write
# below and walked by the tests, so a control cannot be added to the company
# without its switching being recorded as well. The third arrived that way
# (NS-027), and the tests that walk the tuple covered it before it had any of
# its own.
DOCUMENT_CONTROLS = ("c2p_documents_hold_steps", "c2p_documents_second_person", "c2p_documents_need_copy")


class ResCompany(models.Model):
    _inherit = "res.company"

    # No accounts are chosen here. Where a security deposit is posted, and
    # where landlord rent is charged, are the accounts on the two products
    # (Security Deposit, Head Lease Rent); how landlord rent is spread is
    # Odoo's own deferred expense setting. Each had a setting of this module
    # until 20.0.1.47.0, beside the place Odoo already keeps it.

    # Who an acquisition is handed to when nobody has said otherwise. The
    # client asked for this by name - their Head of Accounts as the Finance
    # reviewer and their CEO as the approver, every time a building enters the
    # pipeline. Names do not belong in code, and the people will change; the
    # company holds the three defaults and the opportunity copies them when it
    # is created. Each stays a field on the opportunity, so one building can
    # still go to somebody else.
    c2p_acquisition_finance_user_id = fields.Many2one(
        "res.users",
        string="Default Finance Reviewer",
        help="Proposed as the Finance reviewer on every new property opportunity.",
    )
    c2p_acquisition_approver_user_id = fields.Many2one(
        "res.users",
        string="Default Approver",
        help="Proposed as the Senior Management approver on every new property opportunity.",
    )
    c2p_acquisition_admin_user_id = fields.Many2one(
        "res.users",
        string="Default Admin Owner",
        help="Proposed as the Admin / Property Management owner on every new property opportunity.",
    )

    # NS-037. Who registers a new tenancy on Ejari. The client asked for a to-do
    # to this person every time a tenancy is activated without an Ejari number.
    # A name does not belong in code and the person will change, so the company
    # holds it and the activation reads it.
    c2p_ejari_officer_id = fields.Many2one(
        "res.users",
        string="Ejari Officer",
        help="Given a to-do to register the tenancy on Ejari and enter the Ejari number "
        "whenever a tenancy is activated without one.",
    )

    # NS-047. Who sees a new tenant through DEWA and Zeenar. Told by a to-do
    # when the Ejari number is entered, as the client asked (Leasing 8).
    c2p_utilities_officer_id = fields.Many2one(
        "res.users",
        string="Utilities Officer",
        help="Given a to-do to help the tenant open the DEWA and Zeenar accounts when the Ejari number is entered.",
    )

    # NS-040. Who signs the management-contract letter to the Land Department and
    # the owner NOCs. Same reason as the officers above: a name does not belong
    # in code, so the company holds the signatory and the letter reads it. The
    # Emirates ID is held here too and never committed - this repository is
    # public (hard rule 1); the value is entered in the live database.
    c2p_authorised_signatory_id = fields.Many2one(
        "res.users",
        string="Authorised Signatory",
        help="Signs the management-contract letter and the owner NOCs. The letter "
        "prints this person's name; the trade licence comes from the company's "
        "Company ID (company_registry).",
    )
    c2p_signatory_eid = fields.Char(
        string="Signatory Emirates ID",
        help="The authorised signatory's Emirates ID, printed on the management "
        "contract letter. Entered in the live database, never committed.",
    )
    c2p_commission_payee_id = fields.Many2one(
        "res.partner",
        string="Commission Payable To",
        help="NS-046. Whose name the tenant's commission cheque is written in, where that is not this "
        "company. Printed on the Tenant Quotation form; empty prints this company.",
    )
    c2p_trade_licence = fields.Char(
        string="Trade Licence No.",
        help="The company's trade licence number, printed on the management "
        "contract letter. res.company has no company_registry in v20, so the "
        "number is held here and entered in the live database.",
    )

    # BR-038 and BR-077 hold a step until its documents are in, and the
    # client's flow chart has one department collect a document and another
    # verify it. Both are the client's controls and both are ON unless a
    # company switches them off.
    #
    # C2P asked for the switches on 24 December 2026, for the period before the
    # client's people and papers are in the system: one person walking a
    # building through with nothing to attach is stopped at the first hand-off,
    # and cannot verify what they received themselves. They are settings and
    # not deletions, so the rules - and the tests that prove them - are still
    # here on the day they are switched back (NS-021, OD-38).
    c2p_documents_hold_steps = fields.Boolean(
        string="Hold a Step Until Its Documents Are In",
        default=True,
        help="On: a step that needs documents is refused until they are in - Send to Finance, "
        "Verify & Create Records, signing, activation, keys and closing a move-out (BR-038, "
        "BR-077). Off: the step goes through and the record's history notes what was outstanding.",
    )
    c2p_documents_second_person = fields.Boolean(
        string="A Second Person Verifies Documents",
        default=True,
        help="On: whoever received a document cannot also verify, reject or set it aside. "
        "Off: the same person may do both. Who received and who verified are recorded either way.",
    )
    # NS-021 left this one alone on purpose: a document marked Received with
    # nothing attached is a false record, and neither of the two switches was
    # about that. Then the client's first reviewer ticked a document on
    # 25 December 2026 with no file to hand, was refused, and stopped using the
    # checklist. A review of how the process runs cannot wait for the paper,
    # so C2P asked for the rule to be switchable on the same footing. What
    # keeps the record honest while it is off is that the document's own
    # history says it was marked with no copy.
    c2p_documents_need_copy = fields.Boolean(
        string="A Document Is Received With Its Copy",
        default=True,
        help="On: a document cannot be marked Received or Verified until its copy is attached "
        "to the checklist. Off: it can be marked with nothing attached, and the document's "
        "history says so.",
    )

    def write(self, vals):
        """Switching a control off is itself worth a record.

        Each step that passes with documents outstanding notes it on its own
        record, and a document carries who received and who verified it. What
        neither says is when the company stopped asking, or who decided. A
        company has no history of its own, so the note goes on its contact.
        """
        switched = [f for f in DOCUMENT_CONTROLS if f in vals]
        if not switched:
            return super().write(vals)
        before = {company.id: {f: company[f] for f in switched} for company in self}
        result = super().write(vals)
        for company in self:
            for field in switched:
                if before[company.id][field] == company[field]:
                    continue
                company.partner_id.sudo().message_post(
                    body=self.env._(
                        "%(user)s switched %(state)s: %(control)s.",
                        user=self.env.user.display_name,
                        state=self.env._("on") if company[field] else self.env._("OFF"),
                        control=company._fields[field]._description_string(self.env),
                    )
                )
        return result


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    c2p_acquisition_finance_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_finance_user_id", readonly=False
    )
    c2p_acquisition_approver_user_id = fields.Many2one(
        related="company_id.c2p_acquisition_approver_user_id", readonly=False
    )
    c2p_acquisition_admin_user_id = fields.Many2one(related="company_id.c2p_acquisition_admin_user_id", readonly=False)
    c2p_ejari_officer_id = fields.Many2one(related="company_id.c2p_ejari_officer_id", readonly=False)
    c2p_utilities_officer_id = fields.Many2one(related="company_id.c2p_utilities_officer_id", readonly=False)
    c2p_authorised_signatory_id = fields.Many2one(related="company_id.c2p_authorised_signatory_id", readonly=False)
    c2p_signatory_eid = fields.Char(related="company_id.c2p_signatory_eid", readonly=False)
    c2p_trade_licence = fields.Char(related="company_id.c2p_trade_licence", readonly=False)
    c2p_commission_payee_id = fields.Many2one(related="company_id.c2p_commission_payee_id", readonly=False)
    c2p_documents_hold_steps = fields.Boolean(related="company_id.c2p_documents_hold_steps", readonly=False)
    c2p_documents_second_person = fields.Boolean(related="company_id.c2p_documents_second_person", readonly=False)
    c2p_documents_need_copy = fields.Boolean(related="company_id.c2p_documents_need_copy", readonly=False)
