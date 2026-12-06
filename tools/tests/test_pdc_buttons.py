"""The cheque register's buttons must offer only the moves §3 allows.

`PDC_TRANSITIONS` in `c2p_property_lease/models/account_payment.py` is the
transition table from `docs/status_matrix.md` §3. Each register button's
`invisible` expression is a second copy of part of that table, typed by hand
into XML - two structures that must agree, with nothing asserting it, which is
the defect CLAUDE.md describes.

It had already drifted. When the write guard and the table were lost in the
merge at 70a1948, the buttons were rewritten against the looser actions that
remained: Bounced was offered on a Cleared cheque, and Cleared on one still in
the drawer. Restoring the guard makes those clicks raise; this test makes the
screen stop offering them, and fails the next time a button and the table
disagree.

Runs without Odoo: the table is read from the source with `ast`, and the views
are parsed as XML. That is deliberate - the Odoo suite runs only in CI, and
this class of drift is cheap to catch on every commit.
"""

import ast
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

REPO = Path(__file__).resolve().parents[2]
MODEL = REPO / "c2p_property_lease" / "models" / "account_payment.py"

# Which state each register action moves an instrument to. A button calling an
# action not listed here fails the test, so a new action has to declare its
# target before it can appear on a screen.
ACTION_TARGETS = {
    "action_pdc_receive": "expected_to_held",
    "action_pdc_deposit": "deposited",
    "action_pdc_clear": "cleared",
    "action_pdc_bounce": "bounced",
    "action_pdc_cancel": "cancelled",
}

# action_pdc_receive is Expected → In Hand only. The table also lets Deposited
# return to In Hand (a recalled deposit), which is a different action with a
# reason, so the receive button is checked against that narrower set.
SPECIAL_SOURCES = {"expected_to_held": ("held", {"expected"})}

VISIBLE_WHEN = re.compile(r"^\s*pdc_state not in \(([^)]*)\)\s*$")


def transitions():
    tree = ast.parse(MODEL.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "PDC_TRANSITIONS" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"PDC_TRANSITIONS not found in {MODEL}")


def pdc_states():
    tree = ast.parse(MODEL.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PDC_STATES" for t in node.targets):
            return {key for key, _label in ast.literal_eval(node.value)}
    raise AssertionError(f"PDC_STATES not found in {MODEL}")


def register_buttons():
    """Every <button> in any addon view that calls a cheque state action."""
    for path in sorted(REPO.glob("*/views/*.xml")) + sorted(REPO.glob("*/wizard/*.xml")):
        root = ElementTree.parse(path).getroot()
        for button in root.iter("button"):
            name = button.get("name", "")
            if name.startswith("action_pdc_") or name == "action_link_replacement":
                yield path.relative_to(REPO), button


class TestTheTableIsWellFormed(unittest.TestCase):
    def test_every_transition_names_a_real_state(self):
        states = pdc_states()
        for target, sources in transitions().items():
            self.assertIn(target, states)
            for source in sources:
                self.assertIn(source, states, f"{source} → {target}")

    def test_cleared_is_terminal(self):
        """A reversal after clearing is a new accounting event (§3)."""
        for target, sources in transitions().items():
            self.assertNotIn("cleared", sources, f"cleared → {target} is allowed")

    def test_only_a_presented_cheque_can_clear_or_bounce(self):
        table = transitions()
        self.assertEqual(table["cleared"], ("deposited",))
        self.assertEqual(table["bounced"], ("deposited",))


class TestButtonsFollowTheTable(unittest.TestCase):
    def test_there_are_buttons_to_check(self):
        """Otherwise a renamed views directory would make every other test
        here pass vacuously."""
        self.assertTrue(list(register_buttons()))

    def test_every_button_offers_only_allowed_moves(self):
        table = transitions()
        for path, button in register_buttons():
            name = button.get("name")
            with self.subTest(view=str(path), button=name):
                self.assertIn(name, ACTION_TARGETS, "declare this action's target state in ACTION_TARGETS")
                target = ACTION_TARGETS[name]
                if target in SPECIAL_SOURCES:
                    target, allowed = SPECIAL_SOURCES[target]
                    allowed = allowed & set(table[target])
                else:
                    allowed = set(table[target])
                match = VISIBLE_WHEN.match(button.get("invisible", ""))
                self.assertIsNotNone(
                    match,
                    'write the condition as invisible="pdc_state not in (...)" so the '
                    "states it is shown in can be read and checked",
                )
                shown = set(ast.literal_eval(f"[{match.group(1)}]"))
                self.assertTrue(shown, "a button that is never shown")
                self.assertLessEqual(
                    shown,
                    allowed,
                    f"offered in {sorted(shown - allowed)}, which cannot move to {target}",
                )


if __name__ == "__main__":
    unittest.main()


class TestHoldableStatesStayDerived(unittest.TestCase):
    """BR-187's holdable set is a second structure that must agree with PDC_STATES.

    `HOLDABLE_STATES` names the states a cheque can be postponed from. It sits
    beside the transition table and is the kind of hand-written tuple this
    repository keeps getting wrong: rename a state and the tuple still parses,
    still looks right, and silently stops matching anything.
    """

    @staticmethod
    def holdable():
        tree = ast.parse(MODEL.read_text())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "HOLDABLE_STATES" for t in node.targets
            ):
                return tuple(ast.literal_eval(node.value))
        raise AssertionError(f"HOLDABLE_STATES not found in {MODEL}")

    def test_every_holdable_state_is_a_real_state(self):
        states = pdc_states()
        for state in self.holdable():
            self.assertIn(state, states, f"{state} is not a cheque state")

    def test_a_banked_or_finished_cheque_cannot_be_held(self):
        """Moving the presentation date on one of these would describe
        something that did not happen."""
        for state in ("deposited", "cleared", "bounced", "replaced", "cancelled"):
            self.assertNotIn(state, self.holdable(), f"{state} must not be holdable")
