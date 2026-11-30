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
from core import set_pending, state, ui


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


def sound_command(t: str):
    t = builtin.words_to_numbers(t)
    try:
        # устройство вывода: «переключи звук на наушники», «какие устройства звука»
        m = re.match(r"^(?:переключи|выведи|включи|пусти|направь) звук (?:на|в|через) (.+)$", t)
        if m:
            found = sound.find_output(m.group(1))
            if not found:
                names = ", ".join(n for _, n in sound.outputs())
                return f"Не нашёл «{m.group(1)}». Есть: {names}."
            sound.set_output(found[0])
            return f"Звук теперь через: {found[1]}."
        if re.search(r"(какие|список) (есть )?(устройств\w* (звука|вывода)|аудиоустройств\w*)|куда (идет|идёт|выводится) звук", t):
            cur = sound.current_output()
            return "Устройства звука: " + "; ".join(n + (" — сейчас" if n == cur else "") for _, n in sound.outputs()) + "."
        # звук программы: «сделай хром тише», «громкость спотифая на 30», «выключи звук в дискорде»
        m = (re.match(rf"^(?:сделай |звук (?:в |у )?)?{APP_WORDS} (громче|погромче|тише|потише)(?: на (\d+))?(?: процент\w*)?$", t)
             or re.match(rf"^(?:сделай )?(громче|погромче|тише|потише) (?:в |у )?{APP_WORDS}(?: на (\d+))?(?: процент\w*)?$", t))
        if m:
            g = m.groups()
            app, word, n = (g[0], g[1], g[2]) if not g[0].startswith(("громч", "погромч", "тиш", "потиш")) else (g[1], g[0], g[2])
            delta = int(n or 20) * (1 if "гром" in word else -1)
            k = sound.set_app_volume(_app_key(app), delta=delta)
            return f"{'Громче' if delta > 0 else 'Тише'}: {app}." if k else f"Сейчас {app} не издаёт звук."
        m = re.match(rf"^(?:поставь |сделай |установи )?(?:громкость|звук) (?:в |у )?{APP_WORDS}(?: на| в)? (\d+)(?: процент\w*)?$", t)
        if m:
            k = sound.set_app_volume(_app_key(m.group(1)), percent=int(m.group(2)))
            return f"Громкость {m.group(1)} — {min(100, int(m.group(2)))}%." if k else f"Сейчас {m.group(1)} не издаёт звук."
        m = re.match(rf"^(выключи|отключи|заглуши|включи|верни) звук (?:в |у )?{APP_WORDS}$", t)
        if m:
            off = m.group(1) in ("выключи", "отключи", "заглуши")
            k = sound.set_app_volume(_app_key(m.group(2)), mute=off)
            return (f"Выключил звук: {m.group(2)}." if off else f"Вернул звук: {m.group(2)}.") if k else \
                f"Сейчас {m.group(2)} не издаёт звук."
        # общая громкость
        m = re.match(r"^(?:поставь |сделай |установи |выставь )?(?:громкость|звук)(?: на| в)? (\d+)(?: процент\w*| %)?$", t)
        if m:
            return f"Громкость {sound.set_volume(int(m.group(1)))}%."
        if re.fullmatch(r"(?:поставь |сделай )?(?:громкость|звук) (?:на )?(максимум|максимальн\w*|полную|на полную|100)", t):
            return f"Громкость {sound.set_volume(100)}%."
        if re.fullmatch(r"(?:поставь |сделай )?(?:громкость|звук) (?:на )?(минимум|минимальн\w*)", t):
            return f"Громкость {sound.set_volume(5)}%."
        m = re.match(r"^(?:сделай )?(громче|погромче|прибавь звук|добавь звук|тише|потише|убавь звук)(?: на (\d+))?(?: процент\w*)?$", t)
        if m:
            up = m.group(1) in ("громче", "погромче", "прибавь звук", "добавь звук")
            return f"Громкость {sound.change_volume(int(m.group(2) or 10) * (1 if up else -1))}%."
        if re.search(r"(какая|какой|сколько) (сейчас )?(громкость|звук)|громкость сейчас", t):
            vol, muted = sound.get_volume()
            return f"Громкость {vol}%" + (", но звук выключен." if muted else ".")
        if re.fullmatch(r"(выключи|отключи) звук|без звука|заглуши звук|тишина", t):
            sound.set_mute(True)
            return "Звук выключен."
        if re.fullmatch(r"(включи|верни) звук", t):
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


def open_found(path: str) -> str:
    from ui import RUNNABLE_EXT
    if not isinstance(path, str) or not path:
        return "Не получилось открыть: путь пустой."
    if pc._is_link_or_junction(path):
        return "Не открыл: файл или папка теперь является символической ссылкой или junction."
    name = os.path.basename(path.rstrip("\\/")) or path
    if os.path.isfile(path) and os.path.splitext(path)[1].lower() in RUNNABLE_EXT:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])   # программы не запускаем — показываем в папке
        return f"Это исполняемый файл — показал его в папке: {name}."
    os.startfile(path)
    return f"Открываю {name}."


def file_command(t: str, text: str):
    m = re.match(r"^(?:открой|покажи)\s+(?:папку\s+)?(загрузки|документы|рабочий стол|изображения|картинки|фотографии)$", t) \
        or re.match(r"^(?:открой|покажи)\s+папку\s+(видео|музыка|музыку|фото)$", t)
    if m:
        path = pc.known_folder(m.group(1))
        if not path:
            return f"Не нашёл папку «{m.group(1)}»."
        os.startfile(path)
        return f"Открываю {m.group(1)}."
    if re.search(r"(последн\w* (скачанн\w*|загруженн\w*) файл|последнее скачанное|что я (последнее |недавно )?скачал)", t):
        path = pc.latest_download()
        if not path:
            return "В загрузках пусто."
        if t.startswith(("открой", "покажи")):
            return open_found(path)
        return f"Последнее скачанное: {os.path.basename(path)}. Скажите «открой последний скачанный файл»."
    hits = state.get("file_hits")
    m = re.match(r"^(?:открой|покажи)\s+(первый|первую|второй|вторую|третий|третью|четвертый|четвертую|пятый|пятую|[1-5])"
                 r"(?:\s+(?:файл|папку|документ|вариант))?$", t)
    if m and hits and time.time() - hits["ts"] < 600:
        i = ORDINALS[m.group(1)]
        if i >= len(hits["paths"]):
            return f"Нашлось только {len(hits['paths'])}."
        return open_found(hits["paths"][i])
    m = re.match(r"^(найди|поищи|где лежит|где|открой|покажи)\s+(?:мой\s+|мою\s+)?(файл\w*|папк\w*|документ\w*|"
                 r"презентаци\w*|таблиц\w*|фото\w*|картинк\w*)\s+(?:с названием\s+|под названием\s+|про\s+)?(.+)$", t)
    if not m:
        return None
    verb, kind, query = m.groups()
    query = re.sub(r"\s+(на компьютере|на пк|у меня)$", "", query)
    paths = pc.find_files(query)
    if kind.startswith("папк"):
        paths = [p for p in paths if os.path.isdir(p)] or paths
    if not paths:
        return f"Не нашёл «{query}» на рабочем столе, в документах, загрузках, изображениях, видео и музыке."
    state["file_hits"] = {"paths": paths, "ts": time.time()}
    if verb in ("открой", "покажи") or len(paths) == 1:
        return open_found(paths[0]) + (f" Нашлось ещё {len(paths) - 1} — скажите «найди файл {query}»."
                                       if len(paths) > 1 else "")
    listing = "\n".join(f"{i + 1}. {os.path.basename(p)} — {os.path.dirname(p).replace(os.path.expanduser('~'), '~')}"
                        for i, p in enumerate(paths[:5]))
    ui.add("mike", f"Нашёл «{query}» (свежие сверху):\n{listing}\n\nСкажите «открой первый», «открой второй»…", "без ИИ",
           "поиск файлов")
    state["skip_ui"] = True
    return f"Нашёл {len(paths)}. Первый — {os.path.basename(paths[0])}. Скажите «открой первый» или «открой второй»."


# ---------- нагрузка: что грузит компьютер, место на дисках, зависшие программы ----------
def pc_command(t: str):
    if re.search(r"(что|кто|какие программы|какая программа) (грузит|тормозит|нагружает|ест|жрет|занимает)|"
                 r"почему (тормозит|лагает|виснет|медленно работает) (компьютер|пк|система)|"
                 r"(список|топ) (тяжелых |тяжёлых )?(программ|процессов)", t):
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
        d = pc.disks()
        if not d:
            return "Не получилось узнать место на дисках."
        return "Свободно: " + ", ".join(f"диск {n} — {free} из {total} ГБ" for n, free, total in d) + "."
    if re.search(r"(закрой|убей|заверши|сними|выруби) (зависш\w*|подвисш\w*|не ?отвечающ\w*)|что завис\w*|"
                 r"какая программа завис\w*|что не отвечает", t):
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
    return None
