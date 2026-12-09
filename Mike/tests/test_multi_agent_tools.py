"""Тесты tool-enabled субагентов coder и tester (чтение проекта, чекпоинты, diff, синтаксис, запуск тестов)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))

import checkpoints
import multi_agent


class TestToolEnabledMultiAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = os.path.join(self.tmp.name, "proj")
        self.cp_dir = os.path.join(self.tmp.name, "cps")
        os.makedirs(self.proj, exist_ok=True)
        with open(os.path.join(self.proj, "calc.py"), "w", encoding="utf-8") as f:
            f.write("def add(a, b):\n    return a - b\n")
        with open(os.path.join(self.proj, "test_calc.py"), "w", encoding="utf-8") as f:
            f.write(
                "import unittest\n"
                "from calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self):\n"
                "        self.assertEqual(add(2, 3), 5)\n"
            )

    def tearDown(self):
        self.tmp.cleanup()

    def test_coder_edits_with_checkpoint_and_tester_runs_real_tests(self):
        seen_contexts = {}

        def fake_runner(role, prompt, *, model, context=""):
            seen_contexts[role] = context
            if role == "coder":
                return json.dumps({
                    "summary": "Исправил сложение в calc.py",
                    "edits": [{"path": "calc.py", "old": "return a - b", "new": "return a + b"}],
                })
            return "Тесты проверены."

        coord = multi_agent.MultiAgentCoordinator(runner=fake_runner)
        res = coord.run_task(
            "Исправь add и прогони тесты",
            subtasks=[
                {"role": "coder", "prompt": "Исправь add", "target_files": ["calc.py"], "mutating": True},
                {"role": "tester", "prompt": "Проверь тесты", "target_files": ["test_calc.py"], "mutating": False, "run_tests": True},
            ],
            model="qwen3.5:4b",
            project_root=self.proj,
            allow_edits=True,
            test_command=f'"{sys.executable}" -m unittest test_calc.py',
            checkpoint_store_dir=self.cp_dir,
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["execution_mode"], "sequential")
        self.assertIn("return a - b", seen_contexts["coder"])
        self.assertEqual(len(res["checkpoints"]), 1)
        self.assertEqual(len(res["diffs"]), 1)
        self.assertIn("+    return a + b", res["diffs"][0]["diff"])
        self.assertEqual(len(res["test_reports"]), 1)
        self.assertTrue(res["test_reports"][0]["ok"])

        # Проверяем, что откат по чекпоинту возвращает исходный файл
        restored = checkpoints.restore_checkpoint(res["checkpoints"][0], explicit_consent=True, store_dir=self.cp_dir)
        self.assertTrue(restored["ok"])
        with open(os.path.join(self.proj, "calc.py"), "r", encoding="utf-8") as f:
            self.assertIn("return a - b", f.read())

    def test_fail_closed_without_allow_edits(self):
        def fake_runner(role, prompt, *, model, context=""):
            return json.dumps({"edits": [{"path": "calc.py", "old": "return a - b", "new": "return a + b"}]})

        coord = multi_agent.MultiAgentCoordinator(runner=fake_runner)
        res = coord.run_task(
            "Исправь add",
            subtasks=[{"role": "coder", "prompt": "Исправь", "target_files": ["calc.py"], "mutating": True}],
            model="qwen3.5:4b",
            project_root=self.proj,
            allow_edits=False,
            checkpoint_store_dir=self.cp_dir,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["diffs"], [])
        with open(os.path.join(self.proj, "calc.py"), "r", encoding="utf-8") as f:
            self.assertIn("return a - b", f.read())

    def test_blocks_path_traversal_and_detects_syntax_error(self):
        def traversal_runner(role, prompt, *, model, context=""):
            return json.dumps({"edits": [{"path": "../escaped.py", "content": "x = 1\n"}]})

        coord = multi_agent.MultiAgentCoordinator(runner=traversal_runner)
        res_trav = coord.run_task(
            "Traversal",
            subtasks=[{"role": "coder", "prompt": "x", "target_files": [], "mutating": True}],
            model="qwen3.5:4b",
            project_root=self.proj,
            allow_edits=True,
            checkpoint_store_dir=self.cp_dir,
        )
        self.assertFalse(res_trav["ok"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "escaped.py")))

        def broken_syntax_runner(role, prompt, *, model, context=""):
            return json.dumps({"edits": [{"path": "calc.py", "content": "def broken(:\n    pass\n"}]})

        coord2 = multi_agent.MultiAgentCoordinator(runner=broken_syntax_runner)
        res_syn = coord2.run_task(
            "Broken syntax",
            subtasks=[{"role": "coder", "prompt": "x", "target_files": ["calc.py"], "mutating": True}],
            model="qwen3.5:4b",
            project_root=self.proj,
            allow_edits=True,
            checkpoint_store_dir=self.cp_dir,
        )
        self.assertFalse(res_syn["ok"])
        self.assertTrue(len(res_syn["syntax_errors"]) > 0)
        self.assertEqual(len(res_syn["checkpoints"]), 1)


if __name__ == "__main__":
    unittest.main()
