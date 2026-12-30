"""NS-030: a clear message when a lead's plot already belongs to a building.

The building code is UNIQUE (code, company_id) and is derived from the plot
number. Converting a second lead for a plot that is already a building raised
the raw constraint message - "The building code must be unique" - at the foot
of a long verify-and-create, naming nothing. A reviewer hit it on a live
demo: the same plot entered on two leads, one already a handed-over building.

The test that names the defect asserts the refusal names the building and the
code and comes *before* any record is created; it does not pass against the old
behaviour, which raised a bare uniqueness error. One test holds the derivation
to a single place - the create's code is exactly `_building_code()` - so the
check and the create cannot drift apart.
"""

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_bdm_workflow import BdmWorkflowCase


@tagged("post_install", "-at_install")
class TestABuildingCodeIsNotCreatedTwice(BdmWorkflowCase):
    def _ready_to_convert(self, **kw):
        """A lead carried to With Admin with its documents verified - one step
        short of the building being created, so the convert is the act tested.
        """
        from .common import collect_documents
        from .common import verify_documents

        opp = self._with_management(**kw)
        opp.with_user(self.ceo).action_approve()
        opp.action_record_offer_sent()
        opp.action_record_acceptance()
        collect_documents(self.env, opp, self.bd)
        opp.action_hand_to_admin()
        verify_documents(opp, self.admin)
        return opp

    def test_the_code_a_building_is_given_is_the_one_the_derivation_returns(self):
        """One source for the code: the create reads `_building_code()`, so the
        duplicate check (which reads the same) cannot disagree with it."""
        opp = self._ready_to_convert(plot_no="PEARL-9")
        self.assertEqual(opp._building_code(), "PEARL-9")
        opp.with_user(self.ceo).action_convert()
        self.assertTrue(opp.building_id)
        self.assertEqual(opp.building_id.code, opp._building_code())

    def test_a_second_lead_for_a_taken_plot_is_refused_by_the_building_it_clashes_with(self):
        """The defect. Against the old code this raised a bare 'must be unique';
        here it names the building and the code, and before anything is made."""
        first = self._ready_to_convert(plot_no="PLOT-77", name="Corner Tower")
        first.with_user(self.ceo).action_convert()
        building = first.building_id
        self.assertTrue(building)

        second = self._ready_to_convert(plot_no="PLOT-77", name="Corner Tower")
        buildings_before = self.env["c2p.building"].search_count([])
        with self.assertRaises(UserError) as caught:
            second.with_user(self.ceo).action_convert()
        message = str(caught.exception)
        self.assertIn(building.name, message)
        self.assertIn("PLOT-77", message)
        self.assertFalse(second.building_id, "the second lead was converted despite the clash")
        self.assertEqual(
            self.env["c2p.building"].search_count([]),
            buildings_before,
            "a building was created before the clash was caught",
        )

    def test_two_different_plots_that_share_the_first_eight_characters_still_clash(self):
        """The code is the first eight characters of the plot, so two plots that
        differ only after the eighth are the same code. The reviewer's case was
        an exact duplicate; this is the quieter one the same check also catches,
        and the message tells the user to give the second a plot of its own."""
        first = self._ready_to_convert(plot_no="TOWER-100-A")
        first.with_user(self.ceo).action_convert()
        self.assertTrue(first.building_id)

        second = self._ready_to_convert(plot_no="TOWER-100-B")
        self.assertEqual(first._building_code(), second._building_code())
        with self.assertRaises(UserError) as caught:
            second.with_user(self.ceo).action_convert()
        self.assertIn(first.building_id.name, str(caught.exception))
        self.assertFalse(second.building_id)
