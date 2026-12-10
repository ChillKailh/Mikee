"""Тесты v23 (Итерация 2): интеграция ToolRuntime в AgentOrchestrator и MultiAgentCoordinator + локальный benchmark железа/Ollama."""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import activity  # noqa: E402
import agent_orchestrator  # noqa: E402
import execution_runtime  # noqa: E402
import local_benchmark  # noqa: E402
import multi_agent  # noqa: E402
import workspace_bridge  # noqa: E402


class _FakeHTTPResp:
    def __init__(self, lines):
        self._buf = io.BytesIO(b"\n".join(lines) + b"\n")

    def read(self):
        return self._buf.read()

    def __iter__(self):
        return iter(self._buf)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestV23RuntimeWiringAndBenchmark(unittest.TestCase):
    def test_orchestrator_executes_tools_through_tool_runtime_and_records_idempotency(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "act.db")
            ac = activity.ActivityCenter(db_path=db_path)
            sample = os.path.join(td, "hello.py")
            with open(sample, "w", encoding="utf-8") as f:
                f.write("x = 1\n")

            orch = agent_orchestrator.AgentOrchestrator(project_root=td, activity_center=ac)
            ctx = orch.create_execution_context(mode="code", permission_scope="B")
            execution_runtime.RUNTIME.clear_events()

            # 1. Read tool passes through ToolRuntime and emits ToolExecuted
            res_read = orch.execute_tool_with_runtime(ctx, "read_project_file", {"path": "hello.py"})
            self.assertTrue(res_read.get("ok"))
            self.assertIn("x = 1", res_read.get("content", ""))
            ev_types = [e.event_type for e in execution_runtime.RUNTIME.events(20)]
            self.assertIn("ToolRequested", ev_types)
            self.assertIn("ToolExecuted", ev_types)

            # 2. Mutating tool records operation in ActivityCenter and blocks when tainted without explicit consent
            ctx.mark_tainted("web:untrusted")
            res_tainted = orch.execute_tool_with_runtime(
                ctx,
                "edit_project_file",
                {"path": "hello.py", "old_text": "x = 1", "new_text": "x = 2"},
                allow_mutations=False,
            )
            self.assertFalse(res_tainted.get("ok"))
            self.assertTrue(res_tainted.get("tainted_blocked"))
            op = ac.get_operation(ctx.task_id, "edit_project_file:hello.py")
            self.assertIsNotNone(op)
            self.assertEqual(op["status"], "failed")

            # 3. Cancelled context stops execution before touching filesystem
            ctx.cancel()
            res_cancel = orch.execute_tool_with_runtime(ctx, "read_project_file", {"path": "hello.py"})
            self.assertFalse(res_cancel.get("ok"))
            self.assertTrue(res_cancel.get("cancelled"))

    def test_multi_agent_delegates_narrowed_contexts_and_propagates_cancel(self):
        coord = multi_agent.MultiAgentCoordinator(
            runner=lambda role, prompt, *, model, context="": f"ok:{role}"
        )
        parent = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="orchestrator",
            permission_scope="B",
        )
        res = coord.run_task(
            "Проверить архитектуру",
            subtasks=[
                {"role": "planner", "prompt": "План", "target_files": [], "mutating": False},
                {"role": "coder", "prompt": "Код", "target_files": [], "mutating": True},
            ],
            allow_edits=True,
            exec_ctx=parent,
        )
        self.assertTrue(res.get("ok"))
        by_role = {r["role"]: r for r in res["subagents"]}
        self.assertEqual(by_role["planner"]["permission_scope"], "A")
        self.assertEqual(by_role["coder"]["permission_scope"], "B")
        self.assertEqual(by_role["planner"]["delegation_depth"], 1)
        self.assertEqual(by_role["planner"]["parent_task_id"], parent.task_id)

        # Parent cancellation skips subtasks cleanly
        parent.cancel()
        res_c = coord.run_task(
            "Отменённая задача",
            subtasks=[{"role": "analyst", "prompt": "Анализ", "target_files": [], "mutating": False}],
            exec_ctx=parent,
        )
        self.assertTrue(res_c["subagents"][0].get("cancelled"))

    def test_local_benchmark_hardware_profile_and_no_autodownload(self):
        rec_6gb = local_benchmark.recommend_context_profile({"vram_total_mb": 6144, "ram_total_gb": 16.0})
        self.assertEqual(rec_6gb["tier"], "mid_6gb_vram")
        self.assertEqual(rec_6gb["default_num_ctx"], 8192)
        self.assertEqual(rec_6gb["vision_num_ctx"], 4096)
        self.assertEqual(rec_6gb["max_loaded_models"], 1)

        # Uninstalled model MUST be refused without triggering download
        tags_resp = _FakeHTTPResp([json.dumps({"models": [{"name": "qwen3.5:4b"}]}).encode("utf-8")])
        with mock.patch("urllib.request.urlopen", return_value=tags_resp):
            res = local_benchmark.benchmark_ollama_model("nonexistent-model:70b")
            self.assertFalse(res["ok"])
            self.assertIn("не установлена", res["error"])

    def test_local_benchmark_measures_ttft_and_tok_per_sec(self):
        tags_body = json.dumps({"models": [{"name": "qwen3.5:4b"}]}).encode("utf-8")
        gen_lines = [
            json.dumps({"response": "Четыре", "done": False}).encode("utf-8"),
            json.dumps({"response": ".", "done": True, "eval_count": 20, "eval_duration": 500_000_000}).encode("utf-8"),
        ]

        def fake_urlopen(req, timeout=5.0):
            if "/api/tags" in req.full_url:
                return _FakeHTTPResp([tags_body])
            return _FakeHTTPResp(gen_lines)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with mock.patch.object(local_benchmark, "_probe_nvidia_smi", return_value={"gpu_detected": True, "gpu_name": "RTX 4050", "vram_total_mb": 6144, "vram_used_mb": 3200, "vram_free_mb": 2944}):
                res = workspace_bridge.run_local_benchmark(models=["qwen3.5:4b"])
                self.assertTrue(res["ok"])
                self.assertTrue(res["ollama_reachable"])
                self.assertEqual(len(res["benchmarks"]), 1)
                b = res["benchmarks"][0]
                self.assertTrue(b["ok"])
                self.assertEqual(b["tokens"], 20)
                self.assertEqual(b["tokens_per_sec"], 40.0)
                self.assertGreaterEqual(b["ttft_ms"], 0.0)

        # Cancel event stops benchmark immediately
        cancel = threading.Event()
        cancel.set()
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res_c = local_benchmark.benchmark_ollama_model("qwen3.5:4b", cancel_event=cancel)
            self.assertFalse(res_c["ok"])
            self.assertTrue(res_c.get("cancelled"))


if __name__ == "__main__":
    unittest.main()
