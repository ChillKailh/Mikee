"""Честная диагностика реальных механизмов OS-изоляции (ЧАСТЬ 10.3 и 14.2).

Принцип: обычный `subprocess` и отдельная папка НИКОГДА не считаются настоящей песочницей.
Если надёжная изоляция ОС недоступна, запуск недоверенного кода отклоняется fail-closed.
"""
import ctypes
import os
import platform
import shutil
import sys


def probe_isolation_capabilities() -> dict:
    """Проверить фактическую доступность механизмов изоляции на текущем устройстве."""
    is_win = sys.platform == "win32"
    win_sandbox = False
    job_objects = False
    restricted_token = False
    appcontainer = False
    linux_unshare = False

    if is_win:
        sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        win_sandbox = os.path.isfile(os.path.join(sys32, "WindowsSandbox.exe"))
        try:
            k32 = ctypes.windll.kernel32
            job_objects = hasattr(k32, "CreateJobObjectW")
        except Exception:
            job_objects = False
        try:
            adv = ctypes.windll.advapi32
            restricted_token = hasattr(adv, "CreateRestrictedToken")
        except Exception:
            restricted_token = False
        try:
            uenv = ctypes.windll.userenv
            appcontainer = hasattr(uenv, "CreateAppContainerProfile")
        except Exception:
            appcontainer = False
    else:
        linux_unshare = bool(shutil.which("unshare"))

    # Настоящей песочницей для недоверенного кода считаем только сильные OS-механизмы
    strong_backends = []
    if win_sandbox:
        strong_backends.append("windows_sandbox")
    if appcontainer:
        strong_backends.append("appcontainer")

    return {
        "os": platform.system(),
        "subprocess_is_sandbox": False,
        "windows_sandbox": win_sandbox,
        "job_objects": job_objects,
        "restricted_token": restricted_token,
        "appcontainer": appcontainer,
        "linux_unshare": linux_unshare,
        "strong_isolation_backends": strong_backends,
        "strong_isolation_available": len(strong_backends) > 0,
        "note": (
            "Обнаружены сильные механизмы изоляции ОС: " + ", ".join(strong_backends)
            if strong_backends else
            "Надёжная OS-песочница не обнаружена (subprocess не является песочницей); запуск недоверенного кода запрещён."
        ),
    }


def evaluate_untrusted_code_execution(probe: dict = None, *, sandbox_configured: bool = False) -> dict:
    """Fail-closed проверка возможности запуска недоверенного кода."""
    info = probe if isinstance(probe, dict) else probe_isolation_capabilities()
    if info.get("strong_isolation_available") and sandbox_configured:
        return {
            "allowed": True,
            "backend": info["strong_isolation_backends"][0],
            "reason": "доступна и активирована сильная OS-изоляция",
        }
    return {
        "allowed": False,
        "backend": None,
        "reason": (
            "отказ (fail-closed): для недоверенного кода требуется активная OS-песочница "
            "(Windows Sandbox / AppContainer); обычный subprocess не обеспечивает изоляцию."
        ),
    }
