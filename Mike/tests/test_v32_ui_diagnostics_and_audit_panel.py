"""Кроссплатформенные контрактные и интеграционные тесты UI-панели диагностики, аудита и оценки (v32)."""
import ast
import os
import re
import sys
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestV32UiDiagnosticsAndAuditPanel(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8") as f:
            self.ui_py = f.read()

    def test_ui_html_contains_diagnostics_panel_and_handlers(self):
        required_markers = [
            'data-ssec="diagnostics"',
            'id="settingsDiagnosticsBlock"',
            'id="doctorReportOutput"',
            'id="auditReportOutput"',
            'id="evalReportOutput"',
            'id="routerProbeOutput"',
            'onclick="openDiagnosticsPanel()"',
            'onclick="runLocalDoctorUi(false)"',
            'onclick="runLocalDoctorUi(true)"',
            'onclick="runIsolationProbeUi()"',
            'onclick="runAuditSnapshotUi(false)"',
            'onclick="runAuditSnapshotUi(true)"',
            'onclick="runEvaluationSuiteUi()"',
            'onclick="runLocalBenchmarkUi()"',
            'onclick="runRouterProbeUi()"',
            'activeSettingsCategory === "diagnostics"',
        ]
        for marker in required_markers:
            self.assertIn(marker, self.html, f"Missing UI marker: {marker}")

    def test_new_js_bridge_calls_match_ui_api_methods(self):
        tree = ast.parse(self.ui_py)
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        api_methods = {
            n.name for n in api_cls.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        expected_bridge_calls = {
            "ws_run_local_doctor",
            "ws_probe_isolation",
            "ws_export_audit_snapshot",
            "ws_run_evaluation_suite",
            "ws_run_local_benchmark",
            "ws_route_with_resources",
        }
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", self.html))
        self.assertTrue(expected_bridge_calls.issubset(js_calls))
        self.assertTrue(expected_bridge_calls.issubset(api_methods))

    def test_backend_payload_shapes_match_ui_expectations(self):
        doc = workspace_bridge.run_local_doctor(include_benchmark=False)
        for key in ("verification_scope", "hardware", "recommended_context", "ollama", "isolation", "databases"):
            self.assertIn(key, doc)

        iso = workspace_bridge.probe_isolation()
        for key in ("os", "subprocess_is_sandbox", "strong_isolation_backends", "strong_isolation_available", "note"):
            self.assertIn(key, iso)
        self.assertFalse(iso["subprocess_is_sandbox"])

        audit = workspace_bridge.export_audit_snapshot("", limit=20)
        self.assertTrue(audit.get("ok"))
        for key in ("summary", "markdown"):
            self.assertIn(key, audit)

        routed = workspace_bridge.route_with_resources(
            "сделай глубокий аудит архитектуры",
            text_mode=True,
            vram_free_mb=1800,
        )
        for key in ("level", "model", "num_ctx", "reason", "warnings"):
            self.assertIn(key, routed)
        self.assertEqual(routed["level"], "fast")
        self.assertLessEqual(int(routed["num_ctx"]), 4096)


if __name__ == "__main__":
    unittest.main()
