"""BR-033: the eleven stages an enquiry passes through.

Set-up of Odoo's own pipeline, not a model of ours, so what is tested is that
the set-up is there, that it is there once, and that it stays the client's to
change afterwards.

On 24 December 2026 the client's pipeline still read New, Qualified,
Proposition, Won, and the stages were then set by hand on that database. That
is why finding a stage by its name comes first: these tests fail against a
set-up that only ever creates.
"""

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.unit_enquiry import LEASING_STAGES
from ..models.unit_enquiry import LEASING_STAGES_SET_UP

NAMES = [name for name, _standard, _wins in LEASING_STAGES]


@tagged("post_install", "-at_install")
class TestLeasingStages(TransactionCase):
    def _pipeline(self):
        """The leasing stages as the pipeline shows them, left to right."""
        return self.env["crm.stage"].search([("name", "in", NAMES)])

    def _set_up_again(self):
        self.env["ir.config_parameter"].sudo().set_bool(LEASING_STAGES_SET_UP, False)
        self.env["crm.stage"]._c2p_set_up_leasing_stages()

    def test_the_pipeline_has_the_eleven_stages_in_the_brd_s_order(self):
        self.assertEqual(len(NAMES), 11)
        self.assertEqual(self._pipeline().mapped("name"), NAMES)

    def test_only_moving_in_wins_the_enquiry(self):
        self.assertEqual(self._pipeline().filtered("is_won").mapped("name"), ["Moved In"])

    def test_odoo_s_own_stages_became_ours_and_were_not_left_beside_them(self):
        """A pipeline with both New and Enquiry in it has two first columns."""
        for name, standard, _wins in LEASING_STAGES:
            shipped = standard and self.env.ref(standard, raise_if_not_found=False)
            if shipped:
                with self.subTest(stage=name):
                    self.assertEqual(shipped.name, name)

    def test_setting_up_where_the_stages_already_exist_adds_none(self):
        """The client's database, where they were set by hand first."""
        before = self.env["crm.stage"].search([])
        self._set_up_again()
        self.assertEqual(self.env["crm.stage"].search([]), before)
        self.assertEqual(self._pipeline().mapped("name"), NAMES)

    def test_a_stage_that_is_missing_is_made_in_its_place(self):
        self.env["crm.stage"].search([("name", "=", "Viewed")]).unlink()
        self._set_up_again()
        self.assertEqual(self._pipeline().mapped("name"), NAMES)

    def test_a_stage_the_client_removed_is_not_put_back_by_an_upgrade(self):
        """Once set up, the pipeline is theirs. An upgrade runs this again."""
        self.env["crm.stage"].search([("name", "=", "Viewed")]).unlink()
        self.env["crm.stage"]._c2p_set_up_leasing_stages()
        self.assertNotIn("Viewed", self.env["crm.stage"].search([]).mapped("name"))

    def test_a_stage_the_client_renamed_keeps_its_new_name(self):
        self.env["crm.stage"].search([("name", "=", "Contacted")]).name = "Spoken To"
        self.env["crm.stage"]._c2p_set_up_leasing_stages()
        names = self.env["crm.stage"].search([]).mapped("name")
        self.assertIn("Spoken To", names)
        self.assertNotIn("Contacted", names)
