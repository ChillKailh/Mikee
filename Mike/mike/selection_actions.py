"""Глобальный хоткей по выделенному тексту (Ctrl+Alt+M) и 4 быстрых действия Mike.

Действия:
  - explain     : объяснить простыми словами (через локальную модель)
  - translate   : перевести RU ↔ EN
  - study_card  : мгновенно сохранить в колоду карточек SM-2 (без ИИ)
  - calendar    : мгновенно распознать дату/время и добавить в календарь (без ИИ)
"""

from __future__ import annotations

import datetime
import re
import time

import calendar_store
import study_cards

ACTIONS = {
    "explain": "Объясни проще",
    "translate": "Переведи RU↔EN",
    "study_card": "В карточку SM-2",
    "calendar": "В календарь",
}


def _detect_mostly_latin(text: str) -> bool:
    lat = len(re.findall(r"[A-Za-z]", text))
    cyr = len(re.findall(r"[А-Яа-яЁё]", text))
    return lat > cyr


def _parse_quick_event(text: str) -> tuple[str, str, str]:
    """Вытащить (date_str, time_str, title) из произвольного выделенного текста."""
    s = " ".join(str(text or "").split()).strip()
    today = datetime.date.today()
    date_str = today.isoformat()
    time_str = ""

    m_iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", s)
    if m_iso:
        date_str = m_iso.group(1)
    elif re.search(r"\bзавтра\b", s, re.IGNORECASE):
        date_str = (today + datetime.timedelta(days=1)).isoformat()
    elif re.search(r"\bпослезавтра\b", s, re.IGNORECASE):
        date_str = (today + datetime.timedelta(days=2)).isoformat()
    else:
        m_ru = re.search(r"\b(\d{1,2})\.(\d{1,2})(?:\.(20\d{2}))?\b", s)
        if m_ru:
            day, mon = int(m_ru.group(1)), int(m_ru.group(2))
            yr = int(m_ru.group(3)) if m_ru.group(3) else today.year
            try:
                date_str = datetime.date(yr, mon, day).isoformat()
            except ValueError:
                pass

    m_time = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", s)
    if m_time:
        time_str = f"{int(m_time.group(1)):02d}:{m_time.group(2)}"

    title = s[:120] or "Событие из выделения"
    return date_str, time_str, title


def execute_selection_action(
    action: str,
    selected_text: str,
    *,
    cal_store=None,
    cards_store=None,
) -> dict:
    """Выполнить быстрое действие для выделенного текста.

    Для `study_card` и `calendar` выполняется локально без ИИ.
    Для `explain` и `translate` возвращает готовый промпт для LLM (`needs_llm=True`).
    """
    act = str(action or "").strip().lower()
    text = str(selected_text or "").strip()
    if not text:
        return {"ok": False, "error": "Нет выделенного текста."}
    if act not in ACTIONS:
        return {"ok": False, "error": f"Неизвестное действие: {act}"}

    if act == "study_card":
        store = cards_store or study_cards.get_study_cards_store()
        # Если в тексте есть разделитель «—» или «:», делим на вопрос/ответ
        m_sep = re.match(r"^(.{3,120}?)\s*(?:—|--|:)\s*(.{3,})$", text, re.DOTALL)
        if m_sep:
            front, back = m_sep.group(1).strip(), m_sep.group(2).strip()[:600]
        else:
            front = f"Что означает / запомнить: {text[:100]}"
            back = text[:600]
        res = store.add_card(front, back, deck="Быстрые карточки", source_file="selection")
        return {
            "ok": bool(res.get("ok", True)),
            "needs_llm": False,
            "action": act,
            "reply": f"Карточка SM-2 добавлена в колоду «Быстрые карточки»: {front[:80]}",
            "card": res,
        }

    if act == "calendar":
        store = cal_store or calendar_store.get_calendar_store()
        date_str, time_str, title = _parse_quick_event(text)
        ev = store.add_event(title, date_str, start_time=time_str, category="personal", source="selection")
        when = f"{date_str} {time_str}".strip()
        return {
            "ok": bool(ev.get("ok", True)),
            "needs_llm": False,
            "action": act,
            "reply": f"Добавлено в календарь на {when}: {title}",
            "event": ev,
        }

    if act == "explain":
        return {
            "ok": True,
            "needs_llm": True,
            "action": act,
            "prompt": f"Объясни этот фрагмент простыми словами, коротко и по делу (3–5 предложений):\n\n{text[:3000]}",
        }

    # translate
    direction = "на русский" if _detect_mostly_latin(text) else "на английский"
    return {
        "ok": True,
        "needs_llm": True,
        "action": act,
        "prompt": f"Переведи точно и естественно {direction} (только перевод, без лишних вступлений):\n\n{text[:3000]}",
    }


def capture_selected_text_windows() -> str:
    """Безопасно скопировать выделенный текст в Windows с сохранением буфера обмена."""
    try:
        import keyboard  # type: ignore
        import pyperclip  # type: ignore
    except Exception:
        return ""
    prev = ""
    try:
        prev = pyperclip.paste() or ""
    except Exception:
        pass
    try:
        pyperclip.copy("")
        keyboard.send("ctrl+c")
        time.sleep(0.14)
        selected = (pyperclip.paste() or "").strip()
    except Exception:
        selected = ""
    finally:
        try:
            if prev:
                pyperclip.copy(prev)
        except Exception:
            pass
    return selected


def register_selection_hotkey(on_trigger, *, hotkey: str = "ctrl+alt+m") -> dict:
    """Зарегистрировать глобальный хоткей выделения (Windows)."""
    try:
        import keyboard  # type: ignore
    except Exception as exc:
        return {"ok": False, "error": f"Модуль keyboard недоступен: {exc}"}

    def _cb():
        txt = capture_selected_text_windows()
        if callable(on_trigger):
            on_trigger(txt)

    try:
        keyboard.add_hotkey(hotkey, _cb, suppress=False)
        return {"ok": True, "hotkey": hotkey}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
