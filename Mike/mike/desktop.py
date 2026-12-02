"""Окна и клавиатура Windows для Mike: свернуть/закрыть окна, раскладки окон, активное окно,
быстрые вставки текста (";почта" → адрес) и действия мыши/клавиатуры для агента.

Только стандартный Windows API через ctypes — без сторонних библиотек.
Конфиденциальность: для вставок Mike помнит только последние 32 нажатые клавиши, в памяти, никуда не пишет.
"""
import collections
import ctypes
import json
import os
import subprocess
import threading
import time
from ctypes import wintypes

import keyboard

HERE = os.path.dirname(os.path.abspath(__file__))
LAYOUTS_FILE = os.path.join(HERE, "layouts.json")
SNIPPETS_FILE = os.path.join(HERE, "snippets.json")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(wintypes.HKL)]
user32.VkKeyScanExW.argtypes = [wintypes.WCHAR, wintypes.HKL]
user32.VkKeyScanExW.restype = ctypes.c_short
user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.HKL]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

GW_OWNER, GWL_EXSTYLE, WS_EX_TOOLWINDOW, WM_CLOSE = 4, -20, 0x80, 0x0010
SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE = 6, 3, 9
SYSTEM_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}
OWN_PID = os.getpid()


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
user32.SetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWPLACEMENT)]


# ---------- окна ----------
def _text(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _exe(pid: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(h)


def _cloaked(hwnd) -> bool:
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), 4)   # DWMWA_CLOAKED: скрытые UWP-окна
    return bool(v.value)


def windows(include_own: bool = False) -> list:
    """Окна программ, как на панели задач: [{hwnd, title, exe, pid, minimized}]."""
    out = []

    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                return True
            if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW or _cloaked(hwnd):
                return True
            title = _text(hwnd)
            if not title or _class(hwnd) in SYSTEM_CLASSES:
                return True
            pid = _pid(hwnd)
            if pid == OWN_PID and not include_own:
                return True
            out.append({"hwnd": hwnd, "title": title, "exe": _exe(pid), "pid": pid,
                        "minimized": bool(user32.IsIconic(hwnd))})
        except Exception:
            pass
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def app_name(exe: str) -> str:
    return os.path.splitext(os.path.basename(exe or ""))[0] or "окно"


def foreground() -> dict:
    """Активное окно: {hwnd, title, exe, own} — own=True, если это окно самого Mike."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"hwnd": None, "title": "", "exe": "", "own": False}
    pid = _pid(hwnd)
    return {"hwnd": hwnd, "title": _text(hwnd), "exe": _exe(pid), "pid": pid, "own": pid == OWN_PID}


# «Свернуть все» / «вернуть» — командой панели задач, без нажатия Win+M. Синтетическое Win+M при русской
# раскладке срабатывало не так: открывался поиск или браузер (25.11.2026, Chrome запустился через 1 с после команды).
WM_COMMAND = 0x0111
TRAY_MINIMIZE_ALL = 419
TRAY_RESTORE_ALL = 416


def _shell_windows(cmd: int, com_method: str) -> str:
    """Команда панели задач; нет панели — то же через Shell.Application. Возвращает, каким способом."""
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if tray and user32.PostMessageW(tray, WM_COMMAND, cmd, 0):
        return "taskbar"
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()          # команда приходит из потока голоса или окна, COM нужен в каждом потоке
    try:
        getattr(comtypes.client.CreateObject("Shell.Application"), com_method)()
        return "shell"
    finally:
        comtypes.CoUninitialize()


def minimize_all():
    return _shell_windows(TRAY_MINIMIZE_ALL, "MinimizeAll")


def restore_all():
    return _shell_windows(TRAY_RESTORE_ALL, "UndoMinimizeALL")


def show_window(hwnd, how: str):
    user32.ShowWindow(hwnd, {"min": SW_MINIMIZE, "max": SW_MAXIMIZE, "restore": SW_RESTORE}[how])


def bring_to_front(hwnd):
    """Вывести окно вперёд («переключись на телеграм»). Windows не даёт фоновой программе забрать фокус,
    поэтому сначала «нажимаем» Alt — после этого SetForegroundWindow срабатывает."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.keybd_event(0x12, 0, 0, 0)        # Alt вниз
    user32.keybd_event(0x12, 0, 2, 0)        # Alt вверх
    user32.SetForegroundWindow(hwnd)


def close_window(hwnd, expected_pid=None) -> bool:
    """Отправить WM_CLOSE только если HWND всё ещё принадлежит ожидаемому процессу."""
    try:
        if not user32.IsWindow(hwnd):
            return False
        if expected_pid is not None and _pid(hwnd) != expected_pid:
            return False
        return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
    except (OSError, TypeError, ValueError):
        return False

def close_windows_matching(snapshots: list) -> int:
    """Закрыть только окна, чьи HWND, PID, путь EXE и заголовок всё ещё совпадают."""
    if not isinstance(snapshots, list) or not snapshots:
        return 0
    current = {}
    for window in windows():
        try:
            current[window["hwnd"]] = window
        except (KeyError, TypeError):
            continue
    closed, seen = 0, set()
    for snapshot in snapshots:
        if not isinstance(snapshot, dict):
            continue
        hwnd = snapshot.get("hwnd")
        pid = snapshot.get("pid")
        exe = snapshot.get("exe")
        title = snapshot.get("title")
        if (isinstance(hwnd, bool) or not isinstance(hwnd, int) or hwnd <= 0
                or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
                or not isinstance(exe, str) or not exe
                or not isinstance(title, str) or not title or hwnd in seen):
            continue
        seen.add(hwnd)
        live = current.get(hwnd)
        if not live:
            continue
        try:
            live_exe = live.get("exe")
            same_exe = (
                isinstance(live_exe, str) and
                os.path.normcase(os.path.abspath(live_exe)) == os.path.normcase(os.path.abspath(exe))
            )
            if live.get("pid") != pid or live.get("title") != title or not same_exe:
                continue
            if close_window(hwnd, expected_pid=pid):
                closed += 1
        except (OSError, TypeError, ValueError):
            continue
    return closed



def closable(keep=()) -> list:
    """Окна для «закрой все окна»: всё, кроме Mike и программ из keep (имена exe)."""
    keep = {k.lower() for k in keep}
    return [w for w in windows() if os.path.basename(w["exe"]).lower() not in keep]


# ---------- раскладки окон ----------
def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default
    return data if type(data) is type(default) else default


def _save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def layouts() -> dict:
    data = _load(LAYOUTS_FILE, {})
    if not isinstance(data, dict):
        return {}
    clean = {}
    for name, entries in data.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or not isinstance(entries, list):
            continue
        valid = []
        for item in entries[:60]:
            if not isinstance(item, dict):
                continue
            exe, title, show, rect = (item.get("exe"), item.get("title"),
                                      item.get("show"), item.get("rect"))
            if (not isinstance(exe, str) or not exe.strip() or len(exe) > 1000
                    or not isinstance(title, str) or len(title) > 120
                    or isinstance(show, bool) or not isinstance(show, int)
                    or not isinstance(rect, list) or len(rect) != 4
                    or any(isinstance(v, bool) or not isinstance(v, int) or abs(v) > 100000 for v in rect)):
                continue
            valid.append({"exe": exe, "title": title, "show": show, "rect": rect})
        clean[name] = valid
    return clean


def save_layout(name: str) -> int:
    items = []
    for w in windows():
        if not w["exe"] or w["minimized"]:
            continue
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if not user32.GetWindowPlacement(w["hwnd"], ctypes.byref(wp)):
            continue
        r = wp.rcNormalPosition
        items.append({"exe": w["exe"], "title": w["title"][:120], "show": wp.showCmd,
                      "rect": [r.left, r.top, r.right, r.bottom]})
    data = layouts()
    data[name] = items
    _save(LAYOUTS_FILE, data)
    return len(items)


def delete_layout(name: str) -> bool:
    data = layouts()
    if name in data:
        del data[name]
        _save(LAYOUTS_FILE, data)
        return True
    return False


def apply_layout(name: str, launch: bool = True) -> tuple:
    """Расставить окна как в раскладке. Не запущенные программы — запустить (launch). Возвращает (расставлено, запущено)."""
    items = layouts().get(name) or []
    placed, started, used = 0, 0, set()
    pending = []
    for it in items:
        cands = [w for w in windows() if w["exe"].lower() == it["exe"].lower() and w["hwnd"] not in used]
        if not cands and launch and os.path.exists(it["exe"]) and "ApplicationFrameHost" not in it["exe"]:
            try:
                subprocess.Popen([it["exe"]], creationflags=subprocess.DETACHED_PROCESS)
                started += 1
                pending.append(it)
            except OSError:
                pass
            continue
        if cands:
            best = max(cands, key=lambda w: _similar(w["title"], it["title"]))
            used.add(best["hwnd"])
            placed += _place(best["hwnd"], it)
    for it in pending:   # только что запущенные — ждём окно до 8 секунд
        for _ in range(40):
            cands = [w for w in windows() if w["exe"].lower() == it["exe"].lower() and w["hwnd"] not in used]
            if cands:
                used.add(cands[0]["hwnd"])
                placed += _place(cands[0]["hwnd"], it)
                break
            time.sleep(0.2)
    return placed, started


def _similar(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _place(hwnd, it) -> int:
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
    wp.showCmd = SW_MAXIMIZE if it.get("show") == SW_MAXIMIZE else 1   # SW_SHOWNORMAL
    wp.rcNormalPosition = wintypes.RECT(*it["rect"])
    return 1 if user32.SetWindowPlacement(hwnd, ctypes.byref(wp)) else 0


# ---------- быстрые вставки: «;почта» + пробел → текст ----------
def snippets() -> dict:
    data = _load(SNIPPETS_FILE, {})
    if not isinstance(data, dict):
        return {}
    return {
        name.strip().lower(): text[:4000]
        for name, text in data.items()
        if isinstance(name, str) and name.strip() and len(name) <= 80
        and isinstance(text, str) and text
    }


def set_snippet(name: str, text: str):
    data = snippets()
    data[name.strip().lower()] = text
    _save(SNIPPETS_FILE, data)
    _expander.rebuild()


def delete_snippet(name: str) -> bool:
    data = snippets()
    if name.strip().lower() in data:
        del data[name.strip().lower()]
        _save(SNIPPETS_FILE, data)
        _expander.rebuild()
        return True
    return False


def _scan_maps() -> list:
    """Для каждой установленной раскладки: символ → скан-код физической клавиши.
    Так «;почта» срабатывает и в английской, и в русской раскладке (там «;» — это клавиша «Ж»)."""
    n = user32.GetKeyboardLayoutList(0, None)
    arr = (wintypes.HKL * n)()
    user32.GetKeyboardLayoutList(n, arr)
    maps = []
    for hkl in arr:
        m = {}
        for ch in "abcdefghijklmnopqrstuvwxyzабвгдеёжзийклмнопрстуфхцчшщъыьэюя0123456789;-=_":
            vk = user32.VkKeyScanExW(ch, hkl)
            if vk != -1 and not (vk >> 8) & 0x6:      # без Ctrl/Alt
                m[ch] = user32.MapVirtualKeyExW(vk & 0xFF, 0, hkl)
        maps.append(m)
    return maps


class Expander:
    """Следит за набором текста (только скан-коды последних клавиш) и разворачивает вставки."""
    PREFIX_SCAN = 0x27   # клавиша «;» (в русской раскладке — «Ж»)

    def __init__(self):
        self.buf = collections.deque(maxlen=32)
        self.seqs = {}          # кортеж скан-кодов → имя вставки
        self.maps = []
        self.hooked = False
        self.on_expand = None   # callback(text) — печать в активное окно (через буфер обмена)
        self._lock = threading.RLock()
        self._workers = set()
        self._accepting = False

    def rebuild(self):
        if not self.maps:
            try:
                self.maps = _scan_maps()
            except Exception:
                self.maps = []
        self.seqs = {}
        for name in snippets():
            for m in self.maps:
                codes = [m.get(ch) for ch in name]
                if all(codes):
                    self.seqs[(self.PREFIX_SCAN, *codes)] = name

    def start(self, on_expand):
        self.rebuild()
        with self._lock:
            self.on_expand = on_expand
            self._accepting = True
            if not self.hooked:
                keyboard.hook(self._on_key)
                self.hooked = True

    def stop(self, timeout=1.0):
        """Отключить новые вставки и дождаться уже начатых клавиатурных действий."""
        with self._lock:
            self._accepting = False
            if self.hooked:
                keyboard.unhook(self._on_key)
                self.hooked = False
            workers = list(self._workers)
        deadline = time.monotonic() + max(0.0, float(timeout))
        for worker in workers:
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
        with self._lock:
            alive = [worker for worker in self._workers if worker.is_alive()]
        return not alive

    def _on_key(self, e):
        if e.event_type != "down":
            return
        with self._lock:
            if not self._accepting or not self.seqs:
                return
        sc = e.scan_code
        if sc == 0x0E:                                   # Backspace
            if self.buf:
                self.buf.pop()
            return
        if keyboard.is_pressed("ctrl") or keyboard.is_pressed("alt"):
            self.buf.clear()
            return
        if sc == 0x39:                                   # пробел — проверяем, не вставка ли
            seq = tuple(self.buf)
            for codes, name in self.seqs.items():
                if seq[-len(codes):] == codes:
                    self.buf.clear()
                    with self._lock:
                        if not self._accepting:
                            return
                        worker = threading.Thread(target=self._run_expand, args=(len(codes) + 1, name),
                                                  name="Mike-snippet-expand", daemon=True)
                        self._workers.add(worker)
                        try:
                            worker.start()
                        except Exception:
                            self._workers.discard(worker)
                            raise
                    return
            self.buf.clear()
            return
        if sc in (0x1C, 0x0F, 0x01):                     # Enter, Tab, Esc — слово закончилось
            self.buf.clear()
            return
        self.buf.append(sc)

    def _run_expand(self, erase: int, name: str):
        try:
            self._expand(erase, name)
        except Exception as exc:
            print(f"[быстрые вставки] ошибка: {type(exc).__name__}: {exc}")
        finally:
            with self._lock:
                self._workers.discard(threading.current_thread())

    def _expand(self, erase: int, name: str):
        time.sleep(0.05)
        with self._lock:
            if not self._accepting:
                return
            for _ in range(erase):
                import features
                if not features.send_keys("backspace", explicit_consent=True):
                    return
            text = snippets().get(name, "")
            callback = self.on_expand
            if text and callback:
                callback(text)


_expander = Expander()


def start_snippets(on_expand):
    _expander.start(on_expand)


def stop_snippets(timeout=1.0):
    return _expander.stop(timeout=timeout)


# ---------- мышь и клавиатура для агента ----------
MOUSE = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}


def dpi_aware_thread():
    """Координаты снимка экрана — в физических пикселях; мышь должна работать в тех же."""
    try:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # PER_MONITOR_AWARE_V2
    except Exception:
        pass


def click(x: int, y: int, button: str = "left", double: bool = False):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    down, up = MOUSE.get(button, MOUSE["left"])
    for _ in range(2 if double else 1):
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.08)


def scroll(x: int, y: int, amount: int):
    """amount > 0 — вверх, < 0 — вниз (в «щелчках» колеса)."""
    user32.SetCursorPos(int(x), int(y))
    user32.mouse_event(0x0800, 0, 0, int(amount) * 120, 0)
