"""NS-013 - the costing is open to Business Development until the hand-off.

Decided on 23 December 2026 (OD-30): Business Development enters the lease
cost and the running costs from the lead, and Finance confirms. Before this
the lease cost was read-only on the screen until With Finance - with nothing
behind the screen - and cost lines were Finance's alone.

What is opened and what is still refused are tested together, because a
permission widened without its edge is the defect this file exists to catch.
The numbers are invented.
"""

from odoo.exceptions import AccessError
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools.safe_eval import safe_eval

from ..models.property_opportunity import BEFORE_FINANCE_STATES
from ..models.property_opportunity import COSTING_OPEN_STATES
from .test_bdm_workflow import BdmWorkflowCase

COST_LINE = "c2p.operating.cost.line"


@tagged("post_install", "-at_install")
class TestCostingBeforeFinance(BdmWorkflowCase):
    def _with_finance(self):
        opp = self._detailed()
        opp.with_user(self.bd).action_send_to_finance()
        return opp

    def test_business_development_costs_a_lead(self):
        opp = self._lead().with_user(self.bd)
        opp.write({"proposed_annual_cost": 300_000.0})
        opp.action_list_every_cost_line()
        opp.operating_cost_ids.filtered(lambda line: line.category == "dewa").annual_amount = 24_000.0
        line = (
            self.env[COST_LINE]
            .with_user(self.bd)
            .create({"category": "other", "annual_amount": 1.0, "opportunity_id": opp.id})
        )
        line.unlink()
        self.assertEqual(opp.annual_total_cost, 324_000.0)

    def test_finance_still_confirms_it(self):
        """Entering a figure is not costing the building. The step that says
        it has been costed is Finance's, as it was."""
        opp = self._with_finance()
        opp.sudo().proposed_annual_cost = 300_000.0
        with self.assertRaises(UserError):
            opp.with_user(self.bd).action_return_costing()
        opp.with_user(self.finance).action_return_costing()
        self.assertEqual((opp.state, opp.costed_by_id), ("costed", self.finance))

    def test_once_with_finance_the_lease_cost_is_finances(self):
        opp = self._with_finance()
        with self.assertRaises(UserError):
            opp.with_user(self.bd).write({"proposed_annual_cost": 1.0})
        opp.with_user(self.finance).write({"proposed_annual_cost": 310_000.0})
        self.assertEqual(opp.proposed_annual_cost, 310_000.0)

    def test_once_with_finance_the_cost_lines_are_finances(self):
        opp = self._detailed()
        line = (
            self.env[COST_LINE]
            .with_user(self.bd)
            .create({"category": "dewa", "annual_amount": 24_000.0, "opportunity_id": opp.id})
        )
        opp.with_user(self.bd).action_send_to_finance()
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            line.with_user(self.bd).annual_amount = 1.0
        with self.assertRaises(AccessError):
            line.with_user(self.bd).unlink()
        with self.assertRaises(AccessError):
            self.env[COST_LINE].with_user(self.bd).create(
                {"category": "cleaning", "annual_amount": 1.0, "opportunity_id": opp.id}
            )
        line.with_user(self.finance).annual_amount = 26_000.0
        self.assertEqual(opp.annual_operating_cost, 26_000.0)

    def test_a_buildings_running_costs_are_not_opened_by_this(self):
        """The model holds a building's costs too. The access row is written
        against the acquisition's state, so it reaches none of them."""
        opp = self._in_handover()
        building = opp.building_id
        self.assertTrue(building)
        with self.assertRaises(AccessError):
            self.env[COST_LINE].with_user(self.bd).create(
                {"category": "dewa", "annual_amount": 1.0, "building_id": building.id}
            )

    def test_the_access_row_and_the_code_name_the_same_states(self):
        """Two structures that must agree: the states in security/ir.access.csv
        and the constant the lease-cost rule reads."""
        access = self.env.ref("c2p_property_lease.access_operating_cost_bd")
        ((field, operator, states),) = safe_eval(access.domain)
        self.assertEqual((field, operator), ("opportunity_id.state", "in"))
        self.assertEqual(tuple(states), BEFORE_FINANCE_STATES)
        self.assertEqual((*BEFORE_FINANCE_STATES, "with_finance", "costed"), COSTING_OPEN_STATES)
