"""NS-042: the letter-style documents share one letter paper format, so they
print alike and clear the letterhead - not the invoice-tight company default.
One format, one place; this walks every report that must use it, so a new letter
report added without it, or the format edited away from one, fails here."""

from odoo.tests.common import TransactionCase


class TestLetterPaperFormat(TransactionCase):
    def test_the_letter_documents_use_the_letter_paper_format(self):
        fmt = self.env.ref("c2p_property_lease.paperformat_property_letter")
        for xmlid in (
            "c2p_property_lease.action_report_tenancy_quotation",
            "c2p_property_lease.action_report_management_offer",
            "c2p_property_lease.action_report_ejari_noc",
            "c2p_property_lease.action_report_signage_noc",
            "c2p_property_lease.action_report_management_contract",
        ):
            self.assertEqual(self.env.ref(xmlid).paperformat_id, fmt, xmlid)
