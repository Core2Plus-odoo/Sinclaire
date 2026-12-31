"""NS-037: activating a tenancy notifies the Ejari officer to register it.

The client asked that activating a tenancy leave the person who registers it on
Ejari a to-do to enter the Ejari number. The officer is a company setting - a
name does not belong in code - and the to-do is the same shape as the tenancy
approval and the acquisition hand-offs: a type of its own, scheduled on
activation, closed when the number is in.

`test_entering_the_ejari_number_closes_the_todo` is the pair of the schedule:
without it the officer's list fills with tenancies already registered, the
failure the acquisition hand-offs hit (NS-028).

Runs in CI only.
"""

from datetime import timedelta

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

from .common import building_vals

EJARI_ACTIVITY = "c2p_property_lease.mail_activity_ejari_registration"


@tagged("post_install", "-at_install")
class TestEjariNotificationOnActivation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.officer = new_test_user(cls.env, login="ejari_officer", name="Ejari Officer", groups="base.group_user")
        cls.owner = cls.env["res.partner"].create({"name": "Ejari Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Ejari Tenant"})
        cls.building = cls.env["c2p.building"].create(building_vals(cls.env, "EJR", owner_id=cls.owner.id))
        cls.unit = cls.env["c2p.unit"].create(
            {
                "name": "1",
                "building_id": cls.building.id,
                "unit_type": "studio",
                "floor": "1",
                "area_sqft": 500.0,
                "market_rent": 90000.0,
                "dewa_no": "2500007",
            }
        )
        cls.unit.sudo().action_release()

    def _lease(self, **kw):
        today = fields.Date.context_today(self.env.user)
        vals = {
            "tenant_id": self.tenant.id,
            "unit_id": self.unit.id,
            "date_start": today,
            "date_end": today + timedelta(days=364),
            "annual_rent": 90000.0,
            "cheque_count": "4",
        }
        vals.update(kw)
        return self.env["c2p.lease"].create(vals)

    def _set_officer(self, officer):
        self.env.company.c2p_ejari_officer_id = officer.id if officer else False

    def _ejari_todos(self, lease):
        ejari_type = self.env.ref(EJARI_ACTIVITY)
        return lease.activity_ids.filtered(lambda a: a.activity_type_id == ejari_type)

    def test_activation_leaves_the_officer_a_todo_to_register_ejari(self):
        self._set_officer(self.officer)
        lease = self._lease()
        lease._activate_as_loaded()
        todos = self._ejari_todos(lease)
        self.assertEqual(len(todos), 1)
        self.assertEqual(todos.user_id, self.officer)

    def test_entering_the_ejari_number_closes_the_todo(self):
        self._set_officer(self.officer)
        lease = self._lease()
        lease._activate_as_loaded()
        self.assertTrue(self._ejari_todos(lease))
        lease.ejari_no = "EJARI-123456"
        self.assertFalse(self._ejari_todos(lease), "the number is in, so the to-do is done")

    def test_no_todo_when_the_company_has_no_ejari_officer(self):
        """The default, and the guard on every other test in the suite that
        activates a tenancy: with no officer set nothing is scheduled, so the
        788-test suite is unchanged."""
        self._set_officer(False)
        lease = self._lease()
        lease._activate_as_loaded()
        self.assertFalse(self._ejari_todos(lease))

    def test_a_tenancy_already_registered_gets_no_todo(self):
        """A tenancy activated with its Ejari number already in - a migrated,
        already-registered one - needs no registration to-do."""
        self._set_officer(self.officer)
        lease = self._lease(ejari_no="EJARI-OLD-9")
        lease._activate_as_loaded()
        self.assertFalse(self._ejari_todos(lease))

    def test_a_second_activation_does_not_stack_a_second_todo(self):
        """Scheduling is idempotent: a re-run or a second pass through the write
        leaves one to-do, not a growing pile."""
        self._set_officer(self.officer)
        lease = self._lease()
        lease._activate_as_loaded()
        lease._schedule_ejari_registration()
        self.assertEqual(len(self._ejari_todos(lease)), 1)
