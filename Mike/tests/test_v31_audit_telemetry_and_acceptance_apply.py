"""Тесты v31 (Итерация 10): единый аудит безопасности telemetry_audit и валидатор отчётов apply_acceptance_report."""
import json
import os
import shutil
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
MIKE_ROOT = os.path.abspath(os.path.join(TESTS_DIR, ".."))
MIKE_DIR = os.path.join(MIKE_ROOT, "mike")
for p in (MIKE_DIR, TESTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import activity  # noqa: E402
import apply_acceptance_report as aar  # noqa: E402
import egress_manager  # noqa: E402
import execution_runtime  # noqa: E402
import telemetry_audit  # noqa: E402
import tool_registry  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV31AuditTelemetryAndAcceptanceApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mikee_v31_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_telemetry_audit_aggregates_all_subsystems_and_redacts_secrets(self):
        rt = execution_runtime.ToolRuntime(tool_registry.ToolRegistry())
        eg = egress_manager.EgressManager()
        db_path = os.path.join(self.tmp, "audit_activity.db")
        ac = activity.ActivityCenter(db_path=db_path)

        ac.create_task("Проверить токен sk-1234567890abcdefghijklmnop", kind="code")
        eg.evaluate("https://api.openai.com/v1/chat", category="public_search", data_class=egress_manager.DATA_PUBLIC)

        ctx = execution_runtime.ExecutionContext(mode="code", agent_id="coding", permission_scope="B")
        desc = tool_registry.ToolDescriptor(
            name="audit.demo_write",
            origin="code_agent",
            effect="write",
            auto_approve=False,
        )
        rt.execute(ctx, desc, lambda: "ok", explicit_consent=False)

        snap = telemetry_audit.collect_audit_snapshot(
            limit=50,
            activity_db_path=db_path,
            runtime=rt,
            registry=rt.registry,
            egress=eg,
        )
        self.assertTrue(snap["ok"])
        self.assertGreaterEqual(snap["summary"]["runtime_events"], 2)
        self.assertGreaterEqual(snap["summary"]["denied_permissions"], 1)
        self.assertGreaterEqual(snap["summary"]["blocked_egress"], 1)
        self.assertEqual(snap["summary"]["tracked_tasks"], 1)

        serialized = json.dumps(snap, ensure_ascii=False)
        self.assertNotIn("sk-1234567890abcdefghijklmnop", serialized)

        out_json = os.path.join(self.tmp, "audit", "snapshot.json")
        exported = telemetry_audit.export_audit_snapshot(out_json, activity_db_path=db_path)
        self.assertTrue(exported["ok"])
        self.assertTrue(os.path.isfile(exported["out_json"]))
        self.assertTrue(os.path.isfile(exported["out_md"]))

    def test_apply_acceptance_report_blocks_linux_and_updates_valid_windows_hardware_report(self):
        # 1. Linux-отчёт отклоняется fail-closed
        linux_rep = {
            "verdict": {"platform": "linux", "windows_verified": False},
            "tests": {"ok": True, "total": 746, "failed": 0, "windows_skipped": 68},
            "doctor": {"hardware": {}, "ollama": {"available": False}},
        }
        chk_linux = aar.validate_acceptance_report(linux_rep)
        self.assertFalse(chk_linux["ok"])
        self.assertEqual(chk_linux["eligible_updates"], {})

        # 2. Полный Windows + RTX 4050 benchmark отчёт обновляет статусы
        win_rep = {
            "verdict": {"platform": "win32", "windows_verified": True, "hardware_verified": True},
            "tests": {"ok": True, "total": 746, "failed": 0, "windows_skipped": 0},
            "doctor": {
                "hardware": {"gpu_name": "NVIDIA GeForce RTX 4050", "vram_total_mb": 6144},
                "ollama": {"available": True},
                "benchmark": {"ok": True, "tokens_per_sec": 34.2},
            },
        }
        rep_path = os.path.join(self.tmp, "win_report.json")
        with open(rep_path, "w", encoding="utf-8") as f:
            json.dump(win_rep, f)

        req_md_path = os.path.join(self.tmp, "MIkee-requirements.md")
        with open(req_md_path, "w", encoding="utf-8") as f:
            f.write(
                "| ID | Назначение | Приоритет | Компоненты | Тесты | Критерии | Статус |\n"
                "|---|---|---|---|---|---|---|\n"
                "| **AI-001** | AI | P0 | a | b | c | **Ready for Local Verification** |\n"
                "| **COMP-001** | Comp | P1 | a | b | c | **Ready for Local Verification** |\n"
                "| **EVAL-001** | Eval | P2 | a | b | c | **Ready for Local Verification** |\n"
                "| **VOICE-001** | Voice | P1 | a | b | c | **Ready for Local Verification** |\n"
                "| **UPDATE-001** | Upd | P1 | a | b | c | **Ready for Local Verification** |\n"
            )

        res = aar.apply_report_file(rep_path, req_md_path, dry_run=False)
        self.assertTrue(res["ok"])
        self.assertTrue(res["hardware_verified"])
        self.assertEqual(len(res["changed"]), 5)
        with open(req_md_path, "r", encoding="utf-8") as f:
            updated = f.read()
        self.assertIn("| **AI-001** | AI | P0 | a | b | c | **Hardware Verified** |", updated)
        self.assertIn("| **COMP-001** | Comp | P1 | a | b | c | **Windows Verified** |", updated)
        self.assertIn("| **VOICE-001** | Voice | P1 | a | b | c | **Windows Verified** |", updated)

    def test_workspace_bridge_exposes_audit_and_resource_router(self):
        r = workspace_bridge.route_with_resources(
            "Спроектируй сложную архитектуру",
            vram_free_mb=1500,
            installed_models=["qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b"],
        )
        self.assertEqual(r["level"], "fast")
        self.assertLessEqual(r["num_ctx"], 4096)

        aud = workspace_bridge.export_audit_snapshot()
        self.assertTrue(aud["ok"])
        self.assertIn("summary", aud)


if __name__ == "__main__":
    unittest.main()
