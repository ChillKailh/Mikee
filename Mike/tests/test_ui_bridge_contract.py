"""Тесты контракта UI (ui.html/quick.html/overlay.html -> ui.Api) и workspace_bridge."""
import ast
import os
import re
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestUiBridgeContract(unittest.TestCase):
    def test_all_js_api_calls_exist_on_ui_api_class(self):
        tree = ast.parse(open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8").read())
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        python_methods = {
            n.name for n in api_cls.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        html = "\n".join(
            open(os.path.join(MIKE_DIR, fn), encoding="utf-8").read()
            for fn in ("ui.html", "quick.html", "overlay.html")
        )
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", html))
        js_calls.update(re.findall(r"window\.pywebview\.api\.([A-Za-z_]\w*)", html))
        self.assertTrue(js_calls)
        self.assertEqual(js_calls - python_methods, set())

    def test_ui_html_has_no_jarvis_or_mikee_assistant_branding(self):
        html = open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8").read()
        self.assertNotIn("Джарвис", html)
        self.assertNotIn("Jarvis", html)
        self.assertIn("Mike", html)

    def test_workspace_bridge_file_save_and_terminal_require_consent(self):
        with tempfile.TemporaryDirectory() as d:
            denied_save = workspace_bridge.save_project_file(d, "a.py", "x = 1", explicit_consent=False)
            self.assertFalse(denied_save["ok"])

            ok_save = workspace_bridge.save_project_file(d, "a.py", "x = 1\n", explicit_consent=True)
            self.assertTrue(ok_save["ok"])
            read_res = workspace_bridge.read_project_file(d, "a.py")
            self.assertTrue(read_res["ok"])
            self.assertEqual(read_res["content"], "x = 1\n")

            denied_term = workspace_bridge.run_terminal_command(d, "echo hi", explicit_consent=False)
            self.assertFalse(denied_term["ok"])
            ok_term = workspace_bridge.run_terminal_command(d, "echo hi", explicit_consent=True)
            self.assertTrue(ok_term["ok"])
            self.assertIn("hi", ok_term["stdout"])


    def test_all_ui_html_script_blocks_have_valid_js_syntax(self):
        import shutil
        import subprocess
        node_bin = shutil.which("node")
        for fn in ("ui.html", "quick.html", "overlay.html"):
            p = os.path.join(MIKE_DIR, fn)
            if not os.path.isfile(p):
                continue
            html = open(p, encoding="utf-8").read()
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
            for idx, sc in enumerate(scripts):
                # Базовая кроссплатформенная проверка на незакрытые onclick="..." внутри двойных кавычек JS
                self.assertNotIn('onclick="applySelfImproveUi(', sc.replace('`', '')) if "`" not in sc else None
                if node_bin:
                    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                        f.write(sc)
                        tmp = f.name
                    try:
                        res = subprocess.run([node_bin, "--check", tmp], capture_output=True, text=True, timeout=15)
                        self.assertEqual(res.returncode, 0, f"JS syntax error in {fn} script#{idx}: {res.stderr}")
                    finally:
                        os.unlink(tmp)


    def test_vision_model_setting_exposed_and_persisted(self):
        from unittest import mock
        import config
        import local_llm
        import settings

        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn('"OLLAMA_VISION_MODEL"', html)
        self.assertIn("OLLAMA_VISION_MODEL", settings.SCHEMA)

        orig_file = settings.SETTINGS_FILE
        orig_vision = config.OLLAMA_VISION_MODEL
        orig_alias = config.VISION_MODEL
        try:
            with tempfile.TemporaryDirectory() as tmp:
                settings.SETTINGS_FILE = os.path.join(tmp, "settings.json")
                with (
                    mock.patch.object(
                        local_llm, "list_models", return_value=["qwen3.5:9b-q4_K_M", "qwen3.5:4b", "qwen3.5:4b-q4km"]
                    ),
                    mock.patch.object(settings, "audio_devices_list", return_value=[]),
                    mock.patch.object(settings, "autostart_enabled", return_value=False),
                ):
                    items = settings.current()
                    vis = next(i for i in items if i["key"] == "OLLAMA_VISION_MODEL")
                    self.assertEqual(vis["kind"], "choice")
                    opt_vals = [o["value"] for o in vis["options"]]
                    self.assertIn("qwen3.5:4b", opt_vals)
                    self.assertIn("qwen3.5:9b-q4_K_M", opt_vals)

                need_restart = settings.save({"OLLAMA_VISION_MODEL": "qwen3.5:4b"})
                self.assertFalse(need_restart)
                self.assertEqual(config.OLLAMA_VISION_MODEL, "qwen3.5:4b")
                self.assertEqual(config.VISION_MODEL, "qwen3.5:4b")

                config.OLLAMA_VISION_MODEL = "qwen3.5:4b-q4km"
                config.VISION_MODEL = "qwen3.5:4b-q4km"
                settings.apply()
                self.assertEqual(config.OLLAMA_VISION_MODEL, "qwen3.5:4b")
                self.assertEqual(config.VISION_MODEL, "qwen3.5:4b")
        finally:
            settings.SETTINGS_FILE = orig_file
            config.OLLAMA_VISION_MODEL = orig_vision
            config.VISION_MODEL = orig_alias


if __name__ == "__main__":
    unittest.main()
