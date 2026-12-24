"""The Odoo 20 gate in validate_manifests.py reports each thing it exists for.

Each case here is something a real Odoo 20 refused or silently ignored, during
the 19 -> 20 port on 2026-12-20 or since. A gate that passes a clean tree proves
nothing about whether it would catch a dirty one, so every pattern is fed the
line that actually broke.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("validate_manifests", REPO / "tools" / "validate_manifests.py")
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)


class TestPythonTraps(unittest.TestCase):
    def errors_for(self, source, relative="models/thing.py"):
        with tempfile.TemporaryDirectory() as tmp:
            addon = Path(tmp) / "an_addon"
            target = addon / relative
            target.parent.mkdir(parents=True)
            target.write_text(source, encoding="utf-8")
            errors = []
            validate.check_v20_python(addon, errors)
            return errors

    def test_a_clean_file_reports_nothing(self):
        self.assertEqual(self.errors_for('bank = fields.Many2one("res.partner")\n'), [])

    def test_each_removed_name_is_reported(self):
        cases = {
            'fields.Many2one("res.bank")': "res.partner.bank",
            'self.env["ir.rule"]': "ir.access",
            'self.env["ir.model.access"]': "ir.access",
            '{"acc_number": "AE07"}': "account_number",
            '{"name": "Firm", "is_company": True}': "Tax ID",
            'self.env["ir.config_parameter"].sudo().get_param("a.key")': "get_bool",
            'self.env["ir.config_parameter"].sudo().set_param("a.key", "1")': "get_bool",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                errors = self.errors_for(f"x = 1\n{line}\n")
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(expected, errors[0])
                self.assertIn("thing.py:2:", errors[0], "the line number is how anyone finds it")

    def test_reading_is_company_is_not_writing_it(self):
        """Only a dict key is refused. Reading the field is still how a
        default is proposed, and banning the name outright would ban that."""
        self.assertEqual(self.errors_for("kind = bool(rec.tenant_id.is_company)\n"), [])
        self.assertEqual(self.errors_for('partner.filtered("is_company")\n'), [])

    def test_a_migration_script_may_name_the_old_schema(self):
        self.assertEqual(self.errors_for('cr.execute("res.bank")\n', "migrations/20.0.1.0.0/pre-migrate.py"), [])

    def test_the_old_access_file_is_reported_by_its_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            addon = Path(tmp) / "an_addon"
            (addon / "security").mkdir(parents=True)
            (addon / "security" / "ir.model.access.csv").write_text("id\n", encoding="utf-8")
            errors = []
            validate.check_v20_python(addon, errors)
            self.assertEqual(len(errors), 1)
            self.assertIn("ir.access.csv", errors[0])


class TestXmlTraps(unittest.TestCase):
    def errors_for(self, model):
        tree = ElementTree.ElementTree(
            ElementTree.fromstring(f'<odoo><record id="r" model="{model}"><field name="name">x</field></record></odoo>')
        )
        errors = []
        validate.check_removed_v20_models(Path("security.xml"), tree, errors)
        return errors

    def test_a_record_rule_is_reported(self):
        errors = self.errors_for("ir.rule")
        self.assertEqual(len(errors), 1)
        self.assertIn("ir.access", errors[0])

    def test_the_replacement_is_not_reported(self):
        self.assertEqual(self.errors_for("ir.access"), [])


if __name__ == "__main__":
    unittest.main()
