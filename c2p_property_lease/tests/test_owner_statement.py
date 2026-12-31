"""NS-034: the owner statement for an Owner Management building.

Rent administered for the owner, less the operating cost run on the building and
C2P's management fee, is what is remitted. The fee and the net derive from the
one rent number the unit stats already carry (`managed_rent`), so a second rent
total cannot drift from the first. Confined to Owner Management: under a head
lease the tenant rent is this company's income, and both figures stay zero.

Invented round numbers. BRD §9.2.4 and hard rule 4 keep the source workbooks out
of this public repository; the arithmetic is the client's, the numbers are not.

Runs in CI only.
"""

from datetime import timedelta

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestTheOwnerStatement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = cls.env["res.partner"].create({"name": "Statement Landlord"})
        cls.tenant = cls.env["res.partner"].create({"name": "Statement Tenant"})
        cls.plan = cls.env["account.analytic.plan"].create({"name": "Statement Properties"})

    _seq = 0

    def _owner_managed_building(self, **kw):
        type(self)._seq += 1
        vals = {
            "name": f"Statement Tower {self._seq}",
            "code": f"ST{self._seq:02d}",
            "owner_id": self.owner.id,
            "operating_model": "owner_management",
            "plot_no": f"STP{self._seq:04d}",
            "municipality_no": f"STM{self._seq:04d}",
            "analytic_account_id": self.env["account.analytic.account"]
            .create({"name": f"ST {self._seq}", "plan_id": self.plan.id})
            .id,
        }
        vals.update(kw)
        return self.env["c2p.building"].create(vals)

    def _let_unit(self, building, rent):
        """A unit with a running tenancy, so the building reports managed rent.
        `_activate_as_loaded` is the data-load path - the same one
        test_operating_cost.py uses - so the test is about the statement, not
        about registering four cheques."""
        unit = self.env["c2p.unit"].create(
            {
                "name": f"ST-{self._seq:03d}",
                "building_id": building.id,
                "unit_type": "1br",
                "floor": "1",
                "area_sqft": 800.0,
                "market_rent": rent,
                "dewa_no": "2500009",
            }
        )
        unit.sudo().action_release()
        today = fields.Date.context_today(self.env.user)
        lease = self.env["c2p.lease"].create(
            {
                "tenant_id": self.tenant.id,
                "unit_id": unit.id,
                "date_start": today,
                "date_end": today + timedelta(days=364),
                "annual_rent": rent,
                "cheque_count": "4",
            }
        )
        lease._activate_as_loaded()
        building.invalidate_recordset()
        return unit

    def _cost(self, building, amount):
        self.env["c2p.operating.cost.line"].create(
            {"category": "dewa", "annual_amount": amount, "building_id": building.id}
        )
        building.invalidate_recordset()

    def test_the_fee_and_net_follow_from_the_rent_administered(self):
        """1,000,000 of rent for the owner, 100,000 to run the building, a 5%
        fee: the fee is 50,000 and the owner is remitted 850,000."""
        b = self._owner_managed_building(management_fee_pct=5.0)
        self._let_unit(b, 1_000_000.0)
        self._cost(b, 100_000.0)
        self.assertAlmostEqual(b.managed_rent, 1_000_000.0, places=2)
        self.assertAlmostEqual(b.management_fee, 50_000.0, places=2)
        self.assertAlmostEqual(b.net_to_owner, 850_000.0, places=2)

    def test_the_net_is_rent_less_cost_less_fee_and_nothing_else(self):
        """The property, not one worked example: whatever the figures, the net
        is exactly the three parts the statement shows."""
        b = self._owner_managed_building(management_fee_pct=8.0)
        self._let_unit(b, 1_250_000.0)
        self._cost(b, 240_000.0)
        self.assertAlmostEqual(b.net_to_owner, b.managed_rent - b.annual_operating_cost - b.management_fee, places=2)

    def test_a_head_lease_building_reports_no_owner_remittance(self):
        """Under a head lease the tenant rent is this company's income, so there
        is no net to remit to the owner - both figures stay zero even with a fee
        percentage set and running costs on the building."""
        b = self._owner_managed_building(operating_model="head_lease", management_fee_pct=5.0)
        self._cost(b, 100_000.0)
        self.assertEqual(b.management_fee, 0.0)
        self.assertEqual(b.net_to_owner, 0.0)

    def test_the_statement_prints_the_net_to_owner(self):
        """The report shows a value only the computation produces - 850,000, the
        net - not just the headings, which would pass on a page of blanks."""
        b = self._owner_managed_building(management_fee_pct=5.0)
        self._let_unit(b, 1_000_000.0)
        self._cost(b, 100_000.0)
        html = self.env["ir.actions.report"]._render_qweb_html(f"{MODULE}.report_owner_statement", b.ids)[0]
        text = html.decode() if isinstance(html, bytes) else str(html)
        self.assertIn("850,000", text)
