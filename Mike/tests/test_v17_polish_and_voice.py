"""Тесты v17: голос Джарвиса + wake-word, отсутствие мигания консолей, отдельные чаты по вкладкам, стиль Claude и настройки."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import issue_watcher  # noqa: E402
import workspace_store  # noqa: E402


class TestV17PolishAndVoice(unittest.TestCase):
    def test_01_voice_wake_and_jarvis_fx_restored(self):
        self.assertTrue(config.WAKE_ENABLED)
        self.assertTrue(config.VOICE_FX)

    def test_02_separate_chat_categories_normal_cowork_coding(self):
        with tempfile.TemporaryDirectory() as td:
            st = workspace_store.WorkspaceStore(db_path=os.path.join(td, "ws.db"))
            c1 = st.create_chat("Обычный чат", category="normal")
            c2 = st.create_chat("Задача Cowork", category="cowork")
            c3 = st.create_chat("Сессия кода", category="coding")

            self.assertEqual(c1["category"], "normal")
            self.assertEqual(c2["category"], "cowork")
            self.assertEqual(c3["category"], "coding")

            self.assertEqual([c["id"] for c in st.list_chats(category="normal")], [c1["id"]])
            self.assertEqual([c["id"] for c in st.list_chats(category="cowork")], [c2["id"]])
            self.assertEqual([c["id"] for c in st.list_chats(category="coding")], [c3["id"]])

    def test_03_issue_watcher_start_ollama_button(self):
        res = issue_watcher.detect_issues(
            ollama_info={"available": False, "reachable": False, "models": []},
            resources_info={"ram_pct": 30.0},
            recent_tasks=[],
            chrome_info={},
            catalog_info={},
        )
        oll = [i for i in res["issues"] if i["id"] == "ollama_offline"]
        self.assertEqual(len(oll), 1)
        self.assertEqual(oll[0]["action"], "fix:start_ollama")
        self.assertEqual(oll[0].get("action_label"), "Запустить Ollama")

    def test_04_claude_overlay_palette_and_no_window_flags(self):
        ui_src = Path(MIKE_DIR, "ui.py").read_text(encoding="utf-8")
        self.assertIn('OVERLAY_BG = "#20201f"', ui_src)
        self.assertIn('"listening": (217, 119, 87)', ui_src)
        for fname in ("vram_guard.py", "performance.py", "vision.py", "tts.py"):
            src = Path(MIKE_DIR, fname).read_text(encoding="utf-8")
            self.assertIn("CREATE_NO_WINDOW", src, f"{fname} must pass CREATE_NO_WINDOW")

    def test_05_ui_settings_uses_kind_and_mode_category(self):
        html = Path(MIKE_DIR, "ui.html").read_text(encoding="utf-8")
        self.assertIn('const kind = it.kind || it.type || "text";', html)
        self.assertIn("function modeCategory(", html)
        self.assertIn("claude-switch", html)


if __name__ == "__main__":
    unittest.main()
