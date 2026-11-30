"""Слежение за лимитами подписки Claude: каждые 10% — сообщение от Mike.

Данные берутся из `claude -p /usage` (запрос не тратит лимит):
  Current session: 73% used · resets Nov 16, 6:39pm (Europe/Moscow)
  Current week (all models): 64% used · resets Nov 17, 8:59am (Europe/Moscow)
"""
import json
import os
import re
import subprocess
import threading
import time

import config

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "usage_state.json")
RX = re.compile(r"Current (session|week)(?: \(([^)]+)\))?:\s*(\d+)% used(?:\s*·\s*resets (.+))?")
MONTHS = {"Jan": "янв", "Feb": "фев", "Mar": "мар", "Apr": "апр", "May": "мая", "Jun": "июн",
          "Jul": "июл", "Aug": "авг", "Sep": "сен", "Oct": "окт", "Nov": "ноя", "Dec": "дек"}


def _reset_ru(s: str) -> str:
    """'Nov 16, 6:39pm (Europe/Moscow)' -> '16 ноя, 18:39'."""
    m = re.match(r"(\w{3}) (\d+), (\d+)(?::(\d+))?\s*(am|pm)", s or "")
    if not m:
        return (s or "").split(" (")[0]
    mon, day, h, mi, ap = m.groups()
    h = int(h) % 12 + (12 if ap == "pm" else 0)
    return f"{day} {MONTHS.get(mon, mon)}, {h:02d}:{int(mi or 0):02d}"


def _label(kind: str, sub) -> str:
    if kind == "session":
        return "лимита текущей сессии"
    if not sub or sub.lower() == "all models":
        return "недельного лимита"
    return f"недельного лимита модели {sub}"


def fetch(exe: str) -> list:
    """[{key, label, pct, resets}] или [] при ошибке."""
    try:
        r = subprocess.run([exe, "-p", "/usage"], capture_output=True, text=True, encoding="utf-8",
                           timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    except Exception as e:
        print("лимит:", e)
        return []
    out = []
    for kind, sub, pct, resets in RX.findall(r.stdout or ""):
        out.append({"key": f"{kind}:{sub or 'all'}", "label": _label(kind, sub),
                    "short": "сессия" if kind == "session" else ("неделя" if not sub or sub.lower() == "all models" else sub),
                    "pct": int(pct), "resets": _reset_ru(resets)})
    return out


class Monitor:
    def __init__(self, get_exe, notify, on_update):
        self.get_exe = get_exe        # () -> путь к claude
        self.notify = notify          # (text) -> сообщение пользователю
        self.on_update = on_update    # (limits) -> показать проценты в окне
        self.limits = []
        self._lock = threading.Lock()
        self._state = self._load()

    def _load(self):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self):
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(self._state, f, ensure_ascii=False)
        except OSError:
            pass

    def check(self):
        if not self._lock.acquire(blocking=False):
            return
        try:
            exe = self.get_exe()
            limits = fetch(exe) if exe else []
            if not limits:
                return
            self.limits = limits
            self.on_update(limits)
            step = config.USAGE_STEP
            for lim in limits:
                key, pct = lim["key"], lim["pct"]
                decile = pct // step
                prev = self._state.get(key)
                if prev is None or pct < prev["pct"] - 5:
                    # первый запуск или лимит сбросился — запоминаем без уведомления
                    self._state[key] = {"pct": pct, "decile": decile}
                    continue
                if decile > prev["decile"] and decile > 0:
                    msg = (f"Сэр, использовано {decile * step}% {lim['label']}"
                           + (f". Сброс {lim['resets']}." if lim["resets"] else "."))
                    print(f"[лимит] {msg}")
                    self.notify(msg)
                self._state[key] = {"pct": pct, "decile": max(decile, prev["decile"])}
            self._save()
        finally:
            self._lock.release()

    def check_soon(self):
        threading.Thread(target=self.check, daemon=True).start()

    def loop(self):
        while True:
            self.check()
            time.sleep(config.USAGE_CHECK_MIN * 60)

    def summary(self) -> str:
        if not self.limits:
            return "Пока не знаю, сколько лимита использовано. Проверю и скажу."
        parts = [f"{l['short']} — {l['pct']}%" + (f", сброс {l['resets']}" if l["resets"] else "") for l in self.limits]
        return "Использовано: " + "; ".join(parts) + "."
