"""«Майк, напиши в Claude …» — надиктованный запрос уходит в приложение Claude.

Открываем НОВЫЙ чат по ссылке claude://claude.ai/new?q=<текст> (текст подставляется в поле ввода),
а не печатаем в активное окно: так запрос не попадёт в открытый сейчас разговор или другую вкладку.
Если включена автоотправка — через пару секунд нажимаем Enter в окне Claude.
"""
import ctypes
import os
import threading
import time
import urllib.parse
import webbrowser
from ctypes import wintypes

import keyboard

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def _process_name(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def find_window():
    """Главное окно приложения Claude (процесс claude.exe из WindowsApps)."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.strip() == "Claude" and _process_name(hwnd) == "claude.exe":
                    found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def _focus(hwnd) -> bool:
    keyboard.send("alt")  # разрешение Windows на смену активного окна из фоновой программы
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


def send(text: str, autosend: bool = True) -> str:
    text = text.strip().strip(" .,:")
    if not text:
        return "Что написать в Claude?"
    url = "claude://claude.ai/new?q=" + urllib.parse.quote(text)
    was_running = find_window() is not None
    try:
        os.startfile(url)
    except OSError:
        webbrowser.open("https://claude.ai/new?q=" + urllib.parse.quote(text))
        return "Приложение Claude не найдено — открыл чат в браузере, отправьте запрос сами."
    if autosend and not was_running:
        # приложение только запускается: новый чат может открыться позже, чем мы нажмём Enter,
        # и Enter уйдёт не туда — поэтому в этом случае не отправляем сами
        return "Открываю Claude с вашим запросом. Приложение запускалось, поэтому отправьте запрос сами."
    if autosend:
        threading.Thread(target=_press_enter_later, daemon=True).start()
        return "Отправляю в Claude."
    return "Вставил запрос в новый чат Claude. Отправьте, когда будете готовы."


def _press_enter_later():
    for _ in range(10):          # ждём, пока чат откроется и текст подставится
        time.sleep(0.8)
        hwnd = find_window()
        if hwnd and _focus(hwnd):
            time.sleep(1.2)
            if user32.GetForegroundWindow() == hwnd:   # отправляем только в окно Claude
                keyboard.send("enter")
            return
