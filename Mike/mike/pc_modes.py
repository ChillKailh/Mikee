"""Режимы работы ПК (Работа / Игра / Фокус), смена темы Windows и управление вторым рабочим столом."""

from __future__ import annotations

import json
import os
import subprocess
import threading

import local_llm

_LOCK = threading.Lock()
_MODES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "pc_modes.json")

DEFAULT_MODES = {
    "work": {
        "id": "work",
        "name": "Режим работы",
        "description": "Закрывает игровые лаунчеры, открывает рабочие инструменты и ставит строгую тему.",
        "close_processes": ["steam.exe", "epicgameslauncher.exe", "Battle.net.exe"],
        "launch_apps": ["code"],
        "windows_theme": "dark",
        "mike_ui_theme": "dark",
        "unload_llm_vram": False,
    },
    "game": {
        "id": "game",
        "name": "Режим игры",
        "description": "Выгружает LLM из VRAM (освобождает RTX 4050), закрывает рабочие IDE и включает тёмную тему.",
        "close_processes": ["code.exe", "pycharm64.exe", "WINWORD.EXE", "EXCEL.EXE"],
        "launch_apps": ["steam"],
        "windows_theme": "dark",
        "mike_ui_theme": "dark",
        "unload_llm_vram": True,
    },
    "focus": {
        "id": "focus",
        "name": "Режим фокуса",
        "description": "Закрывает мессенджеры и игры, оставляет только чистый фокус и эко-профиль.",
        "close_processes": ["steam.exe", "discord.exe", "telegram.exe"],
        "launch_apps": [],
        "windows_theme": "light",
        "mike_ui_theme": "light",
        "unload_llm_vram": False,
    },
}


def list_modes(modes_file: str = None) -> list:
    path = modes_file or _MODES_FILE
    merged = {k: dict(v) for k, v in DEFAULT_MODES.items()}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(v, dict) and k in merged:
                        merged[k].update(v)
        except Exception:
            pass
    return list(merged.values())


def get_mode(mode_id: str, modes_file: str = None) -> dict | None:
    key = str(mode_id or "").strip().lower()
    aliases = {
        "работа": "work", "рабочий": "work", "work": "work",
        "игра": "game", "игровой": "game", "игры": "game", "game": "game",
        "фокус": "focus", "учёба": "focus", "учеба": "focus", "focus": "focus",
    }
    norm = aliases.get(key, key)
    for m in list_modes(modes_file=modes_file):
        if m["id"] == norm:
            return m
    return None


def set_windows_theme(theme: str) -> dict:
    """Переключить светлую/тёмную тему приложений и системы Windows 11 (HKCU)."""
    t = str(theme or "").strip().lower()
    if t not in ("dark", "light"):
        return {"ok": False, "error": f"Неизвестная тема: {theme}"}
    if os.name != "nt":
        return {"ok": False, "skipped": True, "reason": "Смена темы Windows доступна только на Windows 11."}
    val = "0" if t == "dark" else "1"
    reg_path = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        for key_name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            subprocess.run(
                ["reg", "add", reg_path, "/v", key_name, "/t", "REG_DWORD", "/d", val, "/f"],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
        return {"ok": True, "theme": t}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def apply_mode(mode_id: str, *, explicit_consent: bool = False, modes_file: str = None) -> dict:
    """Применить режим ПК (Работа / Игра / Фокус). Закрытие процессов и запуск программ требуют explicit_consent."""
    mode = get_mode(mode_id, modes_file=modes_file)
    if not mode:
        return {"ok": False, "error": f"Режим «{mode_id}» не найден. Доступны: work, game, focus."}

    actions = []
    # 1. Выгрузка VRAM (безопасно, не требует закрытия окон пользователя)
    if mode.get("unload_llm_vram"):
        unload_res = local_llm.unload_model()
        actions.append({"step": "unload_vram", "ok": bool(unload_res.get("ok")), "detail": unload_res})

    # 2. Тема Windows (только при подтверждении или если не Windows — безопасный пропуск)
    if mode.get("windows_theme") and explicit_consent:
        th_res = set_windows_theme(mode["windows_theme"])
        actions.append({"step": "windows_theme", "ok": bool(th_res.get("ok")), "detail": th_res})

    # 3. Закрытие ненужных процессов (строго при explicit_consent и только на Windows)
    closed = []
    if explicit_consent and os.name == "nt":
        for proc in mode.get("close_processes", []):
            proc_name = str(proc or "").strip()
            if not proc_name or any(ch in proc_name for ch in (" ", "&", "|", ";", '"', "'")):
                continue
            try:
                res = subprocess.run(
                    ["taskkill", "/IM", proc_name],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if res.returncode == 0:
                    closed.append(proc_name)
            except Exception:
                pass
    actions.append({
        "step": "close_processes",
        "ok": True,
        "closed": closed,
        "requires_consent": not explicit_consent,
    })

    # 4. Запуск нужных приложений (строго при explicit_consent и только на Windows)
    launched = []
    if explicit_consent and os.name == "nt":
        for app in mode.get("launch_apps", []):
            app_name = str(app or "").strip()
            if not app_name or any(ch in app_name for ch in ("&", "|", ";", "\n", "\r")):
                continue
            try:
                subprocess.Popen(["cmd", "/c", "start", "", app_name])
                launched.append(app_name)
            except Exception:
                pass
    actions.append({
        "step": "launch_apps",
        "ok": True,
        "launched": launched,
        "requires_consent": not explicit_consent,
    })

    return {
        "ok": True,
        "mode": mode["id"],
        "name": mode["name"],
        "mike_ui_theme": mode.get("mike_ui_theme", "dark"),
        "explicit_consent": bool(explicit_consent),
        "actions": actions,
        "message": (
            f"Включён «{mode['name']}»."
            + (" Модель выгружена из VRAM." if mode.get("unload_llm_vram") else "")
            + (f" Закрыто процессов: {len(closed)}." if closed else "")
            + (f" Запущено: {', '.join(launched)}." if launched else "")
            + ("" if explicit_consent else " (Подтвердите действие, чтобы закрыть/запустить окна и сменить тему Windows.)")
        ),
    }


def virtual_desktop_action(action: str) -> dict:
    """Управление виртуальными рабочими столами Windows 11 (создать стол 2 / переключить влево-вправо)."""
    act = str(action or "").strip().lower()
    if act not in ("create", "next", "prev", "desktop2", "desktop1"):
        return {"ok": False, "error": f"Неизвестное действие рабочего стола: {action}"}
    if os.name != "nt":
        return {
            "ok": False,
            "skipped": True,
            "action": act,
            "reason": "Виртуальные рабочие столы доступны только на Windows 11.",
        }
    # Используем Win32 keybd_event через PowerShell (без сторонних библиотек): Win+Ctrl+D / Right / Left
    vk_map = {
        "create": 0x44,   # D (Win+Ctrl+D)
        "next": 0x27,     # Right Arrow (Win+Ctrl+Right)
        "desktop2": 0x27,
        "prev": 0x25,     # Left Arrow (Win+Ctrl+Left)
        "desktop1": 0x25,
    }
    vk = vk_map[act]
    ps_script = (
        "Add-Type -TypeDefinition '"
        "using System; using System.Runtime.InteropServices; "
        "public class VDKey { "
        "[DllImport(\"user32.dll\")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo); "
        "}'; "
        "[VDKey]::keybd_event(0x5B,0,0,[UIntPtr]::Zero); "
        "[VDKey]::keybd_event(0x11,0,0,[UIntPtr]::Zero); "
        f"[VDKey]::keybd_event({vk},0,0,[UIntPtr]::Zero); "
        "Start-Sleep -Milliseconds 60; "
        f"[VDKey]::keybd_event({vk},0,2,[UIntPtr]::Zero); "
        "[VDKey]::keybd_event(0x11,0,2,[UIntPtr]::Zero); "
        "[VDKey]::keybd_event(0x5B,0,2,[UIntPtr]::Zero);"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        labels = {
            "create": "Создан новый виртуальный рабочий стол (Рабочий стол 2).",
            "next": "Переключено на следующий рабочий стол.",
            "desktop2": "Переключено на Рабочий стол 2.",
            "prev": "Переключено на предыдущий рабочий стол.",
            "desktop1": "Возврат на Рабочий стол 1.",
        }
        return {"ok": True, "action": act, "message": labels[act]}
    except Exception as exc:
        return {"ok": False, "action": act, "error": f"{type(exc).__name__}: {exc}"}
