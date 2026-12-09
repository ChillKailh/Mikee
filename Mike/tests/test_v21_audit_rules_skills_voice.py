"""Аудит-тесты v21: активные правила/навыки в чате, синхронизация и удаление кастомных коннекторов, тест голоса Джарвиса, 0 битых DOM ID в ui.html."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import catalog_presets  # noqa: E402
import config  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV21AuditRulesSkillsVoice(unittest.TestCase):
    def test_01_ui_html_has_zero_missing_dom_ids_and_api_methods(self):
        html = Path(MIKE_DIR, "ui.html").read_text(encoding="utf-8")
        ui_py = Path(MIKE_DIR, "ui.py").read_text(encoding="utf-8")

        ids_defined = set(re.findall(r'\bid=["\']([^"\']+)["\']', html))
        ids_used = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', html))
        self.assertEqual(sorted(ids_used - ids_defined), [], "Missing DOM IDs in ui.html")

        py_methods = set(re.findall(r"def (\w+)\(", ui_py))
        js_calls = set(re.findall(r"api\(\)\.(\w+)\(", html))
        self.assertEqual(sorted(js_calls - py_methods), [], "Missing Python API methods")

    def test_02_active_rules_and_skills_injected_into_chat_context(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "cat.json")
            catalog_presets.add_custom_rule("Тест-правило", "Описание", "ВСЕГДА_ОТВЕЧАЙ_С_МАРКЕРОМ_V21", state_file=st)
            old_sf = catalog_presets._STATE_FILE
            try:
                catalog_presets._STATE_FILE = st
                ctx = workspace_bridge.build_chat_context(question="Привет")
                self.assertIn("ВСЕГДА_ОТВЕЧАЙ_С_МАРКЕРОМ_V21", ctx.get("system_extra", ""))
            finally:
                catalog_presets._STATE_FILE = old_sf

    def test_03_custom_connector_syncs_to_mcp_servers_and_deletes_cleanly(self):
        old_mcp = config.MCP_SERVERS
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "cat.json")
            try:
                res = catalog_presets.add_custom_connector(
                    "Git Audit MCP", "Проверка git", "uvx", args=["mcp-server-git"], state_file=st
                )
                self.assertTrue(res["ok"])
                cid = res["connector"]["id"]
                names = [s.get("name") for s in (config.MCP_SERVERS or {}).get("servers", [])]
                self.assertIn(cid, names)

                dres = catalog_presets.delete_custom_item("mcp", cid, state_file=st)
                self.assertTrue(dres["ok"])
                names_after = [s.get("name") for s in (config.MCP_SERVERS or {}).get("servers", [])]
                self.assertNotIn(cid, names_after)
            finally:
                config.MCP_SERVERS = old_mcp

    def test_04_voice_test_and_ruslan_buttons_wired(self):
        html = Path(MIKE_DIR, "ui.html").read_text(encoding="utf-8")
        self.assertIn("testMikeVoiceNow()", html)
        self.assertIn("installRuslanBaritone()", html)
        self.assertIn("ws_test_voice", html)
        self.assertIn("ws_install_piper_voice", html)



    def test_custom_connector_passes_mcp_validation_and_startup_sync(self):
        import catalog_presets
        import config
        import mcp_connectors

        orig_mcp = getattr(config, "MCP_SERVERS", None)
        cid = None
        try:
            res = catalog_presets.add_custom_connector(
                name="Docker Helper",
                description="Управление контейнерами docker",
                command="npx",
                args=["-y", "@modelcontextprotocol/server-docker"],
            )
            self.assertTrue(res.get("ok"))
            cid = (res.get("connector") or {}).get("id") or res.get("id")
            # Must pass strict mcp_connectors validation AND match prompt keywords!
            matched = mcp_connectors.matching_servers(config.MCP_SERVERS, "покажи контейнеры docker")
            names = [s["name"] for s in matched]
            self.assertIn(cid, names)
            # Clear config.MCP_SERVERS and verify startup sync restores it
            config.MCP_SERVERS = {"servers": []}
            catalog_presets.sync_active_connectors()
            names_after = [s["name"] for s in (config.MCP_SERVERS or {}).get("servers", [])]
            self.assertIn(cid, names_after)
        finally:
            if cid:
                catalog_presets.delete_custom_item("mcp", cid)
            config.MCP_SERVERS = orig_mcp

    def test_piper_model_path_accepts_full_catalog_id(self):
        import config
        import pathlib
        import tempfile
        import tts

        orig_voice = getattr(config, "VOICE", "dmitri")
        orig_dir = tts.VOICES_DIR
        try:
            with tempfile.TemporaryDirectory() as td:
                tts.VOICES_DIR = td
                ruslan = pathlib.Path(td) / "ru_RU-ruslan-medium.onnx"
                dmitri = pathlib.Path(td) / "ru_RU-dmitri-medium.onnx"
                ruslan.write_bytes(b"fake")
                dmitri.write_bytes(b"fake")
                config.VOICE = "ru_RU-ruslan-medium"
                self.assertEqual(tts._piper_model_path("ru"), str(ruslan))
                config.VOICE = "ruslan"
                self.assertEqual(tts._piper_model_path("ru"), str(ruslan))
        finally:
            config.VOICE = orig_voice
            tts.VOICES_DIR = orig_dir

    def test_install_piper_voice_calls_download_piper_voice(self):
        import tts
        import workspace_bridge
        from unittest import mock

        with mock.patch.object(tts, "download_piper_voice", return_value={"ok": True}) as m_dl:
            with mock.patch("settings.save"):
                res = workspace_bridge.install_piper_voice("ru_RU-ruslan-medium")
                self.assertTrue(res.get("ok"))
                m_dl.assert_called_once_with("ru_RU-ruslan-medium", explicit_consent=True)


if __name__ == "__main__":
    unittest.main()
