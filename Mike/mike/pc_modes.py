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
                    if isinstance(v, dict):
                        if k in merged:
                            merged[k].update(v)
                        else:
                            item = dict(v)
                            item["id"] = str(k)
                            item["custom"] = True
                            merged[k] = item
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
                timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
                    timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
                subprocess.Popen(["cmd", "/c", "start", "", app_name], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
            timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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


def save_mode(mode_data: dict, *, modes_file: str = None) -> dict:
    """Создать или обновить пользовательский режим ПК (сохраняется в cache/pc_modes.json)."""
    if not isinstance(mode_data, dict):
        return {"ok": False, "error": "Ожидался объект настроек режима."}
    raw_id = str(mode_data.get("id") or mode_data.get("name") or "").strip().lower()
    mode_id = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in raw_id).strip("_")[:40]
    if not mode_id:
        return {"ok": False, "error": "Укажите название или идентификатор режима."}
    name = str(mode_data.get("name") or mode_id).strip()[:80]
    close_procs = [str(x).strip() for x in (mode_data.get("close_processes") or []) if str(x).strip()][:20]
    launch_apps = [str(x).strip() for x in (mode_data.get("launch_apps") or []) if str(x).strip()][:20]
    theme = str(mode_data.get("windows_theme") or "dark").strip().lower()
    if theme not in ("dark", "light"):
        theme = "dark"
    record = {
        "id": mode_id,
        "name": name,
        "description": str(mode_data.get("description") or f"Пользовательский режим «{name}».").strip()[:200],
        "close_processes": close_procs,
        "launch_apps": launch_apps,
        "windows_theme": theme,
        "mike_ui_theme": theme,
        "unload_llm_vram": bool(mode_data.get("unload_llm_vram", False)),
        "custom": mode_id not in DEFAULT_MODES,
    }
    path = modes_file or _MODES_FILE
    with _LOCK:
        existing = {}
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    existing = loaded
            except Exception:
                existing = {}
        existing[mode_id] = record
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
    return {"ok": True, "mode": record}


def delete_mode(mode_id: str, *, modes_file: str = None) -> dict:
    """Удалить пользовательский режим ПК (встроенные work/game/focus защищены)."""
    key = str(mode_id or "").strip().lower()
    if key in DEFAULT_MODES:
        return {"ok": False, "error": "Встроенный режим нельзя удалить (его можно отредактировать)."}
    path = modes_file or _MODES_FILE
    with _LOCK:
        if not os.path.isfile(path):
            return {"ok": False, "error": "Режим не найден."}
        try:
            with open(path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}
        if not isinstance(existing, dict) or key not in existing:
            return {"ok": False, "error": "Режим не найден."}
        del existing[key]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
    return {"ok": True, "deleted": key}


DEFAULT_WATCHED_GAMES = [
    "cs2.exe", "dota2.exe", "valorant.exe", "cyberpunk2077.exe",
    "eldenring.exe", "gta5.exe", "witcher3.exe", "fortniteclient-win64-shipping.exe",
]


class GameAutoTrigger:
    """Лёгкий фоновый триггер: при запуске игры автоматически выгружает LLM из VRAM RTX 4050."""

    def __init__(self, watched_exes: list = None, *, interval_sec: float = 15.0):
        self.watched_exes = [str(x).lower() for x in (watched_exes or DEFAULT_WATCHED_GAMES)]
        self.interval_sec = max(5.0, float(interval_sec))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._enabled = False
        self._last_detected_game = ""
        self._unloaded_for_game = False

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": self._enabled,
                "watched_exes": list(self.watched_exes),
                "last_detected_game": self._last_detected_game,
                "interval_sec": self.interval_sec,
            }

    def check_once(self, running_names: set = None) -> dict:
        if running_names is None:
            running_names = set()
            try:
                import psutil
                for p in psutil.process_iter(["name"]):
                    nm = str((p.info or {}).get("name") or "").lower()
                    if nm:
                        running_names.add(nm)
            except Exception:
                pass
        found = next((g for g in self.watched_exes if g in running_names), "")
        if found:
            with self._lock:
                already = self._unloaded_for_game and self._last_detected_game == found
                self._last_detected_game = found
                self._unloaded_for_game = True
            if not already:
                res = local_llm.unload_model()
                return {"triggered": True, "game": found, "unload": res}
            return {"triggered": False, "game": found, "already_unloaded": True}
        with self._lock:
            self._unloaded_for_game = False
            self._last_detected_game = ""
        return {"triggered": False, "game": ""}

    def set_enabled(self, enabled: bool, *, watched_exes: list = None) -> dict:
        with self._lock:
            if watched_exes is not None:
                self.watched_exes = [str(x).strip().lower() for x in watched_exes if str(x).strip()][:40]
            if not enabled:
                self._enabled = False
                self._stop.set()
                return self.status()
            if self._enabled and self._thread and self._thread.is_alive():
                return self.status()
            self._enabled = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="Mike-GameAutoTrigger", daemon=True)
            self._thread.start()
            return self.status()

    def _loop(self):
        while not self._stop.wait(self.interval_sec):
            try:
                self.check_once()
            except Exception:
                pass


_GAME_TRIGGER = GameAutoTrigger()


def get_game_trigger() -> GameAutoTrigger:
    return _GAME_TRIGGER
