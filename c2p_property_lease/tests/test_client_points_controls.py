"""NS-047: controls and fields from the client's written points of 2 Jan 2027.

Leasing 6 (a tenancy may not outlast the management contract), Leasing 8 (the
utilities officer is told when Ejari is issued), Leasing 12 (a renewal reminder
at 100 days), Business Development 1, 2 and 8 (parking count, area typed in
square metres, the apartment's view).
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from ..models.lease import RENEWAL_ALERT_DAYS
from ..models.operating_cost import SQM_PER_SQFT
from .common import building_vals
from .common import complete_tenant_file

UTILITIES_ACTIVITY = "c2p_property_lease.mail_activity_utilities_registration"


@tagged("post_install", "-at_install")
class TestClientPointsControls(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.officer = new_test_user(
            cls.env, login="utilities_officer", name="Utilities Officer", groups="base.group_user"
        )
        cls.owner = cls.env["res.partner"].create({"name": "Points Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Points Tenant"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "PTS", owner_id=cls.owner.id))
        cls.unit = cls.env["c2p.unit"].create(
            {
                "name": "1",
                "building_id": cls.building.id,
                "unit_type": "studio",
                "floor": "1",
                "area_sqft": 500.0,
                "market_rent": 90000.0,
                "dewa_no": "2700001",
            }
        )
        cls.unit.sudo().action_release()
        cls.today = fields.Date.context_today(cls.env.user)

    def _lease(self, **kw):
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": self.unit.id,
            "date_start": self.today,
            "date_end": self.today + timedelta(days=364),
            "annual_rent": 90000.0,
            "cheque_count": "4",
        }
        vals.update(kw)
        return self.env["c2p.lease"].create(vals)

    # ------------------------------------------------------------ Leasing 6
    def test_a_tenancy_may_not_end_after_the_management_contract(self):
        self.building.management_end_date = self.today + timedelta(days=200)
        with self.assertRaises(ValidationError):
            self._lease()

    def test_a_tenancy_ending_on_the_contracts_last_day_is_allowed(self):
        self.building.management_end_date = self.today + timedelta(days=364)
        self.assertTrue(self._lease())

    def test_extending_a_tenancy_past_the_contract_is_refused(self):
        self.building.management_end_date = self.today + timedelta(days=364)
        lease = self._lease()
        with self.assertRaises(ValidationError):
            lease.date_end = self.today + timedelta(days=400)

    def test_a_building_with_no_contract_end_is_not_checked(self):
        self.building.management_end_date = False
        self.assertTrue(self._lease())

    # ------------------------------------------------------------ Leasing 8
    def _utilities_todos(self, lease):
        kind = self.env.ref(UTILITIES_ACTIVITY)
        return lease.activity_ids.filtered(lambda a: a.activity_type_id == kind)

    def test_entering_the_ejari_number_tells_the_utilities_officer(self):
        self.env.company.c2p_utilities_officer_id = self.officer
        lease = self._lease()
        lease._activate_as_loaded()
        self.assertFalse(self._utilities_todos(lease))
        lease.ejari_no = "EJ-0001"
        todos = self._utilities_todos(lease)
        self.assertEqual(len(todos), 1)
        self.assertEqual(todos.user_id, self.officer)
        lease.ejari_no = "EJ-0002"
        self.assertEqual(len(self._utilities_todos(lease)), 1, "a corrected number does not stack a second")

    def test_no_utilities_officer_means_no_todo(self):
        self.env.company.c2p_utilities_officer_id = False
        lease = self._lease()
        lease._activate_as_loaded()
        lease.ejari_no = "EJ-0003"
        self.assertFalse(self._utilities_todos(lease))

    def test_handing_over_the_keys_closes_the_utilities_todo(self):
        """The pair of the schedule (NS-028): a to-do that code opens, code closes."""
        self.env.company.c2p_utilities_officer_id = self.officer
        lease = self._lease()
        lease._activate_as_loaded()
        lease.ejari_no = "EJ-0004"
        self.assertTrue(self._utilities_todos(lease))
        complete_tenant_file(lease, "tenant_move_in")
        lease.action_hand_over_keys()
        self.assertFalse(self._utilities_todos(lease))

    # ----------------------------------------------------------- Leasing 12
    def test_the_first_renewal_reminder_is_at_100_days(self):
        self.assertEqual(max(RENEWAL_ALERT_DAYS), 100)
        lease = self._lease(date_start=self.today - timedelta(days=264), date_end=self.today + timedelta(days=100))
        lease._activate_as_loaded()
        self.env["c2p.lease"]._cron_lease_expiry_alerts()
        self.assertIn("Lease expires in 100 days", lease.activity_ids.mapped("summary"))

    # ------------------------------------------------- Business Development
    def test_area_typed_in_square_metres_fills_square_feet(self):
        opp = self.env["c2p.property.opportunity"].create({"name": "Points Tower", "parking_spaces": 12})
        self.assertEqual(opp.parking_spaces, 12)
        line = self.env["c2p.property.opportunity.unit"].create(
            {"opportunity_id": opp.id, "name": "101", "unit_type": "1br", "area_sqm": 100.0, "view_facing": "front"}
        )
        self.assertAlmostEqual(line.area_sqft, 100.0 / SQM_PER_SQFT, 2)
        self.assertAlmostEqual(line.area_sqm, 100.0, 2)
        self.assertEqual(line._unit_values(self.building)["view_facing"], "front")
