"""Глобальная защита от мигающих консольных окон (conhost/cmd/PowerShell/MCP) на Windows.

Под pythonw.exe любой дочерний консольный процесс (включая сторонние библиотеки вроде MCP stdio_client,
anyio, nvidia-smi, git, PowerShell, cmd), запущенный без CREATE_NO_WINDOW + SW_HIDE, на доли секунды
открывает чёрное консольное окно. Этот модуль безопасно добавляет оба флага по умолчанию для всех
не-GUI дочерних процессов.
"""

from __future__ import annotations

import os
import subprocess
import sys

_INSTALLED = False
_ORIG_POPEN_INIT = None

# GUI-приложения, которым НЕльзя скрывать окно через SW_HIDE
_GUI_EXES = frozenset({
    "explorer", "explorer.exe",
    "chrome", "chrome.exe",
    "msedge", "msedge.exe",
    "firefox", "firefox.exe",
    "opera", "opera.exe",
    "brave", "brave.exe",
    "code", "code.exe",
    "notepad", "notepad.exe",
    "winword", "winword.exe",
    "excel", "excel.exe",
    "powerpnt", "powerpnt.exe",
    "telegram", "telegram.exe",
    "discord", "discord.exe",
    "obs64", "obs64.exe",
})


def _extract_exe_name(args) -> str:
    try:
        if isinstance(args, (list, tuple)) and args:
            first = str(args[0] or "")
        elif isinstance(args, str):
            s = args.strip()
            if s.startswith('"'):
                first = s[1:].split('"', 1)[0]
            else:
                first = s.split(None, 1)[0] if s else ""
        else:
            return ""
        return os.path.basename(first.strip().strip('"')).lower()
    except Exception:
        return ""


def prepare_hidden_popen_kwargs(args, kwargs: dict) -> dict:
    """Добавить CREATE_NO_WINDOW и STARTUPINFO(SW_HIDE) для консольных процессов на Windows."""
    if sys.platform != "win32":
        return kwargs

    exe = _extract_exe_name(args)
    if exe in _GUI_EXES:
        return kwargs

    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    create_new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    detached_process = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)

    flags = int(kwargs.get("creationflags", 0) or 0)
    # Если явно не запрошена новая консоль или detached-режим — скрываем консольное окно
    if not (flags & (create_new_console | detached_process)):
        kwargs["creationflags"] = flags | create_no_window
        if kwargs.get("startupinfo") is None and hasattr(subprocess, "STARTUPINFO"):
            si = subprocess.STARTUPINFO()
            si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
            si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
            kwargs["startupinfo"] = si
    return kwargs


def install_no_console_patch() -> bool:
    """Установить глобальный перехват subprocess.Popen на Windows (идемпотентно)."""
    global _INSTALLED, _ORIG_POPEN_INIT
    if _INSTALLED or sys.platform != "win32":
        return _INSTALLED

    _ORIG_POPEN_INIT = subprocess.Popen.__init__

    def _silent_popen_init(self, args, *pargs, **kwargs):
        prepare_hidden_popen_kwargs(args, kwargs)
        return _ORIG_POPEN_INIT(self, args, *pargs, **kwargs)

    subprocess.Popen.__init__ = _silent_popen_init
    _INSTALLED = True
    return True
