"""Хук PostToolUse: после правки .py-файла — проверка синтаксиса и ruff (только ошибки, без стиля).
Ошибка возвращается Claude (код 2), чтобы он сразу её исправил. Файл не переформатируется."""
import json
import os
import shutil
import subprocess
import sys


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    inp = data.get("tool_input") or {}
    path = str(inp.get("file_path") or inp.get("notebook_path") or "")
    if not path.endswith(".py") or not os.path.isfile(path):
        return 0
    try:
        with open(path, encoding="utf-8-sig") as f:
            compile(f.read(), path, "exec")
    except (SyntaxError, UnicodeDecodeError) as e:
        print(f"Синтаксическая ошибка в {path}: {e}", file=sys.stderr)
        return 2
    exe = shutil.which("ruff")
    if exe:
        r = subprocess.run([exe, "check", "--isolated", "--select", "F", "--output-format", "concise", path],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if r.returncode == 1:
            print(f"ruff нашёл ошибки в {path}:\n{r.stdout.strip()}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
