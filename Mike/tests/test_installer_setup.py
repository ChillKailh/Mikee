"""Тесты мастера первоначальной настройки и установщика Mike."""
import os
import sys
import tempfile
import unittest
from unittest import mock

INSTALLER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "installer"))
if INSTALLER_DIR not in sys.path:
    sys.path.insert(0, INSTALLER_DIR)

import mike_setup  # noqa: E402


class TestInstallerSetup(unittest.TestCase):
    def test_diagnose_environment_never_auto_downloads_models(self):
        with mock.patch.object(mike_setup.local_llm, "check_ollama_status", return_value={
            "available": False, "model_names": [], "error": "offline",
        }):
            diag = mike_setup.diagnose_environment()
            self.assertFalse(diag["auto_download_models"])
            self.assertIn("ollama.com", diag["ollama_download_url"])

    def test_apply_wizard_choices_persists_models_and_silent_startup(self):
        cfg = mike_setup.config
        saved_models = dict(cfg.OLLAMA_MODELS)
        saved_attrs = {
            k: getattr(cfg, k)
            for k in ("OLLAMA_MODEL", "OLLAMA_VISION_MODEL", "CODE_MODEL", "TTS_ENGINE", "WAKE_ENABLED", "SILENT_STARTUP", "VOICE_LANG")
            if hasattr(cfg, k)
        }
        try:
            with tempfile.TemporaryDirectory() as d:
                sf = os.path.join(d, "settings.json")
                res = mike_setup.apply_wizard_choices(
                    fast_model="qwen3.5:2b-q4_K_M",
                    default_model="qwen3.5:4b-q4_K_M",
                    deep_model="qwen3.5:9b-q4_K_M",
                    tts_engine="piper",
                    voice_activation="wake",
                    voice_lang="ru",
                    settings_file=sf,
                )
                self.assertTrue(res["ok"])
                self.assertTrue(res["saved"]["SILENT_STARTUP"])
                self.assertEqual(res["saved"]["OLLAMA_DEEP_MODEL"], "qwen3.5:9b-q4_K_M")
        finally:
            cfg.OLLAMA_MODELS.clear()
            cfg.OLLAMA_MODELS.update(saved_models)
            for k, v in saved_attrs.items():
                setattr(cfg, k, v)

    def test_installer_files_present_and_preserve_user_data(self):
        self.assertTrue(os.path.isfile(os.path.join(INSTALLER_DIR, "mike.spec")))
        self.assertTrue(os.path.isfile(os.path.join(INSTALLER_DIR, "build_installer.ps1")))
        iss = open(os.path.join(INSTALLER_DIR, "mike_installer.iss"), encoding="utf-8").read()
        self.assertIn("Mike-Setup", iss)
        self.assertIn("сохраняются при удалении", iss)


if __name__ == "__main__":
    unittest.main()
