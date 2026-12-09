"""Сторож Mike: держит Mike запущенным.

Запускает mike.py дочерним процессом. Если Mike упал (код выхода не 0) — перезапускает через 5 секунд,
но не больше 3 раз за 10 минут: дальше сообщает и останавливается, чтобы не крутиться в цикле.
Код 0 — вы сказали «выход»: сторож тоже завершается. Коды 3/4 — Mike просит перезапуск (4 — с открытым окном).
"""
import ctypes
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import no_console  # noqa: E402
no_console.install_no_console_patch()
import config  # noqa: E402
import paths  # noqa: E402
LOG = os.path.join(config.LOG_DIR or paths.local_dir(), "mike.log")   # тот же журнал, что у Mike
MAX_CRASHES, WINDOW_SEC = 3, 600
RESTART, RESTART_SHOW = 3, 4


def log(text: str):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"[сторож {time.strftime('%H:%M:%S')}] {text}\n")
    except OSError:
        pass


def main():
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = k32.CreateMutexW(None, False, "Local\\MikeSupervisor")
    error = k32.GetLastError()
    if not mutex:
        log(f"не удалось создать mutex сторожа (ошибка Windows {error}); второй сторож не запускаю")
        return
    if error == 183:      # сторож уже работает
        k32.CloseHandle(mutex)
        return
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pythonw if os.path.exists(pythonw) else sys.executable
    args = [a for a in sys.argv[1:] if a in ("--autostart", "--show")]
    crashes, last_code = [], None
    while True:
        env = dict(os.environ, MIKE_SUPERVISED="1")
        if last_code is not None:
            env["MIKE_LAST_EXIT"] = str(last_code)
        code = subprocess.call([exe, os.path.join(HERE, "mike.py"), *args], cwd=HERE, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if code == 0:
            return
        if code in (RESTART, RESTART_SHOW):
            args, last_code = (["--show"] if code == RESTART_SHOW else []), None
            continue
        now = time.time()
        crashes = [t for t in crashes if now - t < WINDOW_SEC] + [now]
        log(f"Mike завершился аварийно (код {code}, {code & 0xFFFFFFFF:#x}) — сбоев за 10 минут: {len(crashes)}")
        if len(crashes) >= MAX_CRASHES:
            log("перезапуски остановлены: слишком много сбоев подряд")
            ctypes.windll.user32.MessageBoxW(
                None, "Mike несколько раз подряд завершился с ошибкой и больше не перезапускается.\n"
                      f"Подробности — в файле {LOG}. Запустите Mike ярлыком, когда будете готовы.",
                "Mike", 0x30)
            return
        args, last_code = [], code
        time.sleep(5)


if __name__ == "__main__":
    main()
