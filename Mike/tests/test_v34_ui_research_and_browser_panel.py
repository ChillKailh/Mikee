"""Кроссплатформенные контрактные и интеграционные тесты UI-панелей Research Engine и Browser Agent (v34)."""
import ast
import os
import re
import sys
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestV34UiResearchAndBrowserPanel(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8") as f:
            self.ui_py = f.read()

    def test_ui_html_and_api_contract_for_research_and_browser_panels(self):
        required_markers = [
            'id="researchSourcesCard"',
            'id="browserAgentCard"',
            'id="researchSourcesInput"',
            'id="researchAssessOutput"',
            'id="browserActionSelect"',
            'id="browserConsentCheck"',
            'id="browserActionOutput"',
            'onclick="fillResearchSourcesExample()"',
            'onclick="runResearchAssessUi()"',
            'onclick="runBrowserActionUi()"',
            'handoff_recommended',
        ]
        for marker in required_markers:
            self.assertIn(marker, self.html, f"Missing UI marker: {marker}")

        tree = ast.parse(self.ui_py)
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        api_methods = {
            n.name for n in api_cls.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        expected_calls = {"ws_assess_research_sources", "ws_browser_action"}
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", self.html))
        self.assertTrue(expected_calls.issubset(js_calls))
        self.assertTrue(expected_calls.issubset(api_methods))

    def test_research_sources_assessment_detects_freshness_and_taint(self):
        res = workspace_bridge.assess_research_sources(
            [
                {
                    "title": "Python 2026",
                    "url": "https://docs.python.org/3/",
                    "published_at": "2026-02-15",
                    "text": "Функция включена и занимает 120 мс.",
                },
                {
                    "title": "Legacy 2019",
                    "url": "https://example.org/legacy",
                    "published_at": "2019-05-01",
                    "text": "Функция отключена и занимает 650 мс.",
                },
            ],
            reference_year=2026,
        )
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("requires_taint"))
        self.assertEqual(res.get("fresh_count"), 1)
        self.assertEqual(res.get("stale_count"), 1)
        self.assertEqual(len(res.get("unique_domains") or []), 2)

    def test_browser_action_enforces_password_handoff_and_egress(self):
        pw = workspace_bridge.run_browser_action(
            "fill_form_field",
            {"tab_id": "t1", "selector": "input[type=password]", "value": "MySecret123!"},
            explicit_consent=True,
        )
        self.assertFalse(pw.get("ok"))
        self.assertTrue(pw.get("handoff_recommended"))

        blocked_host = workspace_bridge.run_browser_action(
            "new_tab",
            {"url": "https://api.openai.com/v1/chat/completions"},
            explicit_consent=True,
        )
        self.assertFalse(blocked_host.get("ok"))


if __name__ == "__main__":
    unittest.main()
