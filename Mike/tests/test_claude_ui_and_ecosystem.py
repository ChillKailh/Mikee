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
            "What's up next, Leon?",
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



class TestSixRoadmapUpgrades(unittest.TestCase):
    def test_custom_pc_mode_and_game_auto_trigger(self):
        with tempfile.TemporaryDirectory() as d:
            mf = os.path.join(d, "pc_modes.json")
            res = pc_modes.save_mode({
                "name": "Стрим",
                "close_processes": ["telegram.exe"],
                "launch_apps": ["obs64"],
                "windows_theme": "dark",
                "unload_llm_vram": True,
            }, modes_file=mf)
            self.assertTrue(res["ok"])
            mid = res["mode"]["id"]
            self.assertTrue(any(m["id"] == mid for m in pc_modes.list_modes(modes_file=mf)))
            self.assertTrue(pc_modes.delete_mode(mid, modes_file=mf)["ok"])
            self.assertFalse(pc_modes.delete_mode("work", modes_file=mf)["ok"])

        gt = pc_modes.GameAutoTrigger(["cs2.exe"])
        with mock.patch.object(pc_modes.local_llm, "unload_model", return_value={"ok": True}) as m_u:
            r1 = gt.check_once({"explorer.exe", "cs2.exe"})
            r2 = gt.check_once({"explorer.exe", "cs2.exe"})
        self.assertTrue(r1["triggered"])
        self.assertFalse(r2["triggered"])
        m_u.assert_called_once()

    def test_hotkey_ptt_parser_and_status(self):
        import hotkey_ptt
        self.assertIsNotNone(hotkey_ptt.parse_hotkey("Alt+M"))
        self.assertIsNotNone(hotkey_ptt.parse_hotkey("Ctrl+Space"))
        self.assertIsNone(hotkey_ptt.parse_hotkey("Invalid+Key"))
        ptt = hotkey_ptt.PushToTalkHotkey("Alt+M")
        st = ptt.status()
        self.assertEqual(st["hotkey"], "Alt+M")
        self.assertIn("Ctrl+Space", st["supported_hotkeys"])

    def test_background_browser_search_uses_cdp(self):
        import chrome_control
        with mock.patch.object(chrome_control, "cdp_is_running", return_value=True),                 mock.patch.object(chrome_control, "new_tab", return_value={"ok": True}),                 mock.patch.object(chrome_control, "extract_page_text", return_value={"ok": True, "title": "Python Docs", "url": "https://docs.python.org", "text": "Python 3.13"}):
            res = chrome_control.background_browser_search("python 3.13", explicit_consent=True, wait_sec=0.0)
        self.assertTrue(res["ok"])
        self.assertIn("Python 3.13", res["text"])

    def test_issue_watcher_apply_fix_eco_and_vram(self):
        saved_wake = config.WAKE_ENABLED
        saved_prof = config.PERFORMANCE_PROFILE
        try:
            with tempfile.TemporaryDirectory() as d:
                sf = os.path.join(d, "settings.json")
                denied = issue_watcher.apply_fix("apply_eco_settings", explicit_consent=False, settings_file=sf)
                self.assertFalse(denied["ok"])
                ok = issue_watcher.apply_fix("apply_eco_settings", explicit_consent=True, settings_file=sf)
                self.assertTrue(ok["ok"])
                saved = json.loads(Path(sf).read_text(encoding="utf-8"))
                self.assertFalse(saved["WAKE_ENABLED"])
                self.assertEqual(saved["PERFORMANCE_PROFILE"], "eco")
        finally:
            config.WAKE_ENABLED = saved_wake
            config.PERFORMANCE_PROFILE = saved_prof

    def test_self_authoring_rules_and_custom_skill_import(self):
        with tempfile.TemporaryDirectory() as d:
            sf = os.path.join(d, "customize.json")
            prompt = catalog_presets.get_active_rules_prompt(state_file=sf)
            self.assertIn("Создание навыков и правил", prompt)
            self.assertIn("catalog_presets.add_custom_skill", prompt)

            md_path = os.path.join(d, "SKILL.md")
            Path(md_path).write_text("---\nname: FastAPI Helper\ndescription: Помощник FastAPI\n---\nИспользуй Pydantic v2.", encoding="utf-8")
            imp = catalog_presets.import_markdown_file("skills", md_path, state_file=sf)
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["item"]["name"], "FastAPI Helper")
            self.assertIn("Pydantic v2", catalog_presets.get_active_rules_prompt(state_file=sf))

            del_res = catalog_presets.delete_custom_item("skills", imp["item"]["id"], state_file=sf)
            self.assertTrue(del_res["ok"])

    def test_installer_spec_includes_all_new_modules(self):
        spec = (MIKE_DIR.parent / "installer" / "mike.spec").read_text(encoding="utf-8")
        for mod in ("catalog_presets", "issue_watcher", "pc_modes", "hotkey_ptt", "agent_orchestrator", "study_engine", "mike_helpers"):
            self.assertIn(f'"{mod}"', spec)



class TestLlmPowerBoosters(unittest.TestCase):
    def test_effort_level_and_think_flag(self):
        import local_llm
        saved = config.EFFORT_LEVEL
        captured = {}

        class _FakeResp:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a):
                return json.dumps({"message": {"content": "done"}}).encode("utf-8")

        def _fake_urlopen(req, timeout=None):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        try:
            self.assertFalse(local_llm.set_effort_level("invalid")["ok"])
            r = local_llm.set_effort_level("high")
            self.assertTrue(r["ok"])
            self.assertTrue(r["think_enabled"])
            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                local_llm._chat_unlocked([{"role": "user", "content": "x"}], model="qwen3.5:9b-q4_K_M")
            self.assertTrue(captured["body"]["think"])

            local_llm.set_effort_level("low")
            with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                local_llm._chat_unlocked([{"role": "user", "content": "x"}], model="qwen3.5:4b-q4km")
            self.assertFalse(captured["body"]["think"])
            self.assertLessEqual(captured["body"]["options"]["num_ctx"], 3072)
        finally:
            config.EFFORT_LEVEL = saved

    def test_architect_coder_pipeline_splits_models(self):
        import agent_orchestrator
        called_models = []

        def fake_chat(messages, tools=None, model=None, **kwargs):
            called_models.append(model)
            if len(called_models) == 1:
                return {"message": {"content": '{"plan": [{"title": "Шаг 1", "goal": "Сделай A"}]}'}}
            return {"message": {"content": "Готово!"}}

        orch = agent_orchestrator.AgentOrchestrator(project_root="", chat_fn=fake_chat)
        res = orch.run_architect_coder_pipeline(
            "Тестовая задача",
            architect_model="qwen3.5:9b-q4_K_M",
            coder_model="qwen3.5:4b-q4km",
            allow_mutations=False,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["architect_model"], "qwen3.5:9b-q4_K_M")
        self.assertEqual(res["coder_model"], "qwen3.5:4b-q4km")
        self.assertEqual(called_models[0], "qwen3.5:9b-q4_K_M")
        self.assertEqual(called_models[1], "qwen3.5:4b-q4km")

    def test_ollama_env_issue_and_autofix(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OLLAMA_FLASH_ATTENTION", None)
            os.environ.pop("OLLAMA_KV_CACHE_TYPE", None)
            det = issue_watcher.detect_issues(resources_info={"ram_pct": 20.0})
            self.assertIn("ollama_kv_cache_unoptimized", {i["id"] for i in det["issues"]})
            denied = issue_watcher.apply_fix("optimize_ollama_env", explicit_consent=False)
            self.assertFalse(denied["ok"])
            ok = issue_watcher.apply_fix("optimize_ollama_env", explicit_consent=True)
            self.assertTrue(ok["ok"])
            self.assertEqual(os.environ.get("OLLAMA_FLASH_ATTENTION"), "1")
            self.assertEqual(os.environ.get("OLLAMA_KV_CACHE_TYPE"), "q8_0")


if __name__ == "__main__":
    unittest.main()
