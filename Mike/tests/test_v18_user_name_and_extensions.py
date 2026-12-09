"""Тесты v18: удаление Стол 2, смена имени пользователя, понятные сгруппированные Настройки и авто-предложения расширений."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import catalog_presets  # noqa: E402
import config  # noqa: E402
import settings  # noqa: E402


class TestV18UserNameAndExtensions(unittest.TestCase):
    def test_01_desktop2_button_removed_and_settings_grouped(self):
        html = Path(MIKE_DIR, "ui.html").read_text(encoding="utf-8")
        self.assertNotIn("<span>Стол 2</span>", html)
        self.assertIn("Профиль и голос", html)
        self.assertIn("Расширенные (MCP, ключи API и конспекты)", html)
        self.assertIn("renameUserPrompt()", html)
        self.assertIn("loadAiExtensionSuggestions()", html)

    def test_02_user_name_and_voice_fx_in_settings_schema(self):
        self.assertIn("USER_NAME", settings.SCHEMA)
        self.assertIn("VOICE_FX", settings.SCHEMA)
        self.assertTrue(hasattr(config, "USER_NAME"))

    def test_03_propose_and_apply_rule_skill_connector(self):
        with tempfile.TemporaryDirectory() as td:
            st_file = os.path.join(td, "catalog.json")
            res = catalog_presets.propose_smart_extensions(project_root=td, use_llm=False, state_file=st_file)
            self.assertTrue(res["ok"])
            props = res["proposals"]
            kinds = {p["kind"] for p in props}
            self.assertEqual(kinds, {"rule", "skill", "connector"})

            for p in props:
                applied = catalog_presets.apply_proposed_extension(p, state_file=st_file)
                self.assertTrue(applied["ok"], f"Failed to apply {p['kind']}: {applied}")

            cat = catalog_presets.get_catalog(state_file=st_file)
            conn_names = [c["name"] for c in cat.get("mcp", [])]
            self.assertTrue(any("Git" in n for n in conn_names))


    def test_04_no_console_guard_hides_cli_preserves_gui(self):
        import no_console
        from unittest import mock

        with mock.patch.object(no_console.sys, "platform", "win32"):
            kw_cli = no_console.prepare_hidden_popen_kwargs(["powershell", "-Command", "echo 1"], {})
            self.assertTrue(kw_cli.get("creationflags", 0) & 0x08000000)

            kw_gui = no_console.prepare_hidden_popen_kwargs(["explorer.exe", "/select,C:\\a.txt"], {})
            self.assertEqual(kw_gui.get("creationflags", 0), 0)

if __name__ == "__main__":
    unittest.main()
