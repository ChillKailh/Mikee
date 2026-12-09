"""Общая самопроверка Mike одной командой: синтаксис → ruff (только ошибки) → автотесты.
Её запускает локальный агент разработки и вы.
Запуск (из папки Mike):  python tests/run_checks.py
Код выхода 0 — всё в порядке, 1 — есть ошибки.

На не-Windows системе часть тестов может требовать Windows: ctypes.windll, pywebview,
звука и т.п. Такие тесты выводятся отдельным списком «нужен Windows» —
полная проверка всё равно на вашем ПК."""
import os
import re
import shutil
import subprocess
import sys
import unittest

if sys.argv and sys.argv[0]:
    sys.argv[0] = os.path.abspath(sys.argv[0])
os.environ.setdefault("MIKE_TESTING", "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ("mike", "tests", "stt_test")
ON_WINDOWS = sys.platform == "win32"
# Exact missing-module names that can make a Windows-specific test unavailable on Linux.
WINDOWS_ONLY_MODULES = frozenset({
    "webview", "sounddevice", "pycaw", "comtypes", "soundcard", "pystray",
    "sqlite_vec", "pythoncom", "winreg", "winsound",
})


def _is_windows_only_failure(traceback_text: str) -> bool:
    """Classify only the final, exact platform/dependency exception—not source mentions."""
    if not isinstance(traceback_text, str):
        return False
    last_line = next((line.strip() for line in reversed(traceback_text.splitlines()) if line.strip()), "")
    missing = re.fullmatch(
        r"(?:ModuleNotFoundError|ImportError): No module named (.+)",
        last_line,
    )
    if missing:
        module = missing.group(1).strip(" '\"").split(".", 1)[0]
        return module in WINDOWS_ONLY_MODULES or module.startswith("win32")
    return last_line in {
        "AttributeError: module 'ctypes' has no attribute 'windll'",
        "AttributeError: module 'ctypes' has no attribute 'WinDLL'",
    }


def py_files():
    for d in DIRS:
        for base, _dirs, files in os.walk(os.path.join(ROOT, d)):
            if "__pycache__" in base:
                continue
            for name in files:
                if name.endswith(".py"):
                    yield os.path.join(base, name)


def check_syntax() -> list:
    errors = []
    for path in py_files():
        try:
            with open(path, encoding="utf-8-sig") as f:
                compile(f.read(), path, "exec")
        except (SyntaxError, UnicodeDecodeError) as e:
            errors.append(f"{os.path.relpath(path, ROOT)}: {e}")
    return errors


def check_ruff() -> list:
    """Только pyflakes (F): неопределённые имена, лишние импорты и т.п. Стиль не трогаем. stt_test — черновые замеры."""
    exe = shutil.which("ruff")
    if not exe:
        return ["ruff не установлен; обязательная проверка не выполнена (установите: python -m pip install ruff)"]
    r = subprocess.run([exe, "check", "--isolated", "--select", "F", "--output-format", "concise", "mike", "tests"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [] if r.returncode == 0 else [r.stdout.strip() or r.stderr.strip()]


def run_tests():
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=os.path.join(ROOT, "tests"))
    with open(os.devnull, "w", encoding="utf-8") as sink:
        result = unittest.TextTestRunner(stream=sink, verbosity=0).run(suite)
    real, win_only = [], []
    for test, tb in result.errors + result.failures:
        if not ON_WINDOWS and _is_windows_only_failure(tb):
            win_only.append(getattr(test, "_testMethodName", str(test)))
        else:
            real.append(f"{test}\n{tb}")
    return result.testsRun, real, win_only


def main() -> int:
    # CI and some Windows terminals may use a legacy code page (for example cp1252).
    # Keep Russian diagnostics from crashing the checker while preserving readable UTF-8.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                pass
    os.chdir(ROOT)
    ok = True
    syntax = check_syntax()
    if syntax:
        ok = False
        print("СИНТАКСИС:\n" + "\n".join(syntax))
    lint = check_ruff()
    if lint:
        ok = False
        print("RUFF (ошибки):\n" + "\n".join(lint))
    total, real, win_only = run_tests()
    if real:
        ok = False
        print(f"ТЕСТЫ: упало {len(real)} из {total}\n" + "\n".join(real))
    print(f"Тестов: {total}, упало: {len(real)}" + (f", нужен Windows: {len(win_only)}" if win_only else ""))
    if win_only:
        print("Не проверены здесь (нужен Windows): " + ", ".join(sorted(win_only)))
    print("ИТОГ: " + ("всё в порядке" if ok else "есть ошибки"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
