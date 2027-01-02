"""NS-042/NS-043: the letter-style documents share one paper format and one
font-size style, so they print alike - not the invoice-tight company default.
One format, one style, one place each; these walk every report that must use
them, so a new letter report added without them, or either edited away from one,
fails here."""

from odoo.tests.common import TransactionCase

# The five letter documents. The report action and its qweb template share the
# stem, so one list drives both checks.
LETTER_REPORTS = (
    "tenancy_quotation",
    "tenant_quotation_form",
    "management_offer",
    "ejari_noc",
    "signage_noc",
    "management_contract",
    "head_lease_agreement",
    "payment_schedule",
    "tenancy_particulars",
    "tenancy_addendum",
    "move_in_permit",
    "key_acknowledgement",
    "move_out_request",
)


class TestLetterPaperFormat(TransactionCase):
    def test_the_letter_documents_use_the_letter_paper_format(self):
        fmt = self.env.ref("c2p_property_lease.paperformat_property_letter")
        for stem in LETTER_REPORTS:
            action = self.env.ref(f"c2p_property_lease.action_report_{stem}")
            self.assertEqual(action.paperformat_id, fmt, stem)

    def test_the_letter_documents_share_the_letter_style(self):
        """NS-043. One font-size style, t-called by every letter report, so
        they read alike. A letter report that stops calling it fails here."""
        for stem in LETTER_REPORTS:
            view = self.env.ref(f"c2p_property_lease.report_{stem}")
            self.assertIn("report_letter_style", view.arch, stem)
