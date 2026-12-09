"""Глобальный голосовой Push-to-Talk (Win32 RegisterHotKey, 0% CPU в простое)."""

from __future__ import annotations

import os
import threading
import time

# Модификаторы Win32 RegisterHotKey
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

SUPPORTED_HOTKEYS = {
    "Alt+M": (MOD_ALT | MOD_NOREPEAT, 0x4D),             # Alt + M
    "Ctrl+Space": (MOD_CONTROL | MOD_NOREPEAT, 0x20),    # Ctrl + Space
    "Ctrl+Alt+M": (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x4D),
    "Ctrl+Shift+M": (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x4D),
}


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    key = str(combo or "").strip()
    for name, val in SUPPORTED_HOTKEYS.items():
        if name.lower() == key.lower():
            return val
    return None


class PushToTalkHotkey:
    """Фоновый слушатель глобальной горячей клавиши через GetMessageW (без опроса и нагрузки на CPU)."""

    def __init__(self, hotkey: str = "Alt+M", on_trigger=None):
        self.hotkey = hotkey if parse_hotkey(hotkey) else "Alt+M"
        self.on_trigger = on_trigger
        self._lock = threading.Lock()
        self._thread = None
        self._thread_id = None
        self._running = False
        self._last_trigger_ts = 0.0
        self._error = ""

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": self._running,
                "hotkey": self.hotkey,
                "supported_hotkeys": list(SUPPORTED_HOTKEYS.keys()),
                "windows_supported": os.name == "nt",
                "error": self._error,
            }

    def start(self, hotkey: str = None) -> dict:
        if hotkey:
            if not parse_hotkey(hotkey):
                return {"ok": False, "error": f"Неподдерживаемая комбинация: {hotkey}"}
            self.hotkey = hotkey
        if os.name != "nt":
            with self._lock:
                self._running = False
                self._error = "Глобальные горячие клавиши доступны только на Windows 11."
            return {"ok": False, "skipped": True, "error": self._error, "hotkey": self.hotkey}

        self.stop()
        with self._lock:
            self._error = ""
            self._running = True
            self._thread = threading.Thread(target=self._loop, name="Mike-PTT-Hotkey", daemon=True)
            self._thread.start()
        return {"ok": True, "enabled": True, "hotkey": self.hotkey}

    def stop(self) -> dict:
        with self._lock:
            tid = self._thread_id
            thr = self._thread
            self._running = False
        if os.name == "nt" and tid:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if thr is not None and thr.is_alive() and thr is not threading.current_thread():
            thr.join(timeout=1.5)
        with self._lock:
            self._thread = None
            self._thread_id = None
        return {"ok": True, "enabled": False, "hotkey": self.hotkey}

    def _loop(self):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        with self._lock:
            self._thread_id = kernel32.GetCurrentThreadId()

        parsed = parse_hotkey(self.hotkey)
        if not parsed:
            with self._lock:
                self._running = False
                self._error = "Некорректная комбинация клавиш."
            return
        mods, vk = parsed
        hotkey_id = 1
        if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
            with self._lock:
                self._running = False
                self._error = f"Комбинация {self.hotkey} занята другой программой."
            return
        try:
            msg = wintypes.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == hotkey_id:
                    now = time.monotonic()
                    if now - self._last_trigger_ts >= 0.45:
                        self._last_trigger_ts = now
                        cb = self.on_trigger
                        if callable(cb):
                            try:
                                threading.Thread(target=cb, name="Mike-PTT-Action", daemon=True).start()
                            except Exception:
                                pass
        finally:
            try:
                user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass
            with self._lock:
                self._running = False
                self._thread_id = None
