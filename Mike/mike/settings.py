"""Пользовательские настройки Mike (settings.json) поверх значений по умолчанию из config.py.

Окно настроек в приложении читает SCHEMA и сохраняет изменения сюда; config.py править не нужно.
"""
import json
import os
import sys
import tempfile

import config

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, "settings.json")
STARTUP_FILE = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup\Mike.vbs")

# key: (подпись, тип, варианты, нужен ли перезапуск)
SCHEMA = {
    "USER_NAME":    ("Как к вам обращаться (имя пользователя)", "text", None, False),
    "VOICE_FX":     ("Голос «Джарвиса» (пространственный эффект речи)", "bool", None, False),
    "WAKE_ENABLED":   ("Слушать слово «Майк»", "bool", None, False),
    "MIC_DEVICE":     ("Микрофон", "mic", None, True),
    "WINDOW_KEY":     ("Клавиша окна Mike (нажать — открыть, ещё раз — спрятать)", "choice",
                       ["f8", "f7", "f9", "f10", "f12", "pause", "scroll lock", "off"], True),
    "DICTATE_HOTKEY": ("Клавиша диктовки (зажать — текст в активное окно)", "choice",
                       ["f9", "f8", "f7", "f10", "f12", "pause", "scroll lock", "off"], True),
    "HOTKEY":         ("Клавиша «говорить с Mike» (зажать)", "choice",
                       ["f10", "f9", "f8", "f7", "f12", "pause", "scroll lock", "off"], True),
    "STT_ENGINE":     ("Распознавание речи", "choice", ["gigaam", "whisper-gpu", "whisper-cpu"], True),
    "TTS_ENGINE":     ("Локальный синтез речи (piper / xtts-клон / sapi5)", "choice", ["piper", "xtts", "sapi5"], False),
    "JARVIS_REF_WAV": ("Образец голоса Джарвиса (WAV 6–15 с для локального XTTS)", "text", None, False),
    "VAD_SILENCE_SEC": ("Пауза перед завершением фразы (сек)", "choice", [1.0, 1.25, 1.5, 1.8, 2.2], False),
    "VOICE":          ("Русский голос Piper", "choice", ["dmitri", "denis", "ruslan", "irina"], False),
    "VOICE_EN":       ("Английский голос Piper", "choice", ["lessac", "amy", "ryan"], False),
    "VOICE_LANG":     ("Язык речи", "choice", ["auto", "ru", "en"], False),
    "VOICE_SPEED":    ("Скорость речи", "choice", [0.8, 0.9, 1.0, 1.1, 1.2, 1.3], False),
    "VOICE_VOLUME":   ("Громкость речи", "choice", [0.5, 0.75, 1.0, 1.25], False),
    "VOICE_ACTIVATION_MODE": ("Активация голоса", "choice", ["button", "wake", "continuous"], False),
    "VOICE_RESPONSE_MODE": ("Режим голосовых ответов", "choice", ["auto", "voice", "text"], False),
    "VOICE_CONTINUOUS_MODE": ("Непрерывный разговор с перебиванием", "bool", None, False),
    "SOUND_CUES":     ("Звук, когда Mike начинает слушать и принимает команду", "bool", None, False),
    "OVERLAY_ENABLED": ("Плашка «слушаю / говорю» на экране", "bool", None, False),
    "STOP_BY_VOICE":  ("Останавливать речь словом «стоп» (экспериментально)", "bool", None, False),
    "FOLLOWUP_CONVERSATION": ("Слушать уточнение после ответа без «Майк»", "bool", None, False),
    "MORNING_BRIEFING": ("Утренняя сводка при первом запуске за день", "bool", None, False),
    "HOME_CITY":      ("Город для погоды", "text", None, False),
    "CALENDAR_ICS_URL": ("Google Календарь: секретная ссылка iCal (Настройки календаря → «Секретный адрес в формате iCal»)",
                         "secret", None, False),
    "TODOIST_TOKEN":  ("Todoist: токен API (Настройки → Интеграции → Для разработчиков)", "secret", None, False),
    "ASSIST_EFFORT":  ("Усилие модели для вопросов (авто — по модели и вашей просьбе)", "choice",
                       ["auto", "low", "medium", "high", "xhigh", "max"], False),
    "TG_ENABLED":     ("Telegram: Mike отвечает в вашем боте (команды — только от привязанного владельца)", "bool", None, True),
    "TG_NOTIFY":      ("Telegram: напоминания, состояние моделей, разрешения, когда окна Mike не видно", "bool", None, False),
    "OLLAMA_VISION_MODEL": ("Модель зрения (Vision / снимок экрана)", "ollama_model", None, False),
    "TASK_MODEL":     ("Регулярные задачи ИИ: профиль модели", "choice", ["fast", "default", "deep"], False),
    "HANDNOTES_ENABLED": ("Конспекты с планшета: распознавать рукописные тетради из папки в OneDrive", "bool", None, True),
    "HANDNOTES_MAX_PER_DAY": ("Конспекты: не больше страниц в день (~3 тыс. токенов каждая)", "choice",
                              [20, 40, 80, 150], False),
    "KB_ENABLED":     ("База знаний: поиск по смыслу в разговорах, заметках и ваших папках (локально)", "bool", None, True),
    "KB_RAG":         ("Добавлять найденное из локальной базы знаний к ответу", "bool", None, False),
    "CODE_USER_MCP":  ("Код: использовать мои MCP-серверы", "bool", None, True),
    "UI_THEME":       ("Тема интерфейса", "choice", ["auto", "light", "dark"], False),
    "UI_ACCENT":      ("Цветовой акцент", "text", None, False),
    "PERFORMANCE_PROFILE": ("Профиль производительности", "choice", ["eco", "balanced", "max"], False),
    "NETWORK_ENABLED": ("Сетевой доступ для веб-инструментов", "bool", None, False),
    "SILENT_STARTUP": ("Полностью тихий запуск в фоне", "bool", None, False),
    "AUTOSTART":      ("Запускать вместе с Windows", "bool", None, False),
    "MCP_SERVERS":    ("Локальные и сетевые MCP-коннекторы (JSON)", "json", None, False),
}
LABELS = {"ollama": "Локальная Ollama", "auto": "автоматически (найти работающий)", "gigaam": "GigaAM (русская, точная)", "whisper-gpu": "Whisper large (видеокарта)",
          "whisper-cpu": "Whisper small (процессор)", "piper": "Piper (локальный нейросетевой)", "xtts": "XTTS-v2 (локальный клон голоса на GPU)", "sapi5": "Windows SAPI5 (встроенный офлайн)",
          "ru": "Русский", "en": "English", "button": "Только по кнопке", "wake": "По фразе «Привет, Mike»",
          "continuous": "Постоянное прослушивание", "voice": "Голосом", "text": "Текстом",
          "light": "Светлая", "dark": "Тёмная", "eco": "Экономичный", "balanced": "Сбалансированный", "max": "Максимальная производительность", "f9": "F9", "f8": "F8", "f7": "F7", "f10": "F10", "f12": "F12",
          "pause": "Pause", "scroll lock": "Scroll Lock", "off": "выключена",
          "fast": f"Быстрый ({config.OLLAMA_MODELS.get('fast', 'fast')})", "default": f"Основной ({config.OLLAMA_MODELS.get('default', 'default')})", "deep": f"Глубокий ({config.OLLAMA_MODELS.get('deep', 'deep')})"}
EFFORT_LABELS = {"auto": "авто", "low": "низкое", "medium": "среднее", "high": "высокое",
                 "xhigh": "очень высокое", "max": "максимум (дорого)"}


def _parse_bool(value):
    """Безопасно разобрать bool из JSON или интерфейса; не считать строку «false» истиной."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ("true", "1", "yes", "on", "да"):
            return True
        if normalized in ("false", "0", "no", "off", "нет", ""):
            return False
    raise ValueError("Ожидалось логическое значение.")


def _load():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}


def _atomic_save(data):
    """Записать settings.json атомарно: при сбое не оставить обрезанный файл."""
    directory = os.path.dirname(os.path.abspath(SETTINGS_FILE))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".mike-settings-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, SETTINGS_FILE)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def _normalize_loaded(key, value):
    """Reject malformed persisted values instead of applying them to runtime config."""
    kind, options = SCHEMA[key][1], SCHEMA[key][2]
    if kind == "mic":
        allowed = ["auto"] + [name for _, name in audio_devices_list()]
        for option in allowed:
            if value == option or str(value) == str(option):
                return option
        raise ValueError("Недоступный микрофон")
    if kind == "bool":
        return _parse_bool(value)
    if kind == "choice":
        if options:
            for option in options:
                if value == option or str(value) == str(option):
                    return option
            raise ValueError("Недопустимый вариант")
    if kind == "ollama_model":
        if not isinstance(value, str):
            raise ValueError("Ожидалось имя модели Ollama")
        cleaned = value.strip()[:120]
        if not cleaned or any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("Некорректное имя модели Ollama")
        return cleaned
    if kind == "text":
        if not isinstance(value, str):
            raise ValueError("Ожидалась строка")
        return value.strip()[:80]
    if kind == "secret":
        if not isinstance(value, str):
            raise ValueError("Ожидалась строка секрета")
        return value[:600]
    if kind == "json":
        return value
    return value


def apply():
    """Подставить сохранённые настройки в config при запуске."""
    import secret_store
    data, migrate = _load(), False
    for key, value in data.items():
        if key in SCHEMA and key != "AUTOSTART":
            try:
                value = _normalize_loaded(key, value)
            except (ValueError, TypeError):
                print(f"настройка {key}: некорректное значение; пропущена")
                continue
            if key == "MCP_SERVERS":
                try:
                    from mcp_connectors import validate_config
                    value = validate_config(value)
                except (ValueError, TypeError) as exc:
                    print(f"настройки MCP повреждены; коннекторы отключены: {type(exc).__name__}")
                    value = {"servers": []}
            if SCHEMA[key][1] == "secret" and value:
                try:
                    if not str(value).startswith(secret_store.PREFIX):
                        data[key], migrate = secret_store.protect(value), True  # legacy key -> DPAPI
                    value = secret_store.unprotect(data[key])
                except Exception as exc:
                    print(f"секрет {key}: шифрование/расшифровка недоступны; настройка пропущена ({type(exc).__name__})")
                    continue
            setattr(config, key, value)
            if key == "OLLAMA_VISION_MODEL":
                config.VISION_MODEL = value
    if migrate:
        try:
            _atomic_save(data)
        except OSError as exc:
            print(f"секреты: миграция настроек не записана ({type(exc).__name__}); старые значения сохранены")


def current() -> dict:
    """Текущие значения и описание полей — для окна настроек."""
    out = []
    for key, (label, kind, options, restart) in SCHEMA.items():
        value = autostart_enabled() if key == "AUTOSTART" else getattr(config, key, None)
        if kind == "secret":
            value = bool(value)        # сам секрет в окно не отдаём — только «сохранён ли»
        elif kind == "json":
            value = json.dumps(value or {"servers": []}, ensure_ascii=False, indent=2)
        if kind == "mic":
            options = ["auto"] + [name for _, name in audio_devices_list()]
            kind = "choice"
        elif kind == "ollama_model":
            options = ollama_models_list()
            kind = "choice" if options else "text"
        labels = EFFORT_LABELS if key == "ASSIST_EFFORT" else LABELS
        out.append({"key": key, "label": label, "kind": kind, "value": value, "restart": restart,
                    "options": [{"value": o, "label": labels.get(o, str(o))} for o in (options or [])]})
    return out


def audio_devices_list():
    import audio_devices
    return audio_devices.list_inputs()


def ollama_models_list():
    """Список уже установленных моделей Ollama для выбора в настройках (без автоскачивания)."""
    models = []
    try:
        import local_llm
        models = list(local_llm.list_models(timeout=1.5) or [])
    except Exception:
        models = []
    seen = set()
    out = []
    candidates = [getattr(config, "OLLAMA_VISION_MODEL", "")] + list(models) + list((getattr(config, "OLLAMA_MODELS", {}) or {}).values())
    for name in candidates:
        cleaned = str(name or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def save(changes: dict) -> bool:
    """Сохранить изменения; сначала надёжно записать, затем менять runtime config."""
    original = _load()
    data = dict(original)
    changes = dict(changes)
    if "MCP_SERVERS" in changes:
        try:
            from mcp_connectors import validate_config
            raw = changes["MCP_SERVERS"]
            changes["MCP_SERVERS"] = validate_config(json.loads(raw) if isinstance(raw, str) else raw)
        except (ValueError, json.JSONDecodeError) as exc:
            raise ValueError(f"Настройки MCP: {exc}") from exc
    need_restart = False
    updates = {}
    autostart_change = None
    for key, value in changes.items():
        if key not in SCHEMA:
            continue
        kind, options, restart = SCHEMA[key][1], SCHEMA[key][2], SCHEMA[key][3]
        if kind == "mic":
            options = ["auto"] + [name for _, name in audio_devices_list()]
        if kind == "bool":
            value = _parse_bool(value)
        elif kind == "ollama_model":
            value = str(value).strip()[:120]
            if not value or any(ord(ch) < 32 for ch in value):
                continue
        elif kind == "text":
            value = str(value).strip()[:80]
            if not value:
                continue
        elif kind == "json":
            pass
        elif kind == "secret":
            value = str(value).strip()
            if not value:
                continue
            value = "" if value == "-" else value[:600]
        elif options:
            matched = [o for o in options if value == o or str(o) == str(value)]
            if not matched:
                continue
            value = matched[0]
        if key == "AUTOSTART":
            autostart_change = value
            data[key] = value
            continue
        if getattr(config, key, None) != value and restart:
            need_restart = True
        if kind == "secret":
            import secret_store
            data[key] = secret_store.protect(value) if value else ""
        else:
            data[key] = value
        updates[key] = value

    _atomic_save(data)
    if autostart_change is not None:
        try:
            set_autostart(autostart_change)
        except Exception:
            # Settings file is rolled back; try to restore registry state as well.
            try:
                set_autostart(_parse_bool(original.get("AUTOSTART", False)))
            except Exception:
                pass
            try:
                _atomic_save(original)
            except OSError:
                pass
            raise
    for key, value in updates.items():
        setattr(config, key, value)
        if key == "OLLAMA_VISION_MODEL":
            config.VISION_MODEL = value
    return need_restart


# ---------- автозапуск ----------
# Обычная запись автозагрузки пользователя (HKCU\...\Run), как у Telegram и Discord: видна в
# «Диспетчер задач → Автозагрузка». Задержку 30 с делает сам Mike (ключ --autostart) — без скриптов .vbs,
# которые удаляют «чистильщики» и антивирусы. При каждом запуске Mike проверяет, что запись на месте.
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Mike"


def autostart_command() -> str:
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    return f'"{pythonw}" "{os.path.join(HERE, "mike.py")}" --autostart'


def _run_value():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def autostart_enabled() -> bool:
    return bool(_run_value()) or os.path.exists(STARTUP_FILE)


def set_autostart(on: bool):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass
    if os.path.exists(STARTUP_FILE):   # старый способ (Mike.vbs) больше не нужен
        os.remove(STARTUP_FILE)


def ensure_autostart() -> str:
    """При запуске Mike: если автозапуск включён, а запись пропала или указывает на старый путь — вернуть."""
    try:
        enabled = _parse_bool(_load().get("AUTOSTART", False))
    except ValueError:
        enabled = False
    if not enabled:
        return ""
    if _run_value() == autostart_command():
        return ""
    set_autostart(True)
    return "автозапуск восстановлен"
