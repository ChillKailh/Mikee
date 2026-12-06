"""Регрессионные проверки UTF-8 протокола worker для Python-плагинов."""
import json
import os
import subprocess
import sys
import tempfile
import unittest


MIKE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(MIKE_DIR, "mike", "plugin_runner.py")


class TestPluginRunnerProtocol(unittest.TestCase):
    def _run_worker(self, path, root, text="проверь", python_io_encoding=None):
        payload = json.dumps({"path": path, "root": root, "text": text}, ensure_ascii=False)
        env = os.environ.copy()
        if python_io_encoding:
            env["PYTHONIOENCODING"] = python_io_encoding
        return subprocess.run(
            [sys.executable, WORKER],
            input=payload.encode("utf-8"),
            capture_output=True,
            timeout=10,
            cwd=MIKE_DIR,
            env=env,
        )

    def test_plugin_output_cannot_corrupt_utf8_json_protocol(self):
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

            # Simulate Windows/legacy locale defaults: protocol bytes must remain UTF-8.
            process = self._run_worker(plugin, root, "русский текст", "cp1252")

        self.assertEqual(process.returncode, 0, process.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(
            json.loads(process.stdout.decode("utf-8")),
            {"ok": True, "result": "получено: русский текст"},
        )

    def test_invalid_utf8_request_returns_structured_utf8_error(self):
        process = subprocess.run(
            [sys.executable, WORKER],
            input=b"\xff",
            capture_output=True,
            timeout=10,
            cwd=MIKE_DIR,
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        )
        self.assertEqual(process.returncode, 0)
        self.assertEqual(
            json.loads(process.stdout.decode("utf-8")),
            {"ok": False, "error": "UnicodeDecodeError"},
        )

    def test_worker_rejects_plugin_outside_configured_root(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            plugin = os.path.join(outside, "outside.py")
            with open(plugin, "w", encoding="utf-8") as stream:
                stream.write("def run(text):\n    return 'must not run'\n")

            process = self._run_worker(plugin, root)

        self.assertEqual(process.returncode, 0, process.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(
            json.loads(process.stdout.decode("utf-8")),
            {"ok": False, "error": "ValueError"},
        )


if __name__ == "__main__":
    unittest.main()
