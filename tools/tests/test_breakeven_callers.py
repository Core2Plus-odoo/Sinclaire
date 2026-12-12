"""The break-even gate catches the copies it was written for.

`check_breakeven_callers.py` exists because a fourth copy of the break-even
arithmetic survived the refactor that removed the first three, in the module
the CEO reads. These tests are written against that copy and against the
pre-fix cost sums, so the gate is known to fail on the behaviour it bans
rather than merely passing on today's tree. A test written against a bug that
cannot reproduce the bug makes the bug permanent, which has happened here.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from check_breakeven_callers import check_source


class TheGateCatchesAHandWrittenBreakeven(unittest.TestCase):
    def test_the_exact_line_that_survived_in_the_ceo_dashboard(self):
        """`rec.breakeven_occupancy = (cost / potential * 100.0) if potential else 0.0`.

        Verbatim from c2p_ceo_command_center/models/dashboard.py at 90de190.
        """
        source = (
            "class D:\n"
            "    def _compute_underwriting(self):\n"
            "        for rec in self:\n"
            "            rec.breakeven_occupancy = (cost / potential * 100.0) if potential else 0.0\n"
        )
        problems = check_source(source, "dashboard.py")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("breakeven_occupancy", problems[0])

    def test_a_plain_division_is_caught_too(self):
        source = "class D:\n    def f(self):\n        rec.breakeven_occupancy = cost / potential * 100.0\n"
        self.assertEqual(len(check_source(source, "x.py")), 1)

    def test_calling_the_shared_function_passes(self):
        source = "class D:\n    def f(self):\n        rec.breakeven_occupancy = breakeven_occupancy(cost, potential)\n"
        self.assertEqual(check_source(source, "x.py"), [])

    def test_a_qualified_call_to_the_shared_function_passes(self):
        source = (
            "class D:\n    def f(self):\n        rec.breakeven_occupancy = oc.breakeven_occupancy(cost, potential)\n"
        )
        self.assertEqual(check_source(source, "x.py"), [])

    def test_switching_the_field_off_passes(self):
        """`c2p.building` reports zero outside Head Lease, deliberately.

        Under Owner Management the landlord keeps the tenancy income, so there
        is no spread to measure and computing one would report the landlord's
        money as ours.
        """
        for literal in ("0.0", "0", "False"):
            with self.subTest(literal=literal):
                source = f"class D:\n    def f(self):\n        rec.breakeven_occupancy = {literal}\n"
                self.assertEqual(check_source(source, "x.py"), [])

    def test_reading_the_field_is_not_an_assignment(self):
        """Comparing or summing the field must not trip the gate."""
        source = (
            "class D:\n"
            "    def f(self):\n"
            "        worst = max(r.breakeven_occupancy for r in self)\n"
            "        if rec.breakeven_occupancy > 90.0:\n"
            "            pass\n"
        )
        self.assertEqual(check_source(source, "x.py"), [])


class TheGateCatchesThePreFixCostSum(unittest.TestCase):
    def test_the_head_lease_sum_as_it_stood(self):
        """Verbatim from c2p_property_lease/models/head_lease.py at 90de190."""
        source = (
            "class H:\n"
            "    def _compute_margin(self):\n"
            "        for rec in self:\n"
            "            cost = (rec.annual_amount or 0.0) + (rec.building_id.annual_operating_cost or 0.0)\n"
        )
        problems = check_source(source, "head_lease.py")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("annualised_cost", problems[0])

    def test_the_building_sum_as_it_stood(self):
        """Verbatim from c2p_property_lease/models/building.py at 90de190."""
        source = "class B:\n    def f(self):\n        total_cost = lease.annual_amount + rec.annual_operating_cost\n"
        self.assertEqual(len(check_source(source, "building.py")), 1)

    def test_the_order_of_the_two_terms_does_not_matter(self):
        source = "class B:\n    def f(self):\n        c = rec.annual_operating_cost + lease.annual_amount\n"
        self.assertEqual(len(check_source(source, "x.py")), 1)

    def test_the_amortised_sum_passes(self):
        source = "class B:\n    def f(self):\n        total = lease.annualised_cost + rec.annual_operating_cost\n"
        self.assertEqual(check_source(source, "x.py"), [])

    def test_the_nominal_amount_on_its_own_is_still_allowed(self):
        """`annual_amount` is a real field with real uses.

        The importer writes it, the activation gate checks it is positive and
        the instalment amount divides it. Only adding it to the operating cost
        is the pre-fix total, so only that is banned.
        """
        source = (
            "class H:\n"
            "    def f(self):\n"
            "        rec.instalment_amount = rec.annual_amount / n\n"
            "        ok = rec.annual_amount > 0\n"
            "        rec.annualised_cost = grace_amortised_annual_cost(rec.annual_amount, m, g)\n"
        )
        self.assertEqual(check_source(source, "x.py"), [])


class TheGateRunsOverTheRepository(unittest.TestCase):
    def test_the_tree_is_clean(self):
        """Belt and braces: the shipped tree passes its own gate."""
        from check_breakeven_callers import python_files

        problems = []
        for path in python_files():
            problems.extend(check_source(path.read_text(encoding="utf-8"), path.name))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
