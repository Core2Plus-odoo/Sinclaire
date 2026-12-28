from odoo.exceptions import AccessError
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tests.common import new_test_user

MODULE = "c2p_property_lease"


@tagged("post_install", "-at_install")
class TestSamplePortfolio(TransactionCase):
    """The loader runs against real databases, where a second click must not
    double the portfolio."""

    def test_loading_twice_adds_nothing(self):
        Portfolio = self.env["c2p.sample.portfolio"]
        # Accounting is skipped: this asserts the structural records, and
        # cheques need a bank journal that a bare test database may not have.
        Portfolio.load(with_accounting=False)
        again = Portfolio.load(with_accounting=False)
        self.assertEqual(again["buildings"], 0)
        self.assertEqual(again["units"], 0)
        self.assertEqual(
            again["leases"],
            0,
            "a re-run created leases: the vacancy decision is not stable across runs",
        )

    def test_vacancy_decision_is_independent_of_call_order(self):
        """Regression: vacancy used to be drawn from a shared RNG stream, so on
        a re-run - where existing units skip their attribute draws - the stream
        shifted and different units came out vacant."""
        Portfolio = self.env["c2p.sample.portfolio"]
        first = [Portfolio._rng("vacancy", f"MKH-10{i}").random() for i in range(1, 5)]
        # Draw unrelated streams in between; the vacancy values must not move.
        for i in range(1, 5):
            Portfolio._rng("unit", f"MKH-10{i}").random()
        second = [Portfolio._rng("vacancy", f"MKH-10{i}").random() for i in range(1, 5)]
        self.assertEqual(first, second)

    def test_loader_populates_an_empty_database(self):
        Portfolio = self.env["c2p.sample.portfolio"]
        Portfolio.load(with_accounting=False)
        self.assertTrue(self.env["c2p.building"].search_count([]))
        self.assertTrue(self.env["c2p.unit"].search_count([]))
        self.assertTrue(self.env["c2p.lease"].search_count([("state", "=", "active")]))

    def test_wizard_reports_what_it_created(self):
        wizard = self.env["c2p.sample.loader"].create({"with_accounting": False})
        wizard.action_load()
        self.assertTrue(wizard.result)
        self.assertIn("Buildings", wizard.result)

    def test_every_counter_is_declared(self):
        """Regression: the summary used a hand-written key tuple, and adding a
        counter without updating it blew up mid-load with a KeyError."""
        import re
        from pathlib import Path

        from odoo.addons.c2p_property_lease.models import sample_portfolio

        src = Path(sample_portfolio.__file__).read_text()
        used = set(re.findall(r'created\["(\w+)"\]', src))
        self.assertFalse(
            used - set(sample_portfolio.COUNTERS),
            "a counter is incremented but missing from COUNTERS",
        )

    def test_summary_reports_every_counter_even_when_nothing_is_created(self):
        Portfolio = self.env["c2p.sample.portfolio"]
        Portfolio.load(with_accounting=False)
        again = Portfolio.load(with_accounting=False)
        for counter in ("buildings", "units", "leases", "head_leases"):
            self.assertIn(counter, again)
            self.assertEqual(again[counter], 0)


@tagged("post_install", "-at_install")
class TestOnlyTheAdministratorLoadsIt(TransactionCase):
    """Sample records in a database that holds real ones cannot be told from
    them afterwards (NS-028).

    On 28 December 2026 the production database offered Load Sample Portfolio
    to every Leasing Manager, under Configuration: a hundred sample units with
    tenants, cheques and posted invoices, one click from the people about to
    enter real ones. The first and third tests fail against main at 77dd86e.
    The second passes on both, and is here so that the first cannot pass on a
    loader nobody can use.
    """

    # What a Leasing Manager holds on the production database: the role, and
    # Analytic Accounting, which Odoo gives every user once it is switched on.
    # With both, the loader's own records are theirs to create, so before the
    # rule nothing stood between them and the sample portfolio.
    AS_ON_PRODUCTION = f"{MODULE}.group_property_manager,analytic.group_analytic_accounting"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env, login="c2p_sample_lm", groups=cls.AS_ON_PRODUCTION, name="Sample Leasing Manager"
        )
        cls.administrator = new_test_user(
            cls.env,
            login="c2p_sample_admin",
            groups=f"base.group_system,{cls.AS_ON_PRODUCTION}",
            name="Sample Administrator",
        )

    def test_a_leasing_manager_is_refused_and_nothing_is_loaded(self):
        """Asked of the loader itself, not of the menu: a model method is
        called without one. A Leasing Manager may create a building and its
        analytic account, so the refusal is the rule's and nothing else's:
        on main at 77dd86e nothing refuses this user."""
        Building = self.env["c2p.building"]
        for model in ("c2p.building", "account.analytic.account"):
            self.assertTrue(self.env[model].with_user(self.manager).has_access("create"), model)
        before = Building.search_count([])
        with self.assertRaisesRegex(UserError, "Administrator"):
            self.env["c2p.sample.portfolio"].with_user(self.manager).load(with_accounting=False)
        self.assertEqual(Building.search_count([]), before)

    def test_the_administrator_loads_it(self):
        """Not by what it reports as created: a database made with demo data
        holds the portfolio already, and loading it again adds nothing."""
        from odoo.addons.c2p_property_lease.models.sample_portfolio import BUILDINGS

        self.env["c2p.sample.portfolio"].with_user(self.administrator).load(with_accounting=False)
        codes = [code for code, *_rest in BUILDINGS]
        self.assertEqual(self.env["c2p.building"].search_count([("code", "in", codes)]), len(codes))

    def test_the_menu_and_the_window_are_the_administrators_too(self):
        """So that nobody is shown a button that refuses. `groups` on a menu
        only ever adds, so the group the menu had is checked as gone and not
        only the new one as present."""
        system = self.env.ref("base.group_system")
        menu = self.env.ref(f"{MODULE}.menu_sample_loader")
        self.assertEqual(menu.group_ids, system)
        Loader = self.env["c2p.sample.loader"]
        with self.assertRaises(AccessError):
            Loader.with_user(self.manager).check_access("create")
        Loader.with_user(self.administrator).check_access("create")
