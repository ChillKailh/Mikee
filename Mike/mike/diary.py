"""Дневник Mike: «запиши в дневник …» — без ИИ; раз в неделю — разбор недели (ИИ),
раз в месяц — напоминание навести порядок в памяти. Файл diary.md — обычный текст, его можно читать и править."""
import datetime as dt
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DIARY_FILE = os.path.join(HERE, "diary.md")
STAMPS_FILE = os.path.join(HERE, "cache", "housekeeping.json")
LINE = re.compile(r"^- (\d\d\.\d\d\.\d{4} \d\d:\d\d) — (.+)$")


def add(text: str) -> str:
    text = " ".join(text.split())
    with open(DIARY_FILE, "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%d.%m.%Y %H:%M} — {text}\n")
    return text


def entries(days: int = 7) -> list:
    """[(datetime, текст)] за последние days дней (разборы недели не входят)."""
    since = dt.datetime.now() - dt.timedelta(days=days)
    out = []
    try:
        with open(DIARY_FILE, encoding="utf-8") as f:
            for line in f:
                m = LINE.match(line.strip())
                if m:
                    when = dt.datetime.strptime(m.group(1), "%d.%m.%Y %H:%M")
                    if when >= since:
                        out.append((when, m.group(2)))
    except (OSError, UnicodeError):
        pass
    return out


def add_review(text: str):
    with open(DIARY_FILE, "a", encoding="utf-8") as f:
        f.write(f"\n## Разбор недели — {dt.datetime.now():%d.%m.%Y}\n\n{text.strip()}\n\n")


def week_material(history: list, limit: int = 7000) -> str:
    """Что дать ИИ для разбора: записи дневника за 7 дней + ваши вопросы Mike за неделю (только вопросы)."""
    parts = []
    notes = entries(7)
    if notes:
        parts.append("Записи дневника:\n" + "\n".join(f"- {w:%a %d.%m %H:%M}: {t}" for w, t in notes))
    since = dt.datetime.now() - dt.timedelta(days=7)
    asks = []
    for m in history:
        ts = m.get("ts")
        if m.get("role") == "user" and isinstance(ts, (int, float)) and dt.datetime.fromtimestamp(ts) >= since:
            asks.append(f"- {dt.datetime.fromtimestamp(ts):%a %H:%M}: {str(m.get('text', ''))[:100]}")
    if asks:
        parts.append("О чём вы просили Mike за неделю:\n" + "\n".join(asks[-60:]))
    return "\n\n".join(parts)[:limit]


# ---------- когда пора: разбор по воскресеньям, память — 1-го числа (с «догоном», если ПК был выключен) ----------
def _stamps() -> dict:
    try:
        with open(STAMPS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        clean = {}
        for key, value in data.items():
            if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            try:
                if math.isfinite(float(value)):
                    clean[key] = value
            except (TypeError, ValueError, OverflowError):
                continue
        return clean
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}


def mark(kind: str, when: dt.datetime = None):
    data = _stamps()
    data[kind] = (when or dt.datetime.now()).timestamp()
    os.makedirs(os.path.dirname(STAMPS_FILE), exist_ok=True)
    with open(STAMPS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def last_review_slot(now: dt.datetime, weekday: int, hhmm: str) -> dt.datetime:
    """Последний прошедший момент «день недели + время» (например, воскресенье 20:00)."""
    h, m = map(int, hhmm.split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0) - dt.timedelta(days=(now.weekday() - weekday) % 7)
    return slot if slot <= now else slot - dt.timedelta(days=7)


def due(kind: str, now: dt.datetime, weekday: int = 6, hhmm: str = "20:00") -> bool:
    """Пора ли: review — последнее воскресенье 20:00 прошло, а разбора после него не было (но не старше 2 дней);
    memory — наступил новый месяц (с 12:00 1-го числа)."""
    stamps = _stamps()
    if kind not in stamps:   # первый запуск: отсчёт с сегодняшнего дня, без внезапного разбора «за прошлое»
        mark(kind, now)
        return False
    last = stamps[kind]
    if kind == "review":
        slot = last_review_slot(now, weekday, hhmm)
        return last < slot.timestamp() and now - slot < dt.timedelta(days=2)
    if kind == "memory":
        slot = now.replace(day=1, hour=12, minute=0, second=0, microsecond=0)
        return now >= slot and last < slot.timestamp()
    return False
