"""Обучение на повторяющихся задачах Mike: замечает частые запросы (3+ раза) и предлагает создать навык/правило."""

from __future__ import annotations

import json
import os
import re
import threading
import time

import catalog_presets

_LOCK = threading.Lock()
_HERE = os.path.dirname(os.path.abspath(__file__))
_PATTERNS_FILE = os.path.join(_HERE, "cache", "task_patterns.json")
REPEAT_THRESHOLD = 3


def normalize_task_signature(text: str) -> str:
    """Нормализовать текст задачи (убрать числа, даты и пунктуацию), чтобы находить повторы."""
    s = str(text or "").strip().lower()
    s = re.sub(r"\b\d{1,4}[-./:]\d{1,2}(?:[-./:]\d{1,4})?\b", " <date> ", s)
    s = re.sub(r"\b\d+\b", " <num> ", s)
    s = re.sub(r"[^\wа-яА-ЯёЁ\s<>]+", " ", s)
    tokens = [w for w in s.split() if len(w) > 1][:10]
    return " ".join(tokens)


def _load(path: str) -> dict:
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"patterns": {}}


def _save(data: dict, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def record_task(text: str, *, last_reply: str = "", patterns_file: str = None, threshold: int = REPEAT_THRESHOLD) -> dict:
    """Зафиксировать задачу пользователя; если она повторилась >= threshold раз — вернуть предложение навыка."""
    sig = normalize_task_signature(text)
    if len(sig) < 6:
        return {"ok": False, "skipped": True}
    path = patterns_file or _PATTERNS_FILE
    now = time.time()
    with _LOCK:
        data = _load(path)
        patterns = data.setdefault("patterns", {})
        rec = patterns.get(sig) or {
            "signature": sig,
            "sample": str(text or "").strip()[:180],
            "count": 0,
            "status": "tracking",
            "last_seen": now,
        }
        rec["count"] = int(rec.get("count", 0)) + 1
        rec["sample"] = str(text or "").strip()[:180]
        rec["last_seen"] = now
        clean_reply = str(last_reply or "").strip()
        if clean_reply:
            rec["last_reply"] = clean_reply[:800]
        if rec["count"] >= 2 and rec.get("last_reply") and len(rec["last_reply"]) <= 600:
            rec["no_ai_ready"] = True
        eff_threshold = 2 if rec.get("no_ai_ready") else max(2, int(threshold))
        if rec["count"] >= eff_threshold and rec.get("status") == "tracking":
            rec["status"] = "suggested"
        patterns[sig] = rec
        _save(data, path)
    return {
        "ok": True,
        "signature": sig,
        "count": rec["count"],
        "suggested": rec["status"] == "suggested",
        "pattern": rec,
    }


def list_suggestions(*, patterns_file: str = None) -> list:
    path = patterns_file or _PATTERNS_FILE
    with _LOCK:
        data = _load(path)
    out = [
        p for p in (data.get("patterns") or {}).values()
        if isinstance(p, dict) and p.get("status") == "suggested"
    ]
    out.sort(key=lambda x: (x.get("count", 0), x.get("last_seen", 0)), reverse=True)
    return out[:15]


def promote_to_skill(
    signature: str,
    *,
    name: str = None,
    kind: str = "skills",
    patterns_file: str = None,
    state_file: str = None,
) -> dict:
    """Превратить повторяющуюся задачу в постоянный навык или правило Mike в один клик."""
    sig = str(signature or "").strip()
    path = patterns_file or _PATTERNS_FILE
    with _LOCK:
        data = _load(path)
        rec = (data.get("patterns") or {}).get(sig)
        if not rec:
            return {"ok": False, "error": "Повторяющаяся задача не найдена."}
        sample = rec.get("sample") or sig
        rec["status"] = "promoted"
        _save(data, path)

    title = str(name or f"Авто-навык: {sample[:36]}").strip()
    desc = f"Создано из повторяющейся задачи ({rec.get('count', 3)}×): {sample[:100]}"
    triggers = [w for w in sig.split() if not w.startswith("<") and len(w) >= 3][:6]

    if str(kind or "skills").lower() == "rules":
        res = catalog_presets.add_custom_rule(
            title,
            desc,
            f"- При повторяющемся запросе «{sample}» выполняй его по короткому проверенному шаблону без лишних уточнений.",
            state_file=state_file,
        )
    else:
        res = catalog_presets.add_custom_skill(
            title,
            desc,
            f"Пользователь регулярно выполняет задачу: «{sample}». Выполняй её чётко, в одном стабильном формате и проверяй результат.",
            triggers=triggers,
            state_file=state_file,
        )
    return {"ok": bool(res.get("ok")), "promoted": title, "result": res}


def dismiss_suggestion(signature: str, *, patterns_file: str = None) -> dict:
    sig = str(signature or "").strip()
    path = patterns_file or _PATTERNS_FILE
    with _LOCK:
        data = _load(path)
        rec = (data.get("patterns") or {}).get(sig)
        if not rec:
            return {"ok": False, "error": "Запись не найдена."}
        rec["status"] = "dismissed"
        _save(data, path)
    return {"ok": True, "dismissed": sig}


def promote_to_no_ai(
    signature: str,
    *,
    response: str = None,
    patterns_file: str = None,
    dict_file: str = None,
) -> dict:
    """Перенести повторяющийся запрос в локальный «Словарик без ИИ» в один клик."""
    import no_ai_dict

    sig = str(signature or "").strip()
    path = patterns_file or _PATTERNS_FILE
    with _LOCK:
        data = _load(path)
        rec = (data.get("patterns") or {}).get(sig)
        if not rec:
            return {"ok": False, "error": "Повторяющаяся задача не найдена."}
        trigger = rec.get("sample") or sig
        reply_text = str(response if response is not None else rec.get("last_reply") or "").strip()
        if not reply_text:
            return {"ok": False, "error": "Нет сохранённого ответа для словарика без ИИ — укажите текст ответа."}
        rec["status"] = "promoted_no_ai"
        rec["last_reply"] = reply_text[:800]
        _save(data, path)

    res = no_ai_dict.add_entry(trigger, reply_text, source="auto_pattern", dict_file=dict_file)
    return {"ok": bool(res.get("ok")), "entry": res.get("entry"), "error": res.get("error", "")}
