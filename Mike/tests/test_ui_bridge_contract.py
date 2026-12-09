"""Тесты контракта UI (ui.html/quick.html/overlay.html -> ui.Api) и workspace_bridge."""
import ast
import os
import re
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestUiBridgeContract(unittest.TestCase):
    def test_all_js_api_calls_exist_on_ui_api_class(self):
        tree = ast.parse(open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8").read())
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        python_methods = {
            n.name for n in api_cls.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        html = "\n".join(
            open(os.path.join(MIKE_DIR, fn), encoding="utf-8").read()
            for fn in ("ui.html", "quick.html", "overlay.html")
        )
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", html))
        js_calls.update(re.findall(r"window\.pywebview\.api\.([A-Za-z_]\w*)", html))
        self.assertTrue(js_calls)
        self.assertEqual(js_calls - python_methods, set())

    def test_ui_html_has_no_jarvis_or_mikee_assistant_branding(self):
        html = open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8").read()
        self.assertNotIn("Джарвис", html)
        self.assertNotIn("Jarvis", html)
        self.assertIn("Mike", html)

    def test_workspace_bridge_file_save_and_terminal_require_consent(self):
        with tempfile.TemporaryDirectory() as d:
            denied_save = workspace_bridge.save_project_file(d, "a.py", "x = 1", explicit_consent=False)
            self.assertFalse(denied_save["ok"])

            ok_save = workspace_bridge.save_project_file(d, "a.py", "x = 1\n", explicit_consent=True)
            self.assertTrue(ok_save["ok"])
            read_res = workspace_bridge.read_project_file(d, "a.py")
            self.assertTrue(read_res["ok"])
            self.assertEqual(read_res["content"], "x = 1\n")

            denied_term = workspace_bridge.run_terminal_command(d, "echo hi", explicit_consent=False)
            self.assertFalse(denied_term["ok"])
            ok_term = workspace_bridge.run_terminal_command(d, "echo hi", explicit_consent=True)
            self.assertTrue(ok_term["ok"])
            self.assertIn("hi", ok_term["stdout"])


if __name__ == "__main__":
    unittest.main()
