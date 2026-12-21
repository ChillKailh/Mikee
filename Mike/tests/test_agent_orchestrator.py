"""Тесты единого ReAct-оркестратора Mike (Repo Map AST, MIKE.md, Context Compaction, цикл Edit-Test-Fix)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))

import agent_orchestrator
import study_engine
import tool_registry


class TestAgentOrchestrator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = os.path.join(self.tmp.name, "repo")
        self.cp_dir = os.path.join(self.tmp.name, "cps")
        os.makedirs(self.proj, exist_ok=True)
        with open(os.path.join(self.proj, "MIKE.md"), "w", encoding="utf-8") as f:
            f.write("Правило проекта: все функции должны быть покрыты unittest.")
        with open(os.path.join(self.proj, "math_utils.py"), "w", encoding="utf-8") as f:
            f.write("class Calculator:\n    def multiply(self, a, b):\n        return a + b\n")
        with open(os.path.join(self.proj, "test_math.py"), "w", encoding="utf-8") as f:
            f.write(
                "import unittest\n"
                "from math_utils import Calculator\n"
                "class T(unittest.TestCase):\n"
                "    def test_mul(self):\n"
                "        self.assertEqual(Calculator().multiply(3, 4), 12)\n"
            )

    def tearDown(self):
        self.tmp.cleanup()

    def test_repo_map_and_project_instructions(self):
        instr = agent_orchestrator.load_project_instructions(self.proj)
        self.assertTrue(instr["found"])
        self.assertEqual(instr["file"], "MIKE.md")
        self.assertIn("unittest", instr["content"])

        rmap = agent_orchestrator.build_repo_map(self.proj)
        self.assertIn("math_utils.py", rmap)
        self.assertIn("class Calculator (multiply)", rmap)

    def test_context_compaction_preserves_system_and_recent(self):
        msgs = [{"role": "system", "content": "SYS"}]
        for i in range(15):
            msgs.append({"role": "user", "content": f"Вопрос {i} " + ("x" * 1200)})
            msgs.append({"role": "assistant", "content": f"Ответ {i} " + ("y" * 1200)})
        compacted = agent_orchestrator.compact_messages(msgs, max_chars=5000, keep_recent=4)
        self.assertEqual(compacted[0]["content"], "SYS")
        self.assertIn("Краткая выжимка", compacted[1]["content"])
        self.assertEqual(len(compacted), 6)  # 1 system + 1 summary + 4 recent

    def test_full_react_self_fix_loop_edit_test_fix(self):
        # Сценарий: шаг 1 чтение -> шаг 2 правка с ошибкой -> шаг 3 тест упал -> шаг 4 исправление -> шаг 5 тест прошёл -> финал
        scripted = [
            {"message": {"content": "", "tool_calls": [{"function": {"name": "read_project_file", "arguments": {"path": "math_utils.py"}}}]}},
            {"message": {"content": "", "tool_calls": [{"function": {"name": "edit_project_file", "arguments": {"path": "math_utils.py", "old_text": "return a + b", "new_text": "return a - b"}}}]}},
            {"message": {"content": "", "tool_calls": [{"function": {"name": "run_project_tests", "arguments": {"command": f'"{sys.executable}" -m unittest test_math.py'}}}]}},
            {"message": {"content": "", "tool_calls": [{"function": {"name": "edit_project_file", "arguments": {"path": "math_utils.py", "old_text": "return a - b", "new_text": "return a * b"}}}]}},
            {"message": {"content": "", "tool_calls": [{"function": {"name": "run_project_tests", "arguments": {"command": f'"{sys.executable}" -m unittest test_math.py'}}}]}},
            {"message": {"content": "Исправил multiply на a * b, тесты прошли."}},
        ]
        call_idx = {"n": 0}
        seen_sys = []

        def fake_chat(messages, *, tools=None, model=None):
            if call_idx["n"] == 0:
                seen_sys.append(messages[0]["content"])
            resp = scripted[call_idx["n"]]
            call_idx["n"] += 1
            return resp

        events = []
        pb_store = study_engine.PlaybookStore(os.path.join(self.tmp.name, "pb.db"))
        pb_store.save_playbook("math_utils", "Умножение", steps=["Проверить тест test_math.py"])

        orch = agent_orchestrator.AgentOrchestrator(
            project_root=self.proj,
            chat_fn=fake_chat,
            on_event=events.append,
            playbook_store=pb_store,
            checkpoint_store_dir=self.cp_dir,
        )
        res = orch.run("Исправь multiply в math_utils.py", model="qwen3.5:9b-q4_K_M", allow_mutations=True)
        self.assertTrue(res["ok"])
        self.assertIn("тесты прошли", res["answer"])
        self.assertEqual(len(res["steps"]), 5)
        self.assertFalse(res["steps"][2]["result"]["ok"])  # первый прогон упал
        self.assertTrue(res["steps"][4]["result"]["ok"])   # после self-fix прошёл
        self.assertEqual(len(res["checkpoints"]), 2)
        self.assertEqual(len(res["diffs"]), 2)
        self.assertIn("MIKE.md", seen_sys[0])
        self.assertIn("class Calculator", seen_sys[0])
        self.assertIn("Локальная база навыков", seen_sys[0])
        self.assertTrue(any(e.get("t") == "diff" for e in events))

    def test_fail_closed_mutations_and_path_traversal(self):
        scripted = [
            {"message": {"content": "", "tool_calls": [{"function": {"name": "edit_project_file", "arguments": {"path": "math_utils.py", "old_text": "a + b", "new_text": "a * b"}}}]}},
            {"message": {"content": "", "tool_calls": [{"function": {"name": "read_project_file", "arguments": {"path": "../secret.txt"}}}]}},
            {"message": {"content": "Остановлено политикой безопасности."}},
        ]
        idx = {"n": 0}

        def fake_chat(messages, *, tools=None, model=None):
            r = scripted[idx["n"]]
            idx["n"] += 1
            return r

        orch = agent_orchestrator.AgentOrchestrator(project_root=self.proj, chat_fn=fake_chat, checkpoint_store_dir=self.cp_dir)
        res = orch.run("Попробуй изменить", model="qwen3.5:4b", allow_mutations=False)
        self.assertTrue(res["steps"][0]["result"]["requires_confirmation"])
        self.assertFalse(res["steps"][1]["result"]["ok"])
        self.assertIn("выходит за пределы", res["steps"][1]["result"]["error"])


    def test_approval_callback_requires_literal_true(self):
        for result in (False, None, 1, {}, {"allow": True}, "yes"):
            with self.subTest(result=result):
                orch = agent_orchestrator.AgentOrchestrator(
                    project_root=self.proj,
                    chat_fn=lambda *args, **kwargs: {},
                    approval_fn=lambda *args, result=result, **kwargs: result,
                    checkpoint_store_dir=self.cp_dir,
                )
                allowed, reason = orch._authorize(
                    "edit_project_file", {"path": "math_utils.py"},
                    allow_mutations=True,
                )
                self.assertFalse(allowed)
                self.assertIn("отклонил", reason)

    def test_approval_callback_literal_true_allows(self):
        orch = agent_orchestrator.AgentOrchestrator(
            project_root=self.proj,
            chat_fn=lambda *args, **kwargs: {},
            approval_fn=lambda *args, **kwargs: True,
            checkpoint_store_dir=self.cp_dir,
        )
        allowed, reason = orch._authorize(
            "edit_project_file", {"path": "math_utils.py"},
            allow_mutations=False,
        )
        self.assertTrue(allowed)
        self.assertEqual(reason, "")

    def test_approval_callback_internal_typeerror_is_not_retried(self):
        calls = []

        def approval(*args, **kwargs):
            calls.append((args, kwargs))
            raise TypeError("ошибка внутри callback")

        orch = agent_orchestrator.AgentOrchestrator(
            project_root=self.proj,
            chat_fn=lambda *args, **kwargs: {},
            approval_fn=approval,
            checkpoint_store_dir=self.cp_dir,
        )
        allowed, reason = orch._authorize(
            "edit_project_file", {"path": "math_utils.py"},
            allow_mutations=True,
        )
        self.assertFalse(allowed)
        self.assertIn("Ошибка подтверждения", reason)
        self.assertEqual(len(calls), 1)

    def test_mutation_authorization_uses_shared_permission_audit(self):
        tool_name = "orch.edit_project_file"
        orch = agent_orchestrator.AgentOrchestrator(
            project_root=self.proj,
            chat_fn=lambda *args, **kwargs: {},
            checkpoint_store_dir=self.cp_dir,
        )

        denied, denied_reason = orch._authorize(
            "edit_project_file", {"path": "math_utils.py"},
            allow_mutations=False,
        )
        self.assertFalse(denied)
        self.assertTrue(denied_reason)

        allowed, allowed_reason = orch._authorize(
            "edit_project_file", {"path": "math_utils.py"},
            allow_mutations=True,
        )
        self.assertTrue(allowed)
        self.assertEqual(allowed_reason, "explicit user consent")

        decisions = [
            entry for entry in tool_registry.PERMISSIONS.audit_log(limit=100)
            if entry.tool_name == tool_name
        ]
        self.assertGreaterEqual(len(decisions), 2)
        self.assertFalse(decisions[-2].authorized)
        self.assertTrue(decisions[-2].requires_confirmation)
        self.assertTrue(decisions[-1].authorized)
        self.assertFalse(decisions[-1].requires_confirmation)


if __name__ == "__main__":
    unittest.main()
