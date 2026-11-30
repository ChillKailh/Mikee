"""Isolated subprocess worker for Mike Python plugins.

Input/output protocol is one JSON object on stdin/stdout. Plugin stdout/stderr are
captured so they cannot corrupt the protocol or leak into the main application's logs.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys


def main():
    try:
        payload = json.load(sys.stdin)
        path = os.path.abspath(str(payload["path"]))
        text = str(payload.get("text", ""))
        plugins_dir = os.path.realpath(os.path.join(os.path.dirname(__file__), "plugins"))
        real_path = os.path.realpath(path)
        if os.path.islink(path) or not os.path.isfile(path) or os.path.commonpath([plugins_dir, real_path]) != plugins_dir:
            raise ValueError("plugin path is outside the configured folder")
        sys.path.insert(0, os.path.dirname(__file__))
        sys.path.insert(0, os.path.dirname(real_path))
        name = os.path.splitext(os.path.basename(real_path))[0]
        spec = importlib.util.spec_from_file_location(f"mike_plugin_worker_{name}", real_path)
        if spec is None or spec.loader is None:
            raise ImportError("plugin loader unavailable")
        module = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            spec.loader.exec_module(module)
            value = module.run(text)
        result = "" if value is None else str(value)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
    except BaseException as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}, ensure_ascii=False))


if __name__ == "__main__":
    main()
