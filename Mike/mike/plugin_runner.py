"""Isolated subprocess worker for Mike Python plugins.

Input/output protocol is one UTF-8 JSON object on stdin/stdout. Plugin stdout/stderr are
captured so they cannot corrupt the protocol or leak into the main application's logs.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys

MAX_PLUGIN_BYTES = 100_000


class LimitedBuffer(io.StringIO):
    """Keep noisy plugin output bounded so it cannot consume unbounded worker memory."""
    LIMIT = 16384

    def write(self, value):
        value = str(value)
        remaining = max(0, self.LIMIT - self.tell())
        if remaining:
            super().write(value[:remaining])
        return len(value)


def _read_request():
    """Read the protocol as UTF-8 regardless of the host's default text encoding."""
    return json.loads(sys.stdin.buffer.read().decode("utf-8"))


def _write_response(response):
    """Write exactly one UTF-8 JSON line; never depend on stdout's locale encoding."""
    payload = json.dumps(response, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(payload.encode("utf-8"))
    sys.stdout.buffer.flush()


def main():
    try:
        payload = _read_request()
        path = os.path.abspath(str(payload["path"]))
        text = str(payload.get("text", ""))
        plugins_dir = os.path.realpath(str(payload["root"]))
        real_path = os.path.realpath(path)
        if (os.path.islink(path) or not os.path.isfile(path) or
                os.path.getsize(real_path) > MAX_PLUGIN_BYTES or
                os.path.commonpath([plugins_dir, real_path]) != plugins_dir):
            raise ValueError("plugin path is outside the configured folder")
        sys.path.insert(0, os.path.dirname(__file__))
        sys.path.insert(0, os.path.dirname(real_path))
        name = os.path.splitext(os.path.basename(real_path))[0]
        spec = importlib.util.spec_from_file_location(f"mike_plugin_worker_{name}", real_path)
        if spec is None or spec.loader is None:
            raise ImportError("plugin loader unavailable")
        module = importlib.util.module_from_spec(spec)
        stdout_buffer, stderr_buffer = LimitedBuffer(), LimitedBuffer()
        with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
            spec.loader.exec_module(module)
            value = module.run(text)
        result = "" if value is None else str(value)[:4000]
        _write_response({"ok": True, "result": result})
    except BaseException as exc:
        try:
            _write_response({"ok": False, "error": type(exc).__name__})
        except BaseException:
            # There is no safe secondary channel if the protocol stream itself is broken.
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
