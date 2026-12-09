"""Тесты каталога и загрузчика локальных голосов Piper и голосовых команд управления."""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike"))

import config
import tts
try:
    import voice
except ImportError:
    voice = None


class _FakeResponse:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestPiperCatalogAndVoiceControl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_net = config.NETWORK_ENABLED
        config.NETWORK_ENABLED = True

    def tearDown(self):
        config.NETWORK_ENABLED = self._orig_net
        self.tmp.cleanup()

    def test_piper_catalog_lists_ru_and_en_with_transparency(self):
        cat = tts.list_piper_catalog(voices_dir=self.tmp.name)
        langs = {v["lang"] for v in cat}
        self.assertIn("ru", langs)
        self.assertIn("en", langs)
        for item in cat:
            self.assertFalse(item["installed"])
            self.assertTrue(item["model_url"].startswith("https://"))
            self.assertTrue(item["config_url"].startswith("https://"))
            self.assertGreater(item["size_mb"], 0)
            self.assertTrue(item["source"])

    def test_piper_download_guards_and_atomic_save(self):
        # Без явного согласия — fail-closed
        r_no = tts.download_piper_voice("ru_RU-dmitri-medium", explicit_consent=False, voices_dir=self.tmp.name)
        self.assertFalse(r_no["ok"])

        # При отключённой сети — отказ
        config.NETWORK_ENABLED = False
        r_net = tts.download_piper_voice("ru_RU-dmitri-medium", explicit_consent=True, voices_dir=self.tmp.name)
        self.assertFalse(r_net["ok"])
        config.NETWORK_ENABLED = True

        # Неизвестный ID — отказ
        r_bad = tts.download_piper_voice("nonexistent-voice", explicit_consent=True, voices_dir=self.tmp.name)
        self.assertFalse(r_bad["ok"])

        # Успешная загрузка с явным согласием
        with mock.patch("urllib.request.urlopen", side_effect=[_FakeResponse(b"ONNXDATA"), _FakeResponse(b'{"sample_rate":22050}')]):
            r_ok = tts.download_piper_voice("ru_RU-dmitri-medium", explicit_consent=True, voices_dir=self.tmp.name)
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertEqual(len(r_ok["files"]), 2)
        cat_after = tts.list_piper_catalog(voices_dir=self.tmp.name)
        dmitri = next(v for v in cat_after if v["id"] == "ru_RU-dmitri-medium")
        self.assertTrue(dmitri["installed"])

    @unittest.skipIf(voice is None, 'sounddevice недоступен в этом окружении (нужен Windows)')
    def test_voice_control_commands_ru_and_en(self):
        self.assertEqual(voice.parse_voice_control_command("подожди"), "pause")
        self.assertEqual(voice.parse_voice_control_command("продолжай"), "resume")
        self.assertEqual(voice.parse_voice_control_command("отмени"), "cancel")
        self.assertEqual(voice.parse_voice_control_command("остановись"), "stop")
        self.assertEqual(voice.parse_voice_control_command("wait"), "pause")
        self.assertEqual(voice.parse_voice_control_command("continue"), "resume")
        self.assertEqual(voice.parse_voice_control_command("cancel"), "cancel")
        self.assertEqual(voice.parse_voice_control_command("stop"), "stop")


if __name__ == "__main__":
    unittest.main()
