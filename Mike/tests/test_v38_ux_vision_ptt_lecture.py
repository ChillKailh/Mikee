"""v38 tests: fastest Vision auto-fallback, lecture Recorder/RecordingStudio fix, PTT hold-to-talk, F9/F10, Claude Code UI."""
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)


class TestV38VisionAutoFallback(unittest.TestCase):
    def setUp(self):
        import local_llm
        local_llm._NON_VISION_MODELS.clear()

    def tearDown(self):
        import local_llm
        local_llm._NON_VISION_MODELS.clear()

    def test_vision_chat_auto_selects_fastest_installed_vision_model(self):
        import local_llm

        installed = [
            {"name": "qwen3.5:9b-q4_K_M", "size_bytes": 6_600_000_000, "supports_vision": True},
            {"name": "qwen3.5:4b", "size_bytes": 3_300_000_000, "supports_vision": True},
            {"name": "qwen3.5:4b-q4km", "size_bytes": 2_700_000_000, "supports_vision": True},
        ]
        calls = []

        def fake_chat(messages, **kwargs):
            m = kwargs.get("model")
            calls.append(m)
            if m == "qwen3.5:4b-q4km":
                raise local_llm.LocalModelError("image input is not supported - missing mmproj")
            return {"message": {"content": f"Экран распознан моделью {m}"}}

        with tempfile.TemporaryDirectory() as tmp:
            img = os.path.join(tmp, "shot.png")
            with open(img, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\nfake")
            used = {}
            with (
                mock.patch.object(local_llm, "list_models_detailed", return_value=installed),
                mock.patch.object(local_llm, "chat", side_effect=fake_chat),
            ):
                ans = local_llm.vision_chat(
                    "Что на экране?", "Система", img,
                    model="qwen3.5:4b-q4km", used_model_out=used,
                )
        self.assertIn("qwen3.5:4b", ans)
        self.assertEqual(used.get("model"), "qwen3.5:4b")
        self.assertEqual(calls, ["qwen3.5:4b-q4km", "qwen3.5:4b"])
        self.assertIn("qwen3.5:4b-q4km", local_llm._NON_VISION_MODELS)


class TestV38LectureRecordingFix(unittest.TestCase):
    def test_recording_studio_starts_stops_and_lists_lecture_wav(self):
        import lecture
        import recording_studio

        class FakeDev:
            class _Rec:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def record(self, numframes=8000):
                    import time
                    time.sleep(0.02)
                    return np.full((numframes, 1), 0.1, dtype=np.float32)

            def recorder(self, samplerate=16000, channels=1, blocksize=8000):
                return self._Rec()

        fake_sc = mock.MagicMock()
        fake_sc.default_microphone.return_value = FakeDev()

        with tempfile.TemporaryDirectory() as tmp:
            studio = recording_studio.RecordingStudio(vault_dir=tmp)
            with mock.patch.dict(sys.modules, {"soundcard": fake_sc}):
                st_start = studio.start(mode="lecture", include_system_audio=False)
                self.assertTrue(st_start["ok"], st_start)
                self.assertTrue(st_start["recording"])
                mk = studio.add_marker("Теорема 1")
                self.assertTrue(mk["ok"])
                import time
                time.sleep(0.08)
                st_stop = studio.stop()
            self.assertTrue(st_stop["ok"], st_stop)
            self.assertTrue(os.path.isfile(st_stop["audio_path"]))
            self.assertTrue(st_stop["audio_path"].startswith(tmp))
            meta_file = os.path.splitext(st_stop["audio_path"])[0] + ".json"
            self.assertTrue(os.path.isfile(meta_file))
            recs = studio.list_recordings()
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["mode"], "lecture")
            self.assertEqual(len(recs[0]["markers"]), 2)
        # Ensure lecture.Recorder still works with zero args (backward compatibility)
        r_compat = lecture.Recorder()
        self.assertTrue(bool(r_compat.out_dir))


class TestV38PttHoldAndClaudeUiContract(unittest.TestCase):
    def test_ui_html_has_clickable_thinking_chip_and_claude_hold_to_talk(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as fh:
            html = fh.read()
        for token in (
            'id="statusChip"',
            'onclick="jumpToThinkingChat()"',
            'id="pttMicBtn"',
            'onpointerdown="startHoldVoice(event)"',
            'onpointerup="stopHoldVoice(event)"',
            "insertTextIntoPrompt",
            "showClaudeThinkingIndicator",
            "onSendOrStopClick",
            "ws_hotkey_status",
        ):
            self.assertIn(token, html, f"Missing UI token: {token}")

    def test_ui_api_exposes_ptt_hold_and_hotkey_status(self):
        import ast
        with open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        methods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "Api":
                methods = {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
        for req in ("ptt_hold_start", "ptt_hold_stop", "ws_hotkey_status"):
            self.assertIn(req, methods)


if __name__ == "__main__":
    unittest.main()
