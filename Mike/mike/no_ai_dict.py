"""Самообучаемый локальный «Словарик без ИИ» Mike.

Позволяет мгновенно отвечать на повторяющиеся однотипные запросы за <1 мс
без загрузки Ollama в VRAM, а также вручную или автоматически (через
pattern_learner) добавлять, редактировать и удалять быстрые ответы.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time

_LOCK = threading.Lock()
_HERE = os.path.dirname(os.path.abspath(__file__))
_DICT_FILE = os.path.join(_HERE, "cache", "no_ai_dict.json")


def normalize_key(text: str) -> str:
    """Нормализовать фразу-триггер для устойчивого поиска без учёта регистра и знаков."""
    s = str(text or "").strip().lower()
    s = re.sub(r"[^\wа-яА-ЯёЁ\s]+", " ", s)
    tokens = [w for w in s.split() if w]
    return " ".join(tokens[:16])


def _load(path: str) -> dict:
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("entries", {})
                data.setdefault("daily_hits", {})
                return data
        except Exception:
            pass
    return {"entries": {}, "daily_hits": {}}


def _save(data: dict, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def add_entry(
    trigger: str,
    response: str,
    *,
    source: str = "manual",
    dict_file: str = None,
) -> dict:
    """Добавить или обновить запись в словарике без ИИ."""
    trig = str(trigger or "").strip()
    resp = str(response or "").strip()
    key = normalize_key(trig)
    if len(key) < 2:
        return {"ok": False, "error": "Слишком короткий триггер."}
    if not resp:
        return {"ok": False, "error": "Пустой ответ."}

    path = dict_file or _DICT_FILE
    now = time.time()
    with _LOCK:
        data = _load(path)
        entries = data.setdefault("entries", {})
        prev = entries.get(key) or {}
        entries[key] = {
            "key": key,
            "trigger": trig[:200],
            "response": resp[:2000],
            "source": str(source or "manual"),
            "hits": int(prev.get("hits", 0)),
            "created_at": prev.get("created_at", now),
            "updated_at": now,
        }
        _save(data, path)
        entry = dict(entries[key])
    return {"ok": True, "entry": entry}


def remove_entry(trigger_or_key: str, *, dict_file: str = None) -> dict:
    """Удалить запись из словарика без ИИ по триггеру или нормализованному ключу."""
    raw = str(trigger_or_key or "").strip()
    key = normalize_key(raw)
    path = dict_file or _DICT_FILE
    with _LOCK:
        data = _load(path)
        entries = data.setdefault("entries", {})
        target = raw if raw in entries else (key if key in entries else "")
        if not target:
            return {"ok": False, "error": "Запись в словарике без ИИ не найдена."}
        removed = entries.pop(target)
        _save(data, path)
    return {"ok": True, "removed": removed}


def list_entries(*, dict_file: str = None) -> list[dict]:
    """Вернуть список всех записей словарика, отсортированный по частоте использования."""
    path = dict_file or _DICT_FILE
    with _LOCK:
        data = _load(path)
    items = [v for v in (data.get("entries") or {}).values() if isinstance(v, dict)]
    items.sort(key=lambda x: (int(x.get("hits", 0)), float(x.get("updated_at", 0))), reverse=True)
    return items


def match(text: str, *, dict_file: str = None, record_hit: bool = True) -> dict | None:
    """Найти точное нормализованное совпадение в словарике без ИИ."""
    key = normalize_key(text)
    if len(key) < 2:
        return None
    path = dict_file or _DICT_FILE
    with _LOCK:
        data = _load(path)
        entries = data.get("entries") or {}
        rec = entries.get(key)
        if not isinstance(rec, dict) or not rec.get("response"):
            return None
        if record_hit:
            rec["hits"] = int(rec.get("hits", 0)) + 1
            rec["last_hit"] = time.time()
            today = time.strftime("%Y-%m-%d")
            daily = data.setdefault("daily_hits", {})
            daily[today] = int(daily.get(today, 0)) + 1
            # Храним счётчик только за последние 30 дней
            if len(daily) > 35:
                for old_day in sorted(daily.keys())[:-30]:
                    daily.pop(old_day, None)
            _save(data, path)
        return dict(rec)


def get_stats(*, dict_file: str = None) -> dict:
    """Вернуть статистику словарика: число записей, попаданий сегодня и всего."""
    path = dict_file or _DICT_FILE
    today = time.strftime("%Y-%m-%d")
    with _LOCK:
        data = _load(path)
    entries = [v for v in (data.get("entries") or {}).values() if isinstance(v, dict)]
    total_hits = sum(int(e.get("hits", 0)) for e in entries)
    today_hits = int((data.get("daily_hits") or {}).get(today, 0))
    return {
        "entries_count": len(entries),
        "today_hits": today_hits,
        "total_hits": total_hits,
    }


def parse_inline_command(text: str) -> dict | None:
    """Распознать голосовую/текстовую команду управления словариком без ИИ.

    Примеры:
      - «запомни без ии: мой ip -> 192.168.1.50»
      - «добавь в словарик без ии: расписание звонков = первая пара в 8:30»
      - «удали без ии: мой ip»
    """
    s = str(text or "").strip()
    m_add = re.match(
        r"^(?:запомни|добавь(?:\s+в\s+словарик)?)\s+без\s+ии\s*[:\-—]\s*(.+?)\s*(?:->|=>|=|—)\s*(.+)$",
        s,
        re.IGNORECASE | re.DOTALL,
    )
    if m_add:
        return {"action": "add", "trigger": m_add.group(1).strip(), "response": m_add.group(2).strip()}

    m_del = re.match(
        r"^(?:удали|забудь|убери)\s+(?:из\s+словарика\s+)?без\s+ии\s*[:\-—]\s*(.+)$",
        s,
        re.IGNORECASE,
    )
    if m_del:
        return {"action": "remove", "trigger": m_del.group(1).strip()}

    return None
