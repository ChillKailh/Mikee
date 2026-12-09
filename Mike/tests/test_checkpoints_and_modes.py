"""Тесты контрольных точек, Diff, отката, Git-обзора и режимов Coding Agent."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import checkpoints  # noqa: E402
import code_agent  # noqa: E402
import local_code  # noqa: E402
import local_llm  # noqa: E402


class TestCheckpointsAndModes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = os.path.join(self.tmp.name, "proj")
        self.store = os.path.join(self.tmp.name, "cp_store")
        os.makedirs(self.proj)
        with open(os.path.join(self.proj, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_checkpoint_create_diff_and_consent_gated_restore(self):
        cp = checkpoints.create_checkpoint(self.proj, "До правки", store_dir=self.store)
        self.assertEqual(cp["file_count"], 1)
        self.assertEqual(len(checkpoints.list_checkpoints(self.proj, store_dir=self.store)), 1)

        with open(os.path.join(self.proj, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 2\n")

        diff = checkpoints.diff_checkpoint(cp["id"], store_dir=self.store)
        self.assertTrue(diff["ok"])
        self.assertEqual(len(diff["changes"]), 1)
        self.assertIn("-x = 1", diff["changes"][0]["diff"])
        self.assertIn("+x = 2", diff["changes"][0]["diff"])

        # Без явного согласия откат запрещён
        denied = checkpoints.restore_checkpoint(cp["id"], explicit_consent=False, store_dir=self.store)
        self.assertFalse(denied["ok"])
        self.assertEqual(open(os.path.join(self.proj, "app.py"), encoding="utf-8").read(), "x = 2\n")

        # С явным согласием откат восстанавливает файл и предупреждает о внешних действиях
        restored = checkpoints.restore_checkpoint(cp["id"], explicit_consent=True, store_dir=self.store)
        self.assertTrue(restored["ok"])
        self.assertIn("app.py", restored["restored_files"])
        self.assertIn("Внешние действия", restored["warning"])
        self.assertEqual(open(os.path.join(self.proj, "app.py"), encoding="utf-8").read(), "x = 1\n")

    def test_git_overview_in_real_git_repo(self):
        subprocess.run(["git", "init"], cwd=self.proj, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.proj, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.proj, check=True)
        subprocess.run(["git", "add", "app.py"], cwd=self.proj, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.proj, check=True, capture_output=True)
        with open(os.path.join(self.proj, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 42\n")
        ov = checkpoints.git_overview(self.proj)
        self.assertTrue(ov["is_git"])
        self.assertIn("app.py", ov["status"])
        self.assertIn("+x = 42", ov["diff"])

    def test_coding_agent_modes_registered_and_review_is_readonly(self):
        for m in ("plan", "autonomous", "review", "default"):
            self.assertIn(m, code_agent.MODES)
        # В review mode список инструментов не должен включать write_file / edit_file
        ro_tools = [t["function"]["name"] for t in local_code._tool_definitions(writable=False)]
        self.assertNotIn("write_file", ro_tools)
        self.assertNotIn("edit_file", ro_tools)

        with mock.patch.object(local_llm, "chat", return_value={"message": {"content": "Проверка пройдена."}}):
            res = local_code.run("Проверь код", self.proj, "review", [])
            self.assertTrue(res["ok"])
            self.assertEqual(res["edited"], [])


if __name__ == "__main__":
    unittest.main()
