"""Общее состояние Mike, которое нужно всем частям: окно, состояние разговора, «занят», «прервать».

Здесь только сами объекты, без логики. mike.py и его модули берут их отсюда (from core import state, …),
поэтому это одни и те же объекты везде — и в тестах (mike.state — тот же словарь).
"""
import threading
import time

from ui import UI

ui = UI()

# состояние разговора и режимов; меняют голос, окно, Telegram и фоновые задачи
state = {"session_id": None, "level": None,  # level: None=авто, fast/default/deep
         "wake": False, "quiet_until": 0, "recording": None}

PENDING_CONFIRM_TTL_SEC = 300


def set_pending(value):
    """Сохранить одноразовый запрос подтверждения с монотонной отметкой времени."""
    if not isinstance(value, dict) or not value:
        raise ValueError("Ожидался непустой запрос подтверждения.")
    pending = dict(value)
    pending["_created_at"] = time.monotonic()
    state["pending"] = pending
    return pending


def pending_is_fresh(pending, *, now=None) -> bool:
    """Проверить срок действия подтверждения; отсутствие метки означает отказ."""
    if not isinstance(pending, dict):
        return False
    created = pending.get("_created_at")
    if isinstance(created, bool) or not isinstance(created, (int, float)):
        return False
    current = time.monotonic() if now is None else now
    try:
        age = float(current) - float(created)
    except (TypeError, ValueError, OverflowError):
        return False
    return 0 <= age <= PENDING_CONFIRM_TTL_SEC

busy = threading.Lock()              # Mike выполняет команду — новая ждёт
_cancel_flag = threading.Event()     # «Прервать» / F10: запросы к локальной модели, которых вы ждёте, прекращаются
