"""Поиск установленных программ по ярлыкам меню «Пуск» — «Майк, открой телеграм» работает
без ручного списка. Русские названия сопоставляются с английскими через транслитерацию."""
import difflib
import glob
import os
import re

import config

START_MENUS = [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
               os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")]
SKIP = re.compile(r"uninstall|удал|readme|help|справк|documentation|website|license|лиценз", re.I)
TRANSLIT = str.maketrans({"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
                          "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
                          "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh",
                          "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya"})
# частые русские названия, которые транслитерация не угадает
ALIASES = {"хром": "chrome", "гугл хром": "chrome", "браузер": "chrome", "ворд": "word", "эксель": "excel",
           "пауэрпоинт": "powerpoint", "фотошоп": "photoshop", "телеграм": "telegram", "дискорд": "discord",
           "спотифай": "spotify", "стим": "steam", "зум": "zoom", "скайп": "skype", "вскод": "visual studio code",
           "вс код": "visual studio code", "обс": "obs", "клод": "claude", "эдж": "edge", "файрфокс": "firefox",
           "опера": "opera", "яндекс браузер": "yandex", "ватсап": "whatsapp", "вотсап": "whatsapp",
           "проводник": "explorer", "блокнот": "notepad", "калькулятор": "calc", "диспетчер задач": "taskmgr",
           "панель управления": "control", "параметры": "ms-settings:", "настройки windows": "ms-settings:"}
_cache = None


def scan() -> dict:
    """{название в нижнем регистре: путь к ярлыку}."""
    found = {}
    for root in START_MENUS:
        for path in glob.glob(os.path.join(root, "**", "*.lnk"), recursive=True):
            name = os.path.splitext(os.path.basename(path))[0]
            if not SKIP.search(name):
                found.setdefault(name.lower(), path)
    return found


def installed() -> dict:
    global _cache
    if _cache is None:
        _cache = scan()
    return _cache


def find(spoken: str):
    """(путь или команда, название) для произнесённого названия программы, либо (None, None)."""
    s = spoken.lower().strip()
    s = re.sub(r"^(программу|приложение|игру)\s+", "", s)
    # 1) ручной список из config.py
    for key, cmd in config.APPS.items():
        if key in s:
            return cmd, key
    target = ALIASES.get(s, s)
    for key, cmd in ALIASES.items():
        if key in s and len(key) > 3:
            target = cmd
            break
    else:  # неточное распознавание русского названия: «блакнот», «телеграмм», «дискорт»
        close = difflib.get_close_matches(s, list(ALIASES), n=1, cutoff=0.8)
        if close:
            target = ALIASES[close[0]]
    if target in ("notepad", "calc", "explorer", "taskmgr", "control") or target.startswith("ms-settings:"):
        return target, s
    latin = target.translate(TRANSLIT)
    apps = installed()
    # 2) точное совпадение или вхождение
    for name, path in apps.items():
        if name == target or name == latin:
            return path, name
    for name, path in sorted(apps.items(), key=lambda x: len(x[0])):
        if len(latin) >= 3 and (latin in name or target in name):
            return path, name
    # 3) похожее название
    best = difflib.get_close_matches(latin, list(apps), n=1, cutoff=0.75)
    if best:
        return apps[best[0]], best[0]
    return None, None
