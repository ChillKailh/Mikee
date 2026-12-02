"""Возможности Mike «как у Джарвиса»: буфер обмена, набор текста в любое окно, снимок экрана,
погода и утренняя сводка, состояние компьютера, заметки, долгая память о пользователе."""
import ctypes
import datetime as dt
import difflib
import json
import os
import time
import urllib.parse
import urllib.request
from ctypes import wintypes

import keyboard

import config
import tool_registry

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
NOTES_FILE = os.path.join(HERE, "notes.md")
MEMORY_FILE = os.path.join(HERE, "memory.json")
os.makedirs(CACHE, exist_ok=True)

# ---------- буфер обмена (Unicode, без сторонних библиотек) ----------
_u32, _k32 = ctypes.windll.user32, ctypes.windll.kernel32
_u32.GetClipboardData.restype = wintypes.HANDLE
_k32.GlobalLock.restype = wintypes.LPVOID
_k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalAlloc.restype = wintypes.HGLOBAL
_k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
CF_UNICODETEXT = 13


def _open_clipboard() -> bool:
    for _ in range(10):  # буфер может быть ненадолго занят другой программой
        if _u32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def get_clipboard() -> str:
    if not _open_clipboard():
        return ""
    try:
        h = _u32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = _k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            _k32.GlobalUnlock(h)
    finally:
        _u32.CloseClipboard()


def set_clipboard(text: str) -> bool:
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    if not _open_clipboard():
        return False
    try:
        _u32.EmptyClipboard()
        h = _k32.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
        p = _k32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        _k32.GlobalUnlock(h)
        return bool(_u32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        _u32.CloseClipboard()


_TYPE_TEXT_DESCRIPTOR = tool_registry.ToolDescriptor(
    "desktop.type_text", "desktop", "write", title="Вставить текст в активное окно",
)
_SEND_KEYS_DESCRIPTOR = tool_registry.ToolDescriptor(
    "desktop.send_keys", "desktop", "write", title="Отправить клавиши в активное окно",
)


def _keyboard_action_allowed(descriptor, explicit_consent=False):
    try:
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(
            descriptor, explicit_consent=explicit_consent,
        )
    except Exception as exc:
        print("разрешение клавиатуры:", type(exc).__name__)
        return False
    return bool(decision.authorized)


def send_keys(keys: str, explicit_consent=False) -> bool:
    """Отправить клавиши только после проверки общего разрешения."""
    if not isinstance(keys, str) or not keys or len(keys) > 120:
        return False
    if not _keyboard_action_allowed(_SEND_KEYS_DESCRIPTOR, explicit_consent):
        return False
    keyboard.send(keys)
    return True


def type_text(text: str, explicit_consent=False) -> bool:
    """Напечатать текст в активное окно через буфер обмена (надёжно для русского),
    затем вернуть прежнее содержимое буфера."""
    if not isinstance(text, str) or not text:
        return False
    if not _keyboard_action_allowed(_TYPE_TEXT_DESCRIPTOR, explicit_consent):
        return False
    old = get_clipboard()
    try:
        if not set_clipboard(text):
            return False
        time.sleep(0.05)
        if not send_keys("ctrl+v", explicit_consent=explicit_consent):
            return False
        time.sleep(0.15)
        return True
    finally:
        set_clipboard(old)


# ---------- снимок экрана ----------
def screenshot() -> str:
    """Снимок всех мониторов, уменьшенный до ширины 1280 px: текст ещё читается, а картинка
    стоит ~1,2 тыс. токенов вместо ~1,9 тыс. при 1600 px. Возвращает путь."""
    from PIL import ImageGrab
    img = ImageGrab.grab(all_screens=True)
    if img.width > 1280:
        img = img.resize((1280, int(img.height * 1280 / img.width)))
    path = os.path.join(CACHE, "screen.png")
    img.save(path, optimize=True)
    return path


# ---------- погода (open-meteo.com: бесплатно, без ключа) ----------
WMO = {0: "ясно", 1: "в основном ясно", 2: "переменная облачность", 3: "пасмурно", 45: "туман", 48: "изморозь",
       51: "слабая морось", 53: "морось", 55: "сильная морось", 61: "небольшой дождь", 63: "дождь",
       65: "сильный дождь", 66: "ледяной дождь", 67: "ледяной дождь", 71: "небольшой снег", 73: "снег",
       75: "сильный снег", 77: "снежная крупа", 80: "ливень", 81: "ливни", 82: "сильный ливень",
       85: "снегопад", 86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "гроза с градом"}
_geo_cache = {}


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mike-voice-assistant"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _geocode(city: str):
    """Координаты города. Понимает и предложный падеж: «в Москве», «в Петербурге», «в Казани»."""
    key = CITY_ALIASES.get(city.lower().strip(), city.lower().strip())
    if key not in _geo_cache:
        variants = [key]
        if len(key) >= 3 and key[-1] in "еиу":   # «в москве», «в казани», «в уфе»
            variants += [key[:-1] + "а", key[:-1], key[:-1] + "ь", key[:-1] + "я"]
        found = []
        for v in variants:
            data = _get_json("https://geocoding-api.open-meteo.com/v1/search?count=5&language=ru&name="
                             + urllib.parse.quote(v))
            found += data.get("results") or []
        names = set(variants)
        exact = [r for r in found if r.get("name", "").lower() in names]
        pool = exact or found
        best = max(pool, key=lambda r: (r.get("country_code") == "RU", r.get("population") or 0), default=None)
        _geo_cache[key] = (best["latitude"], best["longitude"], best["name"]) if best else None
    return _geo_cache[key]


CITY_ALIASES = {"питер": "санкт-петербург", "петербург": "санкт-петербург", "петербурге": "санкт-петербург",
                "питере": "санкт-петербург", "спб": "санкт-петербург", "мск": "москва", "екб": "екатеринбург",
                "нижнем новгороде": "нижний новгород", "ростове": "ростов-на-дону"}


def weather(city: str = "", day: int = 0) -> str:
    """day: 0 — сейчас и сегодня, 1 — завтра."""
    city = city or config.HOME_CITY
    try:
        geo = _geocode(city)
        if not geo:
            return f"Не нашёл город «{city}»."
        lat, lon, name = geo
        d = _get_json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                      "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
                      "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"
                      "&wind_speed_unit=ms&timezone=auto&forecast_days=3")
    except Exception as e:
        print("погода:", e)
        return "Не получилось узнать погоду: нет связи с сервисом."
    daily = d["daily"]
    tmin, tmax = round(daily["temperature_2m_min"][day]), round(daily["temperature_2m_max"][day])
    rain = daily["precipitation_probability_max"][day]
    desc = WMO.get(daily["weather_code"][day], "")
    if day == 0:
        c = d["current"]
        now = (f"{name}: сейчас {round(c['temperature_2m'])}°, ощущается как {round(c['apparent_temperature'])}°, "
               f"{WMO.get(c['weather_code'], '')}, ветер {round(c['wind_speed_10m'])} м/с. ")
        return now + f"Днём от {tmin} до {tmax}°" + (f", вероятность осадков {rain}%." if rain else ".")
    return f"{name}, завтра: {desc}, от {tmin} до {tmax}°" + (f", вероятность осадков {rain}%." if rain else ".")


def need_umbrella(city: str = "") -> str:
    try:
        lat, lon, name = _geocode(city or config.HOME_CITY)
        d = _get_json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                      "&daily=precipitation_probability_max&timezone=auto&forecast_days=1")
        p = d["daily"]["precipitation_probability_max"][0]
    except Exception:
        return "Не получилось узнать прогноз."
    if p >= 50:
        return f"Да, сэр, зонт пригодится: вероятность осадков {p}%."
    if p >= 25:
        return f"На всякий случай возьмите: вероятность осадков {p}%."
    return f"Зонт не понадобится, вероятность осадков {p}%."


# ---------- состояние компьютера ----------
def system_status() -> str:
    import psutil
    parts = []
    b = psutil.sensors_battery()
    if b:
        parts.append(f"заряд {round(b.percent)}%" + (", на зарядке" if b.power_plugged else ""))
    parts.append(f"процессор загружен на {round(psutil.cpu_percent(interval=0.5))}%")
    parts.append(f"память занята на {round(psutil.virtual_memory().percent)}%")
    try:
        disk = psutil.disk_usage("C:\\")
        parts.append(f"на диске C свободно {round(disk.free / 2**30)} ГБ")
    except OSError:
        pass
    return "Сэр, " + ", ".join(parts) + "."


def battery() -> str:
    import psutil
    b = psutil.sensors_battery()
    if not b:
        return "Батареи нет — компьютер работает от сети."
    left = ""
    if not b.power_plugged and b.secsleft and b.secsleft > 0:
        left = f", хватит примерно на {b.secsleft // 3600} ч {b.secsleft % 3600 // 60} мин"
    return f"Заряд {round(b.percent)}%" + (", на зарядке" if b.power_plugged else left) + "."


# ---------- заметки ----------
def add_note(text: str) -> str:
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%d.%m.%Y %H:%M} — {text}\n")
    return "Записал."


def read_notes(n: int = 10) -> list:
    try:
        with open(NOTES_FILE, encoding="utf-8") as f:
            return [line.strip()[2:] for line in f if line.startswith("- ")][-n:]
    except OSError:
        return []


# ---------- долгая память о пользователе ----------
def memory_list() -> list:
    try:
        with open(MEMORY_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        return [item.strip()[:500] for item in data
                if isinstance(item, str) and item.strip()][:100]
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []


def _memory_save(items: list):
    """Безопасная атомарная запись памяти; резервная копия перед изменением."""
    os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
    try:
        if os.path.exists(MEMORY_FILE):
            backup = MEMORY_FILE + ".bak"
            with open(MEMORY_FILE, encoding="utf-8") as src, open(backup, "w", encoding="utf-8") as dst:
                dst.write(src.read())
    except (OSError, UnicodeError) as e:
        print("резервная копия памяти:", e)
    tmp = MEMORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[-100:], f, ensure_ascii=False, indent=1)
    os.replace(tmp, MEMORY_FILE)


def _memory_norm(fact: str) -> str:
    return " ".join(str(fact or "").lower().replace("ё", "е").split()).rstrip(".!?")


def remember(fact: str) -> str:
    if not isinstance(fact, str):
        return "Не получилось сохранить: ожидался текст."
    fact = fact.strip().rstrip(".")
    if not fact or len(fact) > 500:
        return "Не получилось сохранить: запись пустая или слишком длинная."
    try:
        import local_code
        if local_code.SENSITIVE_TEXT.search(fact) or "[строка скрыта:" in local_code._redact_sensitive_lines(fact):
            return "Не сохраняю возможные секреты или контактные данные в памяти."
    except Exception:
        return "Не получилось проверить запись на секретные данные."
    items = memory_list()
    normalized = _memory_norm(fact)
    if fact and not any(_memory_norm(x) == normalized for x in items):
        items.append(fact)
        _memory_save(items[-100:])
    return "Запомнил, сэр."


def forget(fact: str) -> str:
    items = memory_list()
    best = difflib.get_close_matches(fact.strip(), items, n=1, cutoff=0.5)
    if not best:
        hits = [i for i in items if fact.strip() and fact.strip().lower() in i.lower()]
        best = hits[:1]
    if not best:
        return "Не нашёл такого в памяти."
    items.remove(best[0])
    _memory_save(items)
    return f"Забыл: {best[0]}."


def forget_all() -> str:
    _memory_save([])
    return "Память очищена."


def memory_prompt() -> str:
    items = memory_list()
    try:
        import local_code
        items = [safe for item in items
                 if "[строка скрыта:" not in (safe := local_code._redact_sensitive_lines(item))]
    except Exception:
        return ""
    if not items:
        return ""
    return "Что ты знаешь о пользователе (учитывай, но не пересказывай без повода): " + "; ".join(items) + ". "


# ---------- утренняя сводка ----------
def greeting() -> str:
    h = dt.datetime.now().hour
    return ("Доброе утро" if 5 <= h < 12 else "Добрый день" if 12 <= h < 18
            else "Добрый вечер" if 18 <= h < 23 else "Доброй ночи") + ", сэр."
