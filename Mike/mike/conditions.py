"""Напоминания с условием по прогнозу погоды — без ИИ.

«если завтра дождь — напомни взять зонт»                → разово: вечером накануне (EVENING) или утром (MORNING)
«если будет ниже нуля — напоминай про перчатки»          → каждый день утром, только когда условие выполнится
Условия: дождь/осадки, снег, температура ниже/выше порога (мороз, жара), ветер.
"""
import datetime as dt
import json
import math
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "conditions.json")
EVENING, MORNING = "20:00", "07:30"
RAIN_PCT, WIND_MS = 50, 10
SNOW_CODES = {71, 73, 75, 77, 85, 86}


def parse_condition(c: str):
    """Текст условия → {"type", "op", "value", "label"} или None, если такое не проверить."""
    c = c.lower().replace("ё", "е")
    m = re.search(r"(ниже|меньше|холоднее|минус)\s*(нуля|0|-?\d+)?", c)
    if m or re.search(r"мороз|заморозк|холодно", c):
        val = 0
        if m and m.group(2) and m.group(2) not in ("нуля",):
            val = int(m.group(2))
            if m.group(1) == "минус":
                val = -abs(val)
        elif re.search(r"холодно", c) and not m:
            val = 5
        return {"type": "tmin", "op": "<", "value": val, "label": f"ниже {val}°"}
    m = re.search(r"(выше|больше|теплее|жарче|плюс)\s*(-?\d+)", c)
    if m or re.search(r"жара|жарко", c):
        val = int(m.group(2)) if m else 28
        return {"type": "tmax", "op": ">", "value": val, "label": f"выше {val}°"}
    if re.search(r"снег|снегопад|метель", c):
        return {"type": "snow", "label": "снег"}
    if re.search(r"дожд|ливен|ливн|осадк|гроз|мокро", c):
        return {"type": "rain", "label": "дождь"}
    if re.search(r"ветер|ветрен|ветра", c):
        return {"type": "wind", "label": "сильный ветер"}
    return None


def parse(text: str):
    """«если завтра дождь — напомни взять зонт» → {"cond", "what", "day", "repeat"} или None.
    Возвращает {"error": …}, если «если … напомни» есть, а условие не погодное."""
    t = text.lower().replace("ё", "е").strip()
    m = re.match(r"^если\s+(завтра|сегодня|утром|днем|вечером|послезавтра)?\s*(?:будет|пойдет|ожидается|обещают)?\s*(.+?)"
                 r"\s*[,—–\-]*\s*(?:то\s+)?(напомни|напоминай|скажи|предупреди)(?:\s+мне)?\s+(?:о том,? что |что |про |о |об )?(.+)$", t)
    if not m:
        return None
    when, cond_text, verb, what = m.groups()
    cond = parse_condition(cond_text)
    if not cond:
        return {"error": cond_text}
    repeat = verb == "напоминай" and not when
    today = dt.date.today()
    if when in ("утром", "днем") and dt.datetime.now().hour >= 12:
        offset = 1                       # «если утром будет холодно», сказанное вечером, — про завтрашнее утро
    else:
        offset = {"завтра": 1, "послезавтра": 2}.get(when, 0 if when else 1)
    day = None if repeat else today + dt.timedelta(days=offset)
    return {"cond": cond, "what": what.strip(" .,"), "day": day.isoformat() if day else None, "repeat": repeat}


def load() -> list:
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    valid = []
    for item in data:
        if not isinstance(item, dict):
            continue
        what, cond = item.get("what"), item.get("cond")
        if not isinstance(what, str) or not what.strip() or len(what) > 500:
            continue
        if not isinstance(cond, dict):
            continue
        cond_type = cond.get("type")
        if not isinstance(cond_type, str) or cond_type not in {"rain", "snow", "tmin", "tmax", "wind"}:
            continue
        label = cond.get("label")
        if not isinstance(label, str) or not label.strip():
            continue
        if cond["type"] in ("tmin", "tmax"):
            value = cond.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            try:
                if not math.isfinite(float(value)):
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
        repeat = item.get("repeat", False)
        if not isinstance(repeat, bool):
            continue
        day = item.get("day")
        if not repeat:
            try:
                dt.date.fromisoformat(day)
            except (TypeError, ValueError):
                continue
        checked, fired = item.get("checked", []), item.get("fired", [])
        if (not isinstance(checked, list) or not isinstance(fired, list)
                or any(not isinstance(value, str) for value in checked + fired)):
            checked, fired = [], []
        clean = dict(item)
        clean.update(what=what.strip(), cond=dict(cond), repeat=repeat,
                     checked=checked[-20:], fired=fired[-20:])
        clean["cond"]["label"] = label.strip()[:100]
        if not repeat:
            clean["day"] = day
        valid.append(clean)
    return valid


def save(items: list):
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)


def add(item: dict) -> dict:
    items = load()
    item = dict(item, id=int(time.time() * 1000), created=time.time(), fired=[], checked=[])
    items.append(item)
    save(items)
    return item


def remove_all() -> int:
    n = len(load())
    save([])
    return n


def describe(item: dict) -> str:
    if item.get("repeat"):
        return f"каждый день, если {item['cond']['label']} — {item['what']}"
    else:
        d = dt.date.fromisoformat(item["day"])
        when = {0: "сегодня", 1: "завтра"}.get((d - dt.date.today()).days, f"{d:%d.%m}")
    return f"если {when} {item['cond']['label']} — {item['what']}"


def check_day(cond: dict, daily: dict, i: int) -> tuple:
    """(выполнено ли, пояснение) для дня i прогноза open-meteo."""
    t = cond["type"]
    if t == "rain":
        p = daily["precipitation_probability_max"][i] or 0
        return p >= RAIN_PCT, f"вероятность осадков {p}%"
    if t == "snow":
        code, snow = daily["weather_code"][i], daily.get("snowfall_sum", [0] * 7)[i] or 0
        return code in SNOW_CODES or snow > 0.2, f"снег {snow:.0f} см" if snow else "снег"
    if t == "tmin":
        v = daily["temperature_2m_min"][i]
        return v < cond["value"], f"до {round(v)}°"
    if t == "tmax":
        v = daily["temperature_2m_max"][i]
        return v > cond["value"], f"до {round(v)}°"
    if t == "wind":
        v = daily["wind_speed_10m_max"][i]
        return v >= WIND_MS, f"ветер до {round(v)} м/с"
    return False, ""


def forecast(lat: float, lon: float, get_json) -> dict:
    return get_json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                    "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,"
                    "snowfall_sum,wind_speed_10m_max&wind_speed_unit=ms&timezone=auto&forecast_days=4")["daily"]


def run_checks(now: dt.datetime, daily_fn) -> list:
    """Проверить, что пора. daily_fn() → daily прогноза (зовём только если есть что проверять).
    Возвращает тексты напоминаний, которые надо сказать сейчас."""
    items = load()
    hm = now.strftime("%H:%M")
    today = now.date()
    due = []
    for it in items:
        if it.get("repeat"):
            slots = [(today, "morning")] if MORNING <= hm < "12:00" else []   # постоянные — только утром
        else:
            day = dt.date.fromisoformat(it["day"])
            slots = []
            if day == today + dt.timedelta(days=1) and hm >= EVENING:
                slots.append((day, "evening"))
            if day == today and hm >= MORNING:
                slots.append((day, "morning"))
        for day, slot in slots:
            key = f"{day.isoformat()}:{slot}"
            if key not in it["checked"] and day.isoformat() not in it["fired"]:
                due.append((it, day, slot, key))
    if not due:
        return _expire(items, today)
    try:
        daily = daily_fn()
    except Exception:
        return []
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        return []
    dates = [value for value in daily["time"] if isinstance(value, str)]
    out = []
    for it, day, slot, key in due:
        it["checked"].append(key)
        if day.isoformat() not in dates:
            continue
        try:
            ok, why = check_day(it["cond"], daily, dates.index(day.isoformat()))
        except (KeyError, IndexError, TypeError, ValueError, OverflowError):
            continue
        if ok:
            it["fired"].append(day.isoformat())
            when = "Завтра" if slot == "evening" else "Сегодня"
            out.append(f"{when} {it['cond']['label']} ({why}) — напоминаю: {it['what']}.")
        it["checked"] = it["checked"][-10:]
        it["fired"] = it["fired"][-10:]
    save(items)
    _expire(load(), today)
    return out


def _expire(items: list, today: dt.date) -> list:
    """Разовые напоминания, чей день прошёл, удаляем."""
    keep = [it for it in items if it.get("repeat") or dt.date.fromisoformat(it["day"]) >= today]
    if len(keep) != len(items):
        save(keep)
    return []
