"""Хук Stop: если в рабочей копии изменены .py-файлы, перед концом ответа запускается
tests/run_checks.py. Упало — Claude продолжает и чинит (код 2). Один повтор на ответ:
при stop_hook_active хук не мешает закончить, чтобы не зациклиться."""
import json
import os
import subprocess
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def changed_python() -> bool:
    try:
        r = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.rstrip().endswith(".py") for line in r.stdout.splitlines())


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    if data.get("stop_hook_active") or not changed_python():
        return 0
    try:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "run_checks.py")], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
                           check=False)
    except subprocess.TimeoutExpired:
        print("tests/run_checks.py не уложился в 4 минуты — проверь вручную.", file=sys.stderr)
        return 2
    if r.returncode == 0:
        return 0
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-60:])
    print("Самопроверка (tests/run_checks.py) нашла ошибки. Исправь их или объясни пользователю, "
          "почему это не из-за твоих правок:\n" + tail, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
