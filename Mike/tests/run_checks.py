"""Общая самопроверка Mike одной командой: синтаксис → ruff (только ошибки) → автотесты.
Её запускают Claude Code (вручную и хуком перед концом ответа) и вы.
Запуск (из папки Mike):  python tests/run_checks.py
Код выхода 0 — всё в порядке, 1 — есть ошибки.

Не на Windows (облачная сессия Claude) часть тестов не может работать: нет ctypes.windll, pywebview,
звука и т.п. Такие тесты не считаются ошибкой, но печатаются отдельным списком «нужен Windows» —
полная проверка всё равно на вашем ПК."""
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ("mike", "tests", "stt_test")
ON_WINDOWS = sys.platform == "win32"
# признаки того, что тест упал только потому, что это не Windows
WINDOWS_ONLY = ("windll", "WinDLL", "winsound", "winreg", "No module named 'webview'",
                "No module named 'sounddevice'", "No module named 'pycaw'", "No module named 'comtypes'",
                "No module named 'soundcard'", "No module named 'pystray'", "No module named 'sqlite_vec'",
                "No module named 'win32", "No module named 'pythoncom'")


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
        print("ruff не установлен — пропускаю (pip install ruff)")
        return []
    r = subprocess.run([exe, "check", "--isolated", "--select", "F", "--output-format", "concise", "mike", "tests"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [] if r.returncode == 0 else [r.stdout.strip() or r.stderr.strip()]


def run_tests():
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=os.path.join(ROOT, "tests"))
    result = unittest.TextTestRunner(stream=open(os.devnull, "w", encoding="utf-8"), verbosity=0).run(suite)
    real, win_only = [], []
    for test, tb in result.errors + result.failures:
        if not ON_WINDOWS and any(sign in tb for sign in WINDOWS_ONLY):
            win_only.append(getattr(test, "_testMethodName", str(test)))
        else:
            real.append(f"{test}\n{tb}")
    return result.testsRun, real, win_only


def main() -> int:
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
