"""Тесты двуязычного голоса/TTS, 3-уровневого управления Windows, Chrome и локального Vision."""
import os
import sys
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import chrome_control  # noqa: E402
import computer_control  # noqa: E402
import tts  # noqa: E402
import vision  # noqa: E402


class TestVoiceControlChromeVision(unittest.TestCase):
    def test_tts_local_only_and_bilingual_language_detection(self):
        self.assertEqual(tts.detect_language("Привет, Mike!"), "ru")
        self.assertEqual(tts.detect_language("Hello Mike, open terminal."), "en")
        status = tts.get_tts_status()
        self.assertTrue(status["local_only"])
        self.assertIn(status["engine"], ("piper", "sapi5"))

    def test_voice_control_commands_and_bilingual_wake(self):
        import voice
        self.assertEqual(voice.parse_voice_control_command("Подожди"), "pause")
        self.assertEqual(voice.parse_voice_control_command("Продолжай"), "resume")
        self.assertEqual(voice.parse_voice_control_command("Отмени"), "cancel")
        self.assertEqual(voice.parse_voice_control_command("Остановись"), "stop")
        self.assertEqual(voice.parse_voice_control_command("stop"), "stop")

        hit_ru, cmd_ru = voice.split_bilingual_wake("Привет, Mike, открой терминал")
        self.assertTrue(hit_ru)
        self.assertEqual(cmd_ru, "открой терминал")

        hit_en, cmd_en = voice.split_bilingual_wake("Hey Mike, check git status")
        self.assertTrue(hit_en)
        self.assertEqual(cmd_en, "check git status")

    def test_computer_control_3_tier_policy_and_uac(self):
        normal = computer_control.evaluate_computer_action("list_windows")
        self.assertTrue(normal["allowed"])
        self.assertEqual(normal["tier"], "normal")

        work_denied = computer_control.evaluate_computer_action("open_app", explicit_consent=False, work_grant=False)
        self.assertFalse(work_denied["allowed"])
        work_ok = computer_control.evaluate_computer_action("open_app", work_grant=True, target_app="Notepad")
        self.assertTrue(work_ok["allowed"])
        self.assertIn("Notepad", work_ok["warning"])

        crit_denied = computer_control.evaluate_computer_action("delete_data", explicit_consent=False, work_grant=True)
        self.assertFalse(crit_denied["allowed"])
        self.assertTrue(crit_denied["requires_confirmation"])
        crit_ok = computer_control.evaluate_computer_action("delete_data", explicit_consent=True)
        self.assertTrue(crit_ok["allowed"])

        uac_denied = computer_control.request_uac_elevation_plan("setup.exe", reason="Установка драйвера", explicit_consent=False)
        self.assertFalse(uac_denied["allowed"])

    def test_chrome_control_isolated_by_default_and_blocks_private_urls(self):
        with mock.patch.object(chrome_control, "find_chrome_executable", return_value="/usr/bin/google-chrome"):
            plan = chrome_control.build_launch_command("https://example.com")
            self.assertTrue(plan["ok"])
            self.assertTrue(plan["isolated"])

            auth_denied = chrome_control.build_launch_command("https://example.com", use_existing_session=True, explicit_consent=False)
            self.assertFalse(auth_denied["ok"])

            ssrf_denied = chrome_control.build_launch_command("http://127.0.0.1:8080")
            self.assertFalse(ssrf_denied["ok"])

    def test_vision_capture_indicator_stop_and_no_auto_download(self):
        self.assertFalse(vision.start_capture("continuous", manual_consent=False)["ok"])
        started = vision.start_capture("continuous", manual_consent=True)
        self.assertTrue(started["ok"])
        self.assertTrue(vision.is_capturing())
        stopped = vision.stop_capture()
        self.assertFalse(stopped["capturing"])
        self.assertFalse(vision.is_capturing())

        with mock.patch.object(vision.local_llm, "list_models_detailed", return_value=[{"name": "qwen3.5:4b", "supports_vision": False}]):
            res = vision.analyze_screen("Что на экране?", image_path="fake.png")
            self.assertFalse(res["ok"])
            self.assertIn("не скачиваются", res["error"])


if __name__ == "__main__":
    unittest.main()
