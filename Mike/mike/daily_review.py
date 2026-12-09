"""Вечерний разбор дня (Daily Review) Mike — 100% локально, без ИИ.

Объединяет в один короткий дайджест:
- события календаря на сегодня и завтра;
- карточки SM-2 к повторению;
- записанные сегодня конспекты;
- повторяющиеся задачи, готовые к переносу в «Словарик без ИИ»;
- сколько запросов сегодня выполнено без ИИ.
"""

from __future__ import annotations

import datetime
import os

import calendar_store
import no_ai_dict
import pattern_learner
import recording_studio
import study_cards


def build_evening_review(
    date_str: str = None,
    *,
    cal_store=None,
    cards_store=None,
    conspects_dir: str = None,
    patterns_file: str = None,
    dict_file: str = None,
) -> dict:
    """Собрать структурированный вечерний итог дня и текст для чата/Telegram."""
    today = (
        datetime.date.fromisoformat(date_str)
        if date_str
        else datetime.date.today()
    )
    today_iso = today.isoformat()
    tomorrow_iso = (today + datetime.timedelta(days=1)).isoformat()

    cstore = cal_store or calendar_store.get_calendar_store()
    sstore = cards_store or study_cards.get_study_cards_store()

    today_events = cstore.list_events(event_date=today_iso)
    tomorrow_events = cstore.list_events(event_date=tomorrow_iso)
    study_stats = sstore.stats()

    # Конспекты за сегодня
    all_conspects = recording_studio.list_conspects(vault_dir=conspects_dir) if conspects_dir else recording_studio.list_conspects()
    today_conspects = []
    for c in all_conspects:
        try:
            mtime = os.path.getmtime(c["path"])
            if datetime.date.fromtimestamp(mtime).isoformat() == today_iso:
                today_conspects.append(c)
        except OSError:
            pass

    suggestions = pattern_learner.list_suggestions(patterns_file=patterns_file)
    no_ai_stats = no_ai_dict.get_stats(dict_file=dict_file)

    lines = [f"Итоги дня ({today_iso}):"]
    lines.append(f"• Событий сегодня: {len(today_events)}")
    if today_conspects:
        names = ", ".join(c.get("title") or c.get("name", "") for c in today_conspects[:3])
        lines.append(f"• Записано конспектов сегодня: {len(today_conspects)} ({names}) — можно сделать карточки SM-2.")

    due = int(study_stats.get("due", study_stats.get("due_today", 0)))
    total_cards = int(study_stats.get("total", 0))
    if due > 0:
        lines.append(f"• Карточки SM-2: ждут повторения {due} из {total_cards}.")
    elif total_cards > 0:
        lines.append(f"• Карточки SM-2: всё повторено на сегодня (всего {total_cards}).")

    if no_ai_stats.get("today_hits", 0) > 0:
        lines.append(f"• Словарик без ИИ: {no_ai_stats['today_hits']} мгновенных ответов без нагрузки на VRAM.")

    if suggestions:
        lines.append(f"• Повторяющихся задач на автоматизацию: {len(suggestions)} (можно перенести в словарик без ИИ).")

    if tomorrow_events:
        lines.append(f"\nНа завтра ({tomorrow_iso}) запланировано {len(tomorrow_events)}:")
        for ev in tomorrow_events[:5]:
            tm = f"{ev['start_time']} " if ev.get("start_time") else ""
            lines.append(f"  - {tm}{ev['title']}")
    else:
        lines.append(f"\nНа завтра ({tomorrow_iso}) пока свободно.")

    return {
        "ok": True,
        "date": today_iso,
        "tomorrow": tomorrow_iso,
        "today_events": today_events,
        "tomorrow_events": tomorrow_events,
        "today_conspects": today_conspects,
        "study_stats": study_stats,
        "pattern_suggestions": suggestions,
        "no_ai_stats": no_ai_stats,
        "text": "\n".join(lines),
    }


def carry_over_events(
    event_ids: list[str],
    *,
    to_date: str = None,
    cal_store=None,
) -> dict:
    """Перенести выбранные события на завтра (или указанную дату)."""
    target_date = to_date or (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    cstore = cal_store or calendar_store.get_calendar_store()
    moved = 0
    for eid in event_ids or []:
        try:
            res = cstore.move_event_date(str(eid), target_date)
            if res.get("ok"):
                moved += 1
        except Exception:
            pass
    return {"ok": True, "moved": moved, "to_date": target_date}
