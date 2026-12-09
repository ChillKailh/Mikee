"""Тесты v20: имя и память в чате, реальные названия моделей без Qwen3.5 2B, 2-колоночные Настройки с поиском, кнопки Подтвердить/Отклонить."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import settings  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV20ClaudeSettingsApprovalMemory(unittest.TestCase):
    def test_01_chat_context_includes_user_name(self):
        old_name = config.USER_NAME
        try:
            config.USER_NAME = "Егор"
            ctx = workspace_bridge.build_chat_context(question="Как меня зовут?")
            sys_extra = ctx.get("system_extra") or ""
            self.assertIn("Егор", sys_extra)
        finally:
            config.USER_NAME = old_name

    def test_02_no_phantom_qwen_2b_in_settings(self):
        labels_map = getattr(settings, "LABELS", {})
        labels = [str(labels_map.get(k, "")) for k in ("fast", "default", "deep")]
        self.assertFalse(any("2B" in lb for lb in labels), f"Unexpected phantom 2B model in {labels}")
        self.assertTrue(any(config.OLLAMA_MODELS["fast"] in lb for lb in labels))

    def test_03_claude_settings_search_and_approval_buttons_in_ui(self):
        html = Path(MIKE_DIR, "ui.html").read_text(encoding="utf-8")
        self.assertIn("settingsSearchInput", html)
        self.assertIn("filterSettingsView()", html)
        self.assertIn("claude-settings-shell", html)
        self.assertIn("claude-approval-bar", html)
        self.assertIn("sendApprovalDecision(true", html)
        self.assertIn("sendApprovalDecision(false", html)

    def test_04_anti_cutoff_vad_defaults(self):
        self.assertGreaterEqual(config.VAD_SILENCE_SEC, 1.8)
        self.assertEqual(config.VOICE_REL_LEVEL, 0.0)


if __name__ == "__main__":
    unittest.main()
