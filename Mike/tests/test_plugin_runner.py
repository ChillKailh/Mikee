"""Регрессионные проверки изолированного worker для Python-плагинов."""
import json
import os
import subprocess
import sys
import tempfile
import unittest


MIKE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(MIKE_DIR, "mike", "plugin_runner.py")


class TestPluginRunnerProtocol(unittest.TestCase):
    def _run_worker(self, path, root, text="проверь"):
        payload = json.dumps({"path": path, "root": root, "text": text}, ensure_ascii=False)
        return subprocess.run(
            [sys.executable, WORKER],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            cwd=MIKE_DIR,
        )

    def test_plugin_output_cannot_corrupt_json_protocol(self):
        with tempfile.TemporaryDirectory() as root:
            plugin = os.path.join(root, "sample.py")
            with open(plugin, "w", encoding="utf-8") as stream:
                stream.write(
                    "import sys\n"
                    "def run(text):\n"
                    "    print('plugin stdout')\n"
                    "    print('plugin stderr', file=sys.stderr)\n"
                    "    return 'получено: ' + text\n"
                )

            process = self._run_worker(plugin, root, "русский текст")

        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(
            json.loads(process.stdout),
            {"ok": True, "result": "получено: русский текст"},
        )

    def test_worker_rejects_plugin_outside_configured_root(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            plugin = os.path.join(outside, "outside.py")
            with open(plugin, "w", encoding="utf-8") as stream:
                stream.write("def run(text):\n    return 'must not run'\n")

            process = self._run_worker(plugin, root)

        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(
            json.loads(process.stdout),
            {"ok": False, "error": "ValueError"},
        )


if __name__ == "__main__":
    unittest.main()
