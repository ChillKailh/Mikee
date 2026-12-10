"""Кроссплатформенные тесты one-click Windows верификатора и статуса приёмки в UI (v36)."""
import ast
import json
import os
import re
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MIKE_DIR = os.path.join(REPO_ROOT, "Mike", "mike")
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestV36WindowsVerifierAndAcceptanceStatus(unittest.TestCase):
    def test_verify_windows_ps1_contains_safe_acceptance_pipeline(self):
        ps1_path = os.path.join(REPO_ROOT, "Mike", "installer", "verify_windows.ps1")
        self.assertTrue(os.path.isfile(ps1_path))
        with open(ps1_path, encoding="utf-8") as f:
            txt = f.read()
        for token in (
            "mikee-unification-work",
            "mike_setup.py",
            "--backup",
            "windows_acceptance_runner.py",
            "apply_acceptance_report.py",
        ):
            self.assertIn(token, txt, f"Missing token in verify_windows.ps1: {token}")
        self.assertNotIn("ollama pull", txt.lower())
        self.assertTrue(txt.isascii(), "verify_windows.ps1 must stay pure ASCII for Windows PowerShell 5.1")

    def test_acceptance_status_reads_requirements_and_validates_reports_fail_closed(self):
        base = workspace_bridge.get_acceptance_status("")
        self.assertTrue(base.get("ok"), base)
        self.assertGreaterEqual(base.get("total_requirements", 0), 15)
        counts = base.get("status_counts") or {}
        self.assertGreater(counts.get("Integration Tested", 0), 0)
        verified_or_ready = (
            counts.get("Ready for Local Verification", 0)
            + counts.get("Windows Verified", 0)
            + counts.get("Hardware Verified", 0)
        )
        self.assertGreater(verified_or_ready, 0)

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Linux report must be rejected fail-closed
            linux_rep = os.path.join(tmp, "linux_report.json")
            with open(linux_rep, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "verdict": {"platform": "linux", "status": "Integration Tested"},
                        "tests": {"ok": True, "failed": 0, "windows_skipped": 68, "total": 761},
                        "doctor": {},
                    },
                    f,
                )
            res_linux = workspace_bridge.get_acceptance_status(linux_rep)
            self.assertTrue(res_linux.get("ok"))
            rv_linux = res_linux.get("report_validation") or {}
            self.assertTrue(rv_linux.get("present"))
            self.assertFalse(rv_linux.get("valid"))

            # 2. Valid Windows + RTX 4050 report must pass validation
            win_rep = os.path.join(tmp, "win_report.json")
            with open(win_rep, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "verdict": {"platform": "win32", "status": "Hardware Verified"},
                        "tests": {"ok": True, "failed": 0, "windows_skipped": 0, "total": 761},
                        "doctor": {
                            "hardware": {"gpu": {"name": "NVIDIA GeForce RTX 4050", "vram_total_mb": 6144}},
                            "ollama": {"available": True, "models": [{"name": "qwen3.5:4b-q4_K_M"}]},
                            "benchmark": {"ok": True, "models": [{"model": "qwen3.5:4b-q4_K_M", "ok": True}]},
                        },
                    },
                    f,
                )
            res_win = workspace_bridge.get_acceptance_status(win_rep)
            self.assertTrue(res_win.get("ok"))
            rv_win = res_win.get("report_validation") or {}
            self.assertTrue(rv_win.get("present"))
            self.assertTrue(rv_win.get("valid"), rv_win)

    def test_ui_html_and_api_contract_for_acceptance_status(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8") as f:
            ui_py = f.read()
        self.assertIn('id="acceptanceStatusOutput"', html)
        self.assertIn('onclick="runAcceptanceStatusUi()"', html)
        self.assertIn("ws_acceptance_status", html)

        tree = ast.parse(ui_py)
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        api_methods = {n.name for n in api_cls.body if isinstance(n, ast.FunctionDef)}
        self.assertIn("ws_acceptance_status", api_methods)
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", html))
        self.assertIn("ws_acceptance_status", js_calls)


    def test_real_local_doctor_schema_and_native_ram_probe(self):
        import local_benchmark
        hw = local_benchmark.probe_hardware()
        self.assertGreater(hw.get("cpu_cores", 0), 0)
        self.assertGreater(hw.get("ram_total_gb", 0.0), 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            rep = os.path.join(tmp, "doctor_real_schema.json")
            with open(rep, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "verdict": {"platform": "win32", "recommended_status": "Hardware Verified"},
                        "tests": {"ok": True, "failed": 0, "windows_skipped": 0, "total": 765},
                        "doctor": {
                            "hardware": {"cpu_cores": 16, "ram_total_gb": 16.0, "gpu_name": "RTX 4050", "vram_total_mb": 6141},
                            "ollama": {"reachable": True, "installed_models": ["qwen3.5:4b-q4_K_M"]},
                            "benchmarks": [{"model": "qwen3.5:4b-q4_K_M", "ok": True, "tokens_per_sec": 35.0}],
                        },
                    },
                    f,
                )
            res = workspace_bridge.get_acceptance_status(rep)
            self.assertTrue(res.get("ok"))
            rv = res.get("report_validation") or {}
            self.assertTrue(rv.get("valid"), rv)
            self.assertEqual(rv.get("verdict"), "Hardware Verified")


if __name__ == "__main__":
    unittest.main()
