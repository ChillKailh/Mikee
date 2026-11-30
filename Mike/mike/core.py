"""Общее состояние Mike, которое нужно всем частям: окно, состояние разговора, «занят», «прервать».

Здесь только сами объекты, без логики. mike.py и его модули берут их отсюда (from core import state, …),
поэтому это одни и те же объекты везде — и в тестах (mike.state — тот же словарь).
"""
import threading

from ui import UI

ui = UI()

# состояние разговора и режимов; меняют голос, окно, Telegram и фоновые задачи
state = {"session_id": None, "level": None,  # level: None=авто, fast/default/deep
         "wake": False, "quiet_until": 0, "recording": None}

busy = threading.Lock()              # Mike выполняет команду — новая ждёт
_cancel_flag = threading.Event()     # «Прервать» / F10: запросы к Claude, которых вы ждёте, прекращаются
