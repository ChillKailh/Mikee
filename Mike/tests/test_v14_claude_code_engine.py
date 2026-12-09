"""Тесты 7 инженерных улучшений движка Mike v14 (уровень Claude Code на локальных 4B/9B)."""

import os
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import agent_orchestrator
import code_patcher
import hooks
import local_llm


class TestV14ClaudeCodeEngine(unittest.TestCase):
    def test_local_llm_generation_profiles(self):
        tool_opts = local_llm.resolve_generation_options(has_tools=True)
        self.assertEqual(tool_opts["temperature"], 0.1)
        self.assertGreater(tool_opts["repeat_penalty"], 1.0)

        chat_opts = local_llm.resolve_generation_options(has_tools=False)
        self.assertEqual(chat_opts["temperature"], 0.65)

        custom = local_llm.resolve_generation_options(has_tools=True, base_options={"temperature": 0.3})
        self.assertEqual(custom["temperature"], 0.3)

    def test_smart_patcher_three_levels_and_syntax_check(self):
        src = "def greet(name):\n    msg = 'hi ' + name\n    return msg\n"
        # Level 2: indentation mismatch in old_str
        p2 = code_patcher.apply_smart_patch(src, "msg = 'hi ' + name\nreturn msg", "msg = f'hello {name}'\nreturn msg")
        self.assertTrue(p2["ok"], p2)
        self.assertEqual(p2["strategy"], "whitespace_normalized")
        self.assertIn("    msg = f'hello {name}'", p2["content"])

        # Level 3: fuzzy block match (small typo in old_str)
        p3 = code_patcher.apply_smart_patch(src, "def greet(name):\n    msg = 'hi' + name\n    return msg", "def greet(name):\n    return f'hey {name}'")
        self.assertTrue(p3["ok"], p3)
        self.assertEqual(p3["strategy"], "fuzzy_block")

        with tempfile.TemporaryDirectory() as d:
            bad_py = os.path.join(d, "broken.py")
            with open(bad_py, "w", encoding="utf-8") as f:
                f.write("def x(:\n    pass\n")
            chk = code_patcher.verify_file_syntax(bad_py)
            self.assertFalse(chk["ok"])
            self.assertIn("SyntaxError", chk["error"])

    def test_edit_project_file_auto_rollback_on_syntax_error(self):
        with tempfile.TemporaryDirectory() as d:
            fpath = os.path.join(d, "app.py")
            orig = "def add(a, b):\n    return a + b\n"
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(orig)

            orch = agent_orchestrator.AgentOrchestrator(project_root=d, checkpoint_store_dir=os.path.join(d, ".cp"))
            res = orch._dispatch_tool(
                "edit_project_file",
                {"path": "app.py", "old_text": "return a + b", "new_text": "return a + ("},
                allow_mutations=True,
                diffs_out=[],
                checkpoints_out=[],
            )
            self.assertFalse(res["ok"])
            self.assertTrue(res.get("rolled_back"))
            with open(fpath, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), orig)

    def test_surgical_navigation_glob_grep_read_symbol_and_todo(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "pkg"), exist_ok=True)
            with open(os.path.join(d, "pkg", "calc.py"), "w", encoding="utf-8") as f:
                f.write(
                    "def helper():\n    return 1\n\n"
                    "def compute_total(items):\n    # sum items\n    return sum(items)\n"
                )
            orch = agent_orchestrator.AgentOrchestrator(project_root=d)

            g = orch._dispatch_tool("glob_files", {"pattern": "*.py"}, allow_mutations=False, diffs_out=[], checkpoints_out=[])
            self.assertTrue(g["ok"])
            self.assertIn("pkg/calc.py", g["files"])

            gr = orch._dispatch_tool("grep_code", {"pattern": "compute_total", "context_lines": 1}, allow_mutations=False, diffs_out=[], checkpoints_out=[])
            self.assertTrue(gr["ok"])
            self.assertEqual(len(gr["matches"]), 1)
            self.assertEqual(gr["matches"][0]["line"], 4)

            sym = orch._dispatch_tool("read_symbol", {"path": "pkg/calc.py", "symbol_name": "compute_total"}, allow_mutations=False, diffs_out=[], checkpoints_out=[])
            self.assertTrue(sym["ok"])
            self.assertIn("def compute_total", sym["code"])
            self.assertNotIn("def helper", sym["code"])

            td = orch._dispatch_tool(
                "update_todo",
                {"items": [{"step": "Прочитать calc.py", "status": "done"}, {"step": "Добавить тест", "status": "in_progress"}]},
                allow_mutations=False,
                diffs_out=[],
                checkpoints_out=[],
            )
            self.assertTrue(td["ok"])
            self.assertEqual(len(orch._todo_items), 2)

    def test_loop_guard_and_hooks_in_orchestrator_run(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.py"), "w", encoding="utf-8") as f:
                f.write("x = 1\n")

            calls = {"n": 0}
            def fake_chat(messages, *, tools=None, model=None):
                calls["n"] += 1
                if calls["n"] in (1, 2):
                    return {"message": {"content": "", "tool_calls": [{"function": {"name": "glob_files", "arguments": {"pattern": "*.py"}}}]}}
                return {"message": {"content": "Готово."}}

            hm = hooks.HookManager()
            after_seen = []
            hm.register("log_after", "after_tool", lambda ctx: after_seen.append(ctx["tool"]))

            orch = agent_orchestrator.AgentOrchestrator(project_root=d, chat_fn=fake_chat)
            orch._hook_manager = hm
            out = orch.run("Найди файлы", max_steps=4)
            self.assertTrue(out["ok"])
            self.assertEqual(len(out["steps"]), 2)
            self.assertTrue(out["steps"][1]["result"].get("loop_detected"))
            self.assertEqual(after_seen, ["glob_files"])

    def test_smart_compact_messages_pins_todo_and_edited_files(self):
        msgs = [{"role": "system", "content": "sys"}]
        for i in range(10):
            msgs.append({"role": "tool", "name": "read_project_file", "content": ("line " + str(i) + "\n") * 120})
        compacted = agent_orchestrator.compact_messages(
            msgs,
            max_chars=500,
            keep_recent=2,
            todo_items=[{"step": "Починить парсер", "status": "in_progress"}],
            edited_files=["app.py"],
        )
        pinned = compacted[1]["content"]
        self.assertIn("Починить парсер", pinned)
        self.assertIn("app.py", pinned)
        self.assertIn("сжато", pinned)


if __name__ == "__main__":
    unittest.main()
