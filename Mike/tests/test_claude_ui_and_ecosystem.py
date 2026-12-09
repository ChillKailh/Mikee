"""Тесты нового Claude Code UI, каталога навыков/правил/MCP, Issue Watcher, режимов ПК и статистики."""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MIKE_DIR = Path(__file__).resolve().parent.parent / "mike"
if str(MIKE_DIR) not in sys.path:
    sys.path.insert(0, str(MIKE_DIR))

import catalog_presets  # noqa: E402
import config  # noqa: E402
import issue_watcher  # noqa: E402
import pc_modes  # noqa: E402
import workspace_store  # noqa: E402


class TestCatalogPresets(unittest.TestCase):
    def test_catalog_toggle_and_active_prompt(self):
        saved_mcp = dict(getattr(config, "MCP_SERVERS", {"servers": []}))
        try:
            with tempfile.TemporaryDirectory() as d:
                sf = os.path.join(d, "customize_state.json")
                cat = catalog_presets.get_catalog(state_file=sf)
                self.assertGreaterEqual(len(cat["skills"]), 5)
                self.assertGreaterEqual(len(cat["rules"]), 4)
                self.assertGreaterEqual(len(cat["mcp"]), 6)

                # По умолчанию включён Issue Watcher и Python+Windows правила
                prompt = catalog_presets.get_active_rules_prompt(state_file=sf)
                self.assertIn("Активные правила Mike", prompt)
                self.assertIn("WinError 32", prompt)
                self.assertIn("Наблюдатель недочётов", prompt)

                # Включаем MCP Git и проверяем синхронизацию в config.MCP_SERVERS
                res = catalog_presets.toggle_preset("mcp", "mcp_git", True, state_file=sf)
                self.assertTrue(res["ok"])
                names = [s["name"] for s in config.MCP_SERVERS.get("servers", [])]
                self.assertIn("git", names)

                # Неизвестный пресет отклоняется
                bad = catalog_presets.toggle_preset("mcp", "unknown_x", True, state_file=sf)
                self.assertFalse(bad["ok"])
        finally:
            config.MCP_SERVERS = saved_mcp


class TestIssueWatcher(unittest.TestCase):
    def test_detects_ollama_ram_tasks_mcp_and_settings_issues(self):
        with tempfile.TemporaryDirectory() as d:
            sf = os.path.join(d, "settings.json")
            with open(sf, "w", encoding="utf-8") as f:
                json.dump({"WAKE_ENABLED": True, "PERFORMANCE_PROFILE": "max"}, f)

            res = issue_watcher.detect_issues(
                ollama_info={"reachable": False, "models": [], "error": "connection refused"},
                resources_info={
                    "ram_pct": 91.0,
                    "ram_available_gb": 1.2,
                    "ram_total_gb": 16.0,
                    "vram_pct": 92.0,
                    "vram_used_mb": 5600,
                    "vram_total_mb": 6144,
                },
                recent_tasks=[{"title": "Сборка проекта", "status": "failed", "error": "pytest exit 1"}],
                chrome_info={"installed": True, "cdp_running": False},
                catalog_info={
                    "mcp": [{
                        "id": "mcp_context7",
                        "name": "Context7",
                        "runtime": "npx",
                        "runtime_available": False,
                        "enabled": True,
                        "install_hint": "Install Node.js",
                    }]
                },
                settings_file=sf,
            )

        self.assertFalse(res["ok"])
        self.assertGreaterEqual(res["errors"], 1)
        self.assertGreaterEqual(res["warnings"], 3)
        ids = {i["id"] for i in res["issues"]}
        self.assertIn("ollama_offline", ids)
        self.assertIn("high_ram", ids)
        self.assertIn("high_vram", ids)
        self.assertIn("recent_failed_task", ids)
        self.assertIn("mcp_runtime_mcp_context7", ids)
        self.assertIn("wake_enabled_heavy", ids)
        self.assertIn("perf_profile_max", ids)
        # Ошибки идут первыми
        self.assertEqual(res["issues"][0]["severity"], "error")


class TestPcModesAndVirtualDesktop(unittest.TestCase):
    def test_aliases_and_game_mode_unloads_vram(self):
        self.assertEqual(pc_modes.get_mode("работа")["id"], "work")
        self.assertEqual(pc_modes.get_mode("игровой")["id"], "game")
        self.assertEqual(pc_modes.get_mode("учёба")["id"], "focus")

        with mock.patch.object(pc_modes.local_llm, "unload_model", return_value={"ok": True, "unloaded": True}) as m_unload:
            res = pc_modes.apply_mode("game", explicit_consent=False)

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "game")
        m_unload.assert_called_once()
        self.assertIn("VRAM", res["message"])

    def test_voice_commands_route_pc_modes_and_desktop2(self):
        try:
            import commands_pc
        except Exception:
            self.skipTest('Windows-only commands_pc dependencies')
        with mock.patch.object(pc_modes, "apply_mode", return_value={"ok": True, "message": "Включён «Режим работы»."}):
            out = commands_pc.pc_command("включи режим работы", explicit_consent=True)
        self.assertIn("Режим работы", out)

        with mock.patch.object(pc_modes, "virtual_desktop_action", return_value={"ok": True, "message": "Переключено на Рабочий стол 2."}):
            out2 = commands_pc.pc_command("переключи на второй рабочий стол", explicit_consent=True)
        self.assertIn("Рабочий стол 2", out2)


class TestUsageStats(unittest.TestCase):
    def test_usage_stats_from_sqlite(self):
        with tempfile.TemporaryDirectory() as d:
            store = workspace_store.WorkspaceStore(os.path.join(d, "ws.db"))
            c = store.create_chat("Сессия 1", category="coding")
            store.add_message(c["id"], "user", "Привет, помоги с Python кодом")
            store.add_message(c["id"], "assistant", "Готово! Вот решение.", model_used="qwen3.5:4b-q4km")

            st = store.get_usage_stats()
            self.assertEqual(st["sessions"], 1)
            self.assertEqual(st["messages"], 2)
            self.assertGreater(st["total_tokens"], 0)
            self.assertEqual(st["active_days"], 1)
            self.assertEqual(st["current_streak"], 1)
            self.assertEqual(st["favorite_model"], "qwen3.5:4b-q4km")
            self.assertEqual(len(st["heatmap"]), 182)


class TestClaudeUiContract(unittest.TestCase):
    def test_claude_code_elements_and_python_api_contract(self):
        html = (MIKE_DIR / "ui.html").read_text(encoding="utf-8")
        ui_py = (MIKE_DIR / "ui.py").read_text(encoding="utf-8")

        for token in (
            "Чем займёмся, Mike?",
            "New session",
            "Cowork",
            "Routines",
            "Customize",
            "Get started with Mike",
            "heatmap-grid",
            "Accept edits",
            "Desktop 2",
            "issuesDrawer",
        ):
            self.assertIn(token, html)

        py_methods = set(re.findall(r"def (\w+)\(", ui_py))
        js_calls = set(re.findall(r"api\(\)\.(\w+)\(", html))
        missing = sorted(js_calls - py_methods)
        self.assertEqual(missing, [], f"Missing Python API methods: {missing}")


if __name__ == "__main__":
    unittest.main()
