"""Тесты оптимизации нагрузки: дефолты eco, батарея, num_ctx/keep_alive, выгрузка VRAM, debounce KB и UI."""

import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

MIKE_DIR = Path(__file__).resolve().parent.parent / "mike"
if str(MIKE_DIR) not in sys.path:
    sys.path.insert(0, str(MIKE_DIR))

import config  # noqa: E402
import knowledge  # noqa: E402
import local_llm  # noqa: E402
import performance  # noqa: E402
import workspace_bridge  # noqa: E402


class TestPerfDefaults(unittest.TestCase):
    def test_low_load_config_defaults(self):
        self.assertFalse(config.WAKE_ENABLED)
        self.assertEqual(config.PERFORMANCE_PROFILE, "eco")
        self.assertEqual(config.OLLAMA_MODELS["fast"], "qwen3.5:4b-q4km")
        self.assertEqual(config.OLLAMA_MODELS["default"], "qwen3.5:4b-q4km")
        self.assertEqual(config.OLLAMA_MODELS["deep"], "qwen3.5:9b-q4_K_M")
        self.assertEqual(config.OLLAMA_CONTEXT, 4096)
        self.assertEqual(config.CODE_OLLAMA_CONTEXT, 6144)
        self.assertEqual(config.OLLAMA_KEEP_ALIVE, "60s")
        self.assertEqual(config.KB_SYNC_DEBOUNCE_SEC, 90)


class TestBatteryAndLimits(unittest.TestCase):
    def test_battery_mode_tightens_limits_without_model_switch(self):
        calm_res = {
            "ram_pct": 30.0,
            "ram_available_gb": 11.0,
            "ram_total_gb": 16.0,
            "cpu_pct": 10.0,
            "vram_used_mb": 500,
            "vram_total_mb": 6144,
        }
        ac_lim = performance.recommend_execution_limits("max", resources=calm_res, on_battery=False)
        bat_lim = performance.recommend_execution_limits(None, resources=calm_res, on_battery=True)

        self.assertEqual(ac_lim["profile"], "max")
        self.assertEqual(ac_lim["keep_alive"], "5m")
        self.assertFalse(ac_lim["on_battery"])

        self.assertEqual(bat_lim["profile"], "eco")
        self.assertTrue(bat_lim["on_battery"])
        self.assertTrue(bat_lim["constrained"])
        self.assertEqual(bat_lim["max_parallel_agents"], 1)
        self.assertLessEqual(bat_lim["context_cap"], 4096)
        self.assertEqual(bat_lim["keep_alive"], "60s")
        self.assertNotIn("model", bat_lim)

    def test_is_on_battery_returns_bool(self):
        self.assertIsInstance(performance.is_on_battery(), bool)


class TestLocalLlmPerfAndUnload(unittest.TestCase):
    def test_chat_injects_dynamic_num_ctx_and_keep_alive(self):
        captured = {}

        class _FakeResp:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a):
                return json.dumps({"message": {"content": "ok"}}).encode("utf-8")

        def _fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        fake_limits = {
            "profile": "eco",
            "context_cap": 4096,
            "keep_alive": "60s",
        }
        with mock.patch.object(performance, "recommend_execution_limits", return_value=fake_limits), \
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res = local_llm._chat_unlocked([{"role": "user", "content": "hi"}], model="qwen3.5:4b-q4km")

        self.assertEqual(res["message"]["content"], "ok")
        self.assertEqual(captured["body"]["keep_alive"], "60s")
        self.assertEqual(captured["body"]["options"]["num_ctx"], 4096)

    def test_chat_preserves_explicit_num_ctx(self):
        captured = {}

        class _FakeResp:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a):
                return json.dumps({"message": {"content": "ok"}}).encode("utf-8")

        def _fake_urlopen(req, timeout=None):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            local_llm._chat_unlocked(
                [{"role": "user", "content": "hi"}],
                model="qwen3.5:4b-q4km",
                options={"num_ctx": 2048},
            )
        self.assertEqual(captured["body"]["options"]["num_ctx"], 2048)

    def test_unload_model_sends_keep_alive_zero(self):
        captured = {}

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp(b'{"done":true}')

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res = workspace_bridge.unload_model("qwen3.5:4b-q4km")

        self.assertTrue(res["ok"])
        self.assertTrue(res["unloaded"])
        self.assertEqual(res["model"], "qwen3.5:4b-q4km")
        self.assertEqual(captured["body"]["keep_alive"], 0)
        self.assertEqual(captured["body"]["messages"], [])


class TestKnowledgeSyncDebounce(unittest.TestCase):
    def test_sync_soon_debounces_rapid_calls(self):
        svc = knowledge.Service("m.json", "n.md", "h.json")
        with mock.patch.object(config, "KB_SYNC_DEBOUNCE_SEC", 90):
            first = svc.sync_soon()
            second = svc.sync_soon()
            forced = svc.sync_soon(force=True)
            full = svc.sync_soon(full=True)

        self.assertTrue(first)
        self.assertFalse(second)
        self.assertTrue(forced)
        self.assertTrue(full)


class TestUiPerfContract(unittest.TestCase):
    def test_ui_html_and_api_have_perf_hooks(self):
        ui_py = (MIKE_DIR / "ui.py").read_text(encoding="utf-8")
        self.assertIn("def ws_unload_model(", ui_py)
        html = (MIKE_DIR / "ui.html").read_text(encoding="utf-8")
        for token in (
            "unloadOllamaModel",
            "ws_unload_model",
            "flushStreamRender",
            "visibleMsgLimit",
            "showOlderMessages",
            "Показать ранние",
            "Выгрузить модель из VRAM",
        ):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
