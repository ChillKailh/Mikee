"""Команды Mike для компьютера без ИИ: звук (громкость, звук программ, устройство вывода), файлы и папки,
нагрузка (что грузит компьютер, место на дисках, зависшие программы).

Перенесено из mike.py без изменений логики. mike.py берёт отсюда sound_command, file_command, pc_command.
"""
import os
import re
import subprocess
import time

import builtin
import desktop
import pc
import sound
import tool_registry
from core import set_pending, state, ui


_COMMAND_DESCRIPTORS = {
    "sound.read": tool_registry.ToolDescriptor(
        "desktop.sound_settings_read", "desktop", "read", title="Проверить настройки звука", sensitive=True,
    ),
    "sound.write": tool_registry.ToolDescriptor(
        "desktop.sound_settings_write", "desktop", "write", title="Изменить настройки звука",
    ),
    "file.search": tool_registry.ToolDescriptor(
        "desktop.file_search", "desktop", "read", title="Искать файлы", sensitive=True,
    ),
    "file.open": tool_registry.ToolDescriptor(
        "desktop.file_open", "desktop", "system", title="Открыть файл или папку",
    ),
    "pc.load": tool_registry.ToolDescriptor(
        "desktop.inspect_load", "desktop", "read", title="Проверить нагрузку компьютера", sensitive=True,
    ),
    "pc.storage": tool_registry.ToolDescriptor(
        "desktop.inspect_storage", "desktop", "read", title="Проверить место на дисках", sensitive=True,
    ),
    "pc.windows": tool_registry.ToolDescriptor(
        "desktop.inspect_windows", "desktop", "read", title="Найти зависшие окна", sensitive=True,
    ),
}
_PERMISSION_DENIED = "Не выполнено: действие требует явного разрешения пользователя."


def _command_allowed(name: str, explicit_consent=False) -> bool:
    descriptor = _COMMAND_DESCRIPTORS.get(name)
    try:
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(
            descriptor, explicit_consent=explicit_consent,
        )
    except Exception as exc:
        print("разрешение команды:", type(exc).__name__, exc)
        return False
    return bool(decision.authorized)


# ---------- звук: точная громкость, звук программ, устройство вывода ----------
APP_WORDS = r"(хром\w*|гугл хром\w*|браузер\w*|эдж\w*|файрфокс\w*|яндекс\w*|спотифа\w*|дискорд\w*|телеграм\w*|стим\w*|ютуб\w*|зум\w*)"


def _app_key(word: str) -> str:
    w = word.lower()
    for stem, key in (("гугл хром", "хром"), ("хром", "хром"), ("браузер", "браузер"), ("эдж", "эдж"), ("файрфокс", "файрфокс"),
                      ("яндекс", "яндекс"), ("спотифа", "спотифай"), ("дискорд", "дискорд"), ("телеграм", "телеграм"),
                      ("стим", "стим"), ("ютуб", "ютуб"), ("зум", "зум")):
        if w.startswith(stem):
            return key
    return w


def sound_command(t: str, explicit_consent=False):
    t = builtin.words_to_numbers(t)
    try:
        # устройство вывода: «переключи звук на наушники», «какие устройства звука»
        m = re.match(r"^(?:переключи|выведи|включи|пусти|направь) звук (?:на|в|через) (.+)$", t)
        if m:
            if not _command_allowed("sound.read", explicit_consent):
                return _PERMISSION_DENIED
            found = sound.find_output(m.group(1))
            if not found:
                names = ", ".join(n for _, n in sound.outputs())
                return f"Не нашёл «{m.group(1)}». Есть: {names}."
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            sound.set_output(found[0])
            return f"Звук теперь через: {found[1]}."
        if re.search(r"(какие|список) (есть )?(устройств\w* (звука|вывода)|аудиоустройств\w*)|куда (идет|идёт|выводится) звук", t):
            if not _command_allowed("sound.read", explicit_consent):
                return _PERMISSION_DENIED
            cur = sound.current_output()
            return "Устройства звука: " + "; ".join(n + (" — сейчас" if n == cur else "") for _, n in sound.outputs()) + "."
        # звук программы: «сделай хром тише», «громкость спотифая на 30», «выключи звук в дискорде»
        m = (re.match(rf"^(?:сделай |звук (?:в |у )?)?{APP_WORDS} (громче|погромче|тише|потише)(?: на (\d+))?(?: процент\w*)?$", t)
             or re.match(rf"^(?:сделай )?(громче|погромче|тише|потише) (?:в |у )?{APP_WORDS}(?: на (\d+))?(?: процент\w*)?$", t))
        if m:
            g = m.groups()
            app, word, n = (g[0], g[1], g[2]) if not g[0].startswith(("громч", "погромч", "тиш", "потиш")) else (g[1], g[0], g[2])
            delta = int(n or 20) * (1 if "гром" in word else -1)
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            k = sound.set_app_volume(_app_key(app), delta=delta)
            return f"{'Громче' if delta > 0 else 'Тише'}: {app}." if k else f"Сейчас {app} не издаёт звук."
        m = re.match(rf"^(?:поставь |сделай |установи )?(?:громкость|звук) (?:в |у )?{APP_WORDS}(?: на| в)? (\d+)(?: процент\w*)?$", t)
        if m:
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            k = sound.set_app_volume(_app_key(m.group(1)), percent=int(m.group(2)))
            return f"Громкость {m.group(1)} — {min(100, int(m.group(2)))}%." if k else f"Сейчас {m.group(1)} не издаёт звук."
        m = re.match(rf"^(выключи|отключи|заглуши|включи|верни) звук (?:в |у )?{APP_WORDS}$", t)
        if m:
            off = m.group(1) in ("выключи", "отключи", "заглуши")
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            k = sound.set_app_volume(_app_key(m.group(2)), mute=off)
            return (f"Выключил звук: {m.group(2)}." if off else f"Вернул звук: {m.group(2)}.") if k else \
                f"Сейчас {m.group(2)} не издаёт звук."
        # общая громкость
        m = re.match(r"^(?:поставь |сделай |установи |выставь )?(?:громкость|звук)(?: на| в)? (\d+)(?: процент\w*| %)?$", t)
        if m:
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            return f"Громкость {sound.set_volume(int(m.group(1)))}%."
        if re.fullmatch(r"(?:поставь |сделай )?(?:громкость|звук) (?:на )?(максимум|максимальн\w*|полную|на полную|100)", t):
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            return f"Громкость {sound.set_volume(100)}%."
        if re.fullmatch(r"(?:поставь |сделай )?(?:громкость|звук) (?:на )?(минимум|минимальн\w*)", t):
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            return f"Громкость {sound.set_volume(5)}%."
        m = re.match(r"^(?:сделай )?(громче|погромче|прибавь звук|добавь звук|тише|потише|убавь звук)(?: на (\d+))?(?: процент\w*)?$", t)
        if m:
            up = m.group(1) in ("громче", "погромче", "прибавь звук", "добавь звук")
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            return f"Громкость {sound.change_volume(int(m.group(2) or 10) * (1 if up else -1))}%."
        if re.search(r"(какая|какой|сколько) (сейчас )?(громкость|звук)|громкость сейчас", t):
            if not _command_allowed("sound.read", explicit_consent):
                return _PERMISSION_DENIED
            vol, muted = sound.get_volume()
            return f"Громкость {vol}%" + (", но звук выключен." if muted else ".")
        if re.fullmatch(r"(выключи|отключи) звук|без звука|заглуши звук|тишина", t):
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            sound.set_mute(True)
            return "Звук выключен."
        if re.fullmatch(r"(включи|верни) звук", t):
            if not _command_allowed("sound.write", explicit_consent):
                return _PERMISSION_DENIED
            sound.set_mute(False)
            vol, _ = sound.get_volume()
            if vol < 5:
                sound.set_volume(30)
                return "Звук включён, громкость 30%."
            return f"Звук включён, громкость {vol}%."
    except ImportError:
        return None          # нет pycaw — сработают старые команды клавишами громкости
    except Exception as e:
        print("звук:", type(e).__name__, e)
        return "Не получилось изменить звук."
    return None


# ---------- файлы и папки ----------
ORDINALS = {"первый": 0, "первую": 0, "1": 0, "второй": 1, "вторую": 1, "2": 1, "третий": 2, "третью": 2, "3": 2,
            "четвертый": 3, "четвертую": 3, "4": 3, "пятый": 4, "пятую": 4, "5": 4}


def open_found(path: str, explicit_consent=False) -> str:
    from ui import RUNNABLE_EXT
    if not isinstance(path, str) or not path:
        return "Не получилось открыть: путь пустой."
    if pc._has_link_component(path):
        return "Не открыл: путь содержит символическую ссылку или junction."
    if not _command_allowed("file.open", explicit_consent):
        return "Не открыл: " + _PERMISSION_DENIED[0].lower() + _PERMISSION_DENIED[1:]
    name = os.path.basename(path.rstrip("\\/")) or path
    if os.path.isfile(path) and os.path.splitext(path)[1].lower() in RUNNABLE_EXT:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])   # программы не запускаем — показываем в папке
        return f"Это исполняемый файл — показал его в папке: {name}."
    os.startfile(path)
    return f"Открываю {name}."


def file_command(t: str, text: str, explicit_consent=False):
    m = re.match(r"^(?:открой|покажи)\s+(?:папку\s+)?(загрузки|документы|рабочий стол|изображения|картинки|фотографии)$", t) \
        or re.match(r"^(?:открой|покажи)\s+папку\s+(видео|музыка|музыку|фото)$", t)
    if m:
        if not _command_allowed("file.open", explicit_consent):
            return "Не открыл: действие требует явного разрешения пользователя."
        path = pc.known_folder(m.group(1))
        if not path:
            return f"Не нашёл папку «{m.group(1)}»."
        os.startfile(path)
        return f"Открываю {m.group(1)}."
    if re.search(r"(последн\w* (скачанн\w*|загруженн\w*) файл|последнее скачанное|что я (последнее |недавно )?скачал)", t):
        if not _command_allowed("file.search", explicit_consent):
            return _PERMISSION_DENIED
        path = pc.latest_download()
        if not path:
            return "В загрузках пусто."
        if t.startswith(("открой", "покажи")):
            return open_found(path, explicit_consent=explicit_consent)
        return f"Последнее скачанное: {os.path.basename(path)}. Скажите «открой последний скачанный файл»."
    hits = state.get("file_hits")
    m = re.match(r"^(?:открой|покажи)\s+(первый|первую|второй|вторую|третий|третью|четвертый|четвертую|пятый|пятую|[1-5])"
                 r"(?:\s+(?:файл|папку|документ|вариант))?$", t)
    if m and hits and time.time() - hits["ts"] < 600:
        i = ORDINALS[m.group(1)]
        if i >= len(hits["paths"]):
            return f"Нашлось только {len(hits['paths'])}."
        return open_found(hits["paths"][i], explicit_consent=explicit_consent)
    m = re.match(r"^(найди|поищи|где лежит|где|открой|покажи)\s+(?:мой\s+|мою\s+)?(файл\w*|папк\w*|документ\w*|"
                 r"презентаци\w*|таблиц\w*|фото\w*|картинк\w*)\s+(?:с названием\s+|под названием\s+|про\s+)?(.+)$", t)
    if not m:
        return None
    verb, kind, query = m.groups()
    query = re.sub(r"\s+(на компьютере|на пк|у меня)$", "", query)
    if not _command_allowed("file.search", explicit_consent):
        return _PERMISSION_DENIED
    paths = pc.find_files(query)
    if kind.startswith("папк"):
        paths = [p for p in paths if os.path.isdir(p)] or paths
    if not paths:
        return f"Не нашёл «{query}» на рабочем столе, в документах, загрузках, изображениях, видео и музыке."
    state["file_hits"] = {"paths": paths, "ts": time.time()}
    if verb in ("открой", "покажи") or len(paths) == 1:
        return open_found(paths[0], explicit_consent=explicit_consent) + (f" Нашлось ещё {len(paths) - 1} — скажите «найди файл {query}»."
                                                                          if len(paths) > 1 else "")
    listing = "\n".join(f"{i + 1}. {os.path.basename(p)} — {os.path.dirname(p).replace(os.path.expanduser('~'), '~')}"
                        for i, p in enumerate(paths[:5]))
    ui.add("mike", f"Нашёл «{query}» (свежие сверху):\n{listing}\n\nСкажите «открой первый», «открой второй»…", "без ИИ",
           "поиск файлов")
    state["skip_ui"] = True
    return f"Нашёл {len(paths)}. Первый — {os.path.basename(paths[0])}. Скажите «открой первый» или «открой второй»."


# ---------- нагрузка: что грузит компьютер, место на дисках, зависшие программы ----------
def pc_command(t: str, explicit_consent=False):
    if re.search(r"(что|кто|какие программы|какая программа) (грузит|тормозит|нагружает|ест|жрет|занимает)|"
                 r"почему (тормозит|лагает|виснет|медленно работает) (компьютер|пк|система)|"
                 r"(список|топ) (тяжелых |тяжёлых )?(программ|процессов)", t):
        if not _command_allowed("pc.load", explicit_consent):
            return _PERMISSION_DENIED
        import psutil
        top = pc.top_processes(5)
        lines = [f"• {n} — процессор {c}%, память {m / 1024:.1f} ГБ" if m >= 1024 else f"• {n} — процессор {c}%, память {m} МБ"
                 for n, c, m in top]
        total = f"Всего: процессор {round(psutil.cpu_percent(interval=0.3))}%, память {round(psutil.virtual_memory().percent)}%."
        ui.add("mike", "Больше всего нагружают:\n" + "\n".join(lines) + "\n" + total
               + "\nЗакрыть зависшую — «закрой зависшую программу».", "без ИИ", "нагрузка компьютера")
        state["skip_ui"] = True
        return "Больше всего нагружают: " + ", ".join(n for n, _, _ in top[:3]) + ". " + total
    if re.search(r"сколько (свободного )?места|свободно на диск|места на диск|место на диск|диск заполн", t):
        if not _command_allowed("pc.storage", explicit_consent):
            return _PERMISSION_DENIED
        d = pc.disks()
        if not d:
            return "Не получилось узнать место на дисках."
        return "Свободно: " + ", ".join(f"диск {n} — {free} из {total} ГБ" for n, free, total in d) + "."
    if re.search(r"(закрой|убей|заверши|сними|выруби) (зависш\w*|подвисш\w*|не ?отвечающ\w*)|что завис\w*|"
                 r"какая программа завис\w*|что не отвечает", t):
        if not _command_allowed("pc.windows", explicit_consent):
            return _PERMISSION_DENIED
        hung = pc.hung_windows()
        if not hung:
            return "Зависших окон нет. Если что-то тормозит — спросите «что грузит компьютер»."
        names = sorted({desktop.app_name(w["exe"]) for w in hung})
        set_pending({
            "kind": "kill",
            "pids": sorted({w["pid"] for w in hung}),
            "names": names,
            "processes": {
                str(w["pid"]): {"expected_exe": w["exe"], "expected_create_time": w["_create_time"]}
                for w in hung
            },
        })
        return f"Не отвечает: {', '.join(names)}. Закрыть принудительно? Несохранённое пропадёт. Скажите да или нет."
    m_mode = re.search(
        r"(?:включи|запусти|активируй|переключи(?:сь)? на)?\s*(?:режим\s+(работы|рабочий|игры|игровой|фокуса|уч[её]бы)|"
        r"(рабочий|игровой)\s+режим)",
        t,
    )
    if m_mode:
        import pc_modes
        mode_word = m_mode.group(1) or m_mode.group(2) or ""
        res = pc_modes.apply_mode(mode_word, explicit_consent=bool(explicit_consent))
        return res.get("message") or res.get("error") or "Не удалось переключить режим."
    if re.search(r"(создай|открой)\s+(второй|новый)\s+рабочий\s+стол", t):
        import pc_modes
        res = pc_modes.virtual_desktop_action("create")
        return res.get("message") or res.get("reason") or res.get("error") or "Не удалось создать рабочий стол."
    if re.search(r"(переключи|перейди|покажи).*(второй|следующий)\s+рабочий\s+стол", t):
        import pc_modes
        res = pc_modes.virtual_desktop_action("desktop2")
        return res.get("message") or res.get("reason") or res.get("error") or "Не удалось переключить рабочий стол."
    if re.search(r"(вернись|переключи|перейди).*(первый|предыдущий|основной)\s+рабочий\s+стол", t):
        import pc_modes
        res = pc_modes.virtual_desktop_action("desktop1")
        return res.get("message") or res.get("reason") or res.get("error") or "Не удалось вернуться на первый рабочий стол."
    m_bg = re.search(r"(?:найди|поищи|открой)\s+(?:в\s+)?(?:фоновом\s+)?браузер[еа]\s+(.+)", t)
    if m_bg:
        import chrome_control
        q = m_bg.group(1).strip()
        res = chrome_control.background_browser_search(q, explicit_consent=bool(explicit_consent))
        if not res.get("ok"):
            return res.get("error") or "Не удалось выполнить поиск в фоновом браузере."
        snippet = str(res.get("text") or "").strip()[:320]
        return f"Нашёл в фоновом браузере ({res.get('title') or res.get('url')}): {snippet}" if snippet else (res.get("note") or "Открыто в фоновом браузере.")
    if re.search(r"(?:включи|начни|запусти)\s+запись\s+(?:пар|пары|лекци[ию]|урок)", t):
        import recording_studio
        with_sys = bool(re.search(r"звук\w*\s+(?:пк|компьютер|систем)", t))
        res = recording_studio.get_recording_studio().start(mode="lecture", include_system_audio=with_sys)
        return res.get("message") or res.get("error") or "Не удалось начать запись пар."
    if re.search(r"(?:включи|начни|запусти)\s+запись\s+мысл", t):
        import recording_studio
        res = recording_studio.get_recording_studio().start(mode="thoughts", include_system_audio=False)
        return res.get("message") or res.get("error") or "Не удалось начать запись мыслей."
    m_mark = re.search(r"(?:новая\s+пара|поставь\s+метку)(?:\s+(.+))?", t)
    if m_mark:
        import recording_studio
        lbl = (m_mark.group(1) or "").strip()
        res = recording_studio.get_recording_studio().add_marker(lbl)
        if res.get("ok"):
            m = res["marker"]
            return f"Метка «{m['label']}» добавлена на {m.get('offset_sec', 0)} сек."
        return res.get("error") or "Сейчас запись не идёт."
    if re.search(r"(?:останови|заверши|стоп)\s+запись(?:\s+(?:пар|лекци|мысл))?", t):
        import recording_studio
        res = recording_studio.get_recording_studio().stop()
        if res.get("ok"):
            return f"Запись остановлена ({res.get('duration_sec', 0)} сек). Откройте вкладку «Запись» в Mike для разбора."
        return res.get("error") or "Сейчас запись не идёт."
    if re.search(r"(?:что\s+в\s+календар[ея]|календарь\s+на\s+(сегодня|завтра)|покажи\s+календарь)", t):
        import datetime
        import calendar_store
        day = datetime.date.today()
        if "завтра" in t:
            day = day + datetime.timedelta(days=1)
        return calendar_store.get_calendar_store().get_day_digest(day.isoformat())
    m_cal_add = re.search(r"добавь\s+в\s+календарь\s+(.+)", t)
    if m_cal_add:
        import datetime
        import calendar_store
        raw = m_cal_add.group(1).strip()
        day = datetime.date.today()
        if "завтра" in raw:
            day = day + datetime.timedelta(days=1)
            raw = re.sub(r"\bна\s+завтра\b|\bзавтра\b", "", raw).strip()
        elif "послезавтра" in raw:
            day = day + datetime.timedelta(days=2)
            raw = re.sub(r"\bна\s+послезавтра\b|\bпослезавтра\b", "", raw).strip()
        m_tm = re.search(r"\b(?:в\s+)?(\d{1,2}[:.]\d{2})\b", raw)
        start_time = m_tm.group(1).replace(".", ":") if m_tm else ""
        if m_tm:
            raw = (raw[:m_tm.start()] + " " + raw[m_tm.end():]).strip()
        res = calendar_store.get_calendar_store().add_event(
            title=raw or "Событие",
            event_date=day.isoformat(),
            start_time=start_time,
            source="voice",
        )
        if res.get("ok"):
            ev = res["event"]
            tm = f" в {ev['start_time']}" if ev.get("start_time") else ""
            return f"Добавил в календарь на {ev['event_date']}{tm}: {ev['title']}."
        return res.get("error") or "Не удалось добавить событие в календарь."
    return None
