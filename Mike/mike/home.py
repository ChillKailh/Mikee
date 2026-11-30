"""Данные для главного экрана Mike (виджеты). Виджеты бесплатные и не требуют платных API-токенов:
погода — open-meteo, курсы — ЦБ РФ (cbr-xml-daily.ru), состояние ПК — psutil,
календарь — секретная ссылка iCal из Google Календаря, задачи — токен Todoist API (оба — в настройках Mike).
Каждый источник кешируется и обновляется в фоне — окно открывается мгновенно."""
import datetime as dt
import threading
import time

import requests

import config
import features

TTL = {"weather": 900, "rates": 3600, "calendar": 600, "todoist": 300}
_cache, _lock, _busy = {}, threading.RLock(), set()
_refresh_threads = {}
_generation = 0
_stopping = False


def _cached(name: str, fn):
    """Свежие данные из кеша; не более одного worker на источник."""
    global _refresh_threads
    with _lock:
        item = _cache.get(name)
        stale = not item or time.time() - item[0] > TTL[name]
        if stale and name not in _busy and not _stopping:
            generation = _generation
            _busy.add(name)
            thread = threading.Thread(
                target=_refresh, args=(name, fn, generation),
                name=f"Mike-widget-{name}", daemon=True)
            _refresh_threads[name] = thread
            try:
                thread.start()
            except Exception:
                _refresh_threads.pop(name, None)
                _busy.discard(name)
                raise
    return item[1] if item else {"loading": True}


def _refresh(name, fn, generation):
    try:
        try:
            data = fn()
        except Exception as e:
            data = {"error": f"{type(e).__name__}: {e}"[:160]}
        with _lock:
            if generation == _generation and not _stopping:
                _cache[name] = (time.time(), data)
    finally:
        with _lock:
            _busy.discard(name)
            if _refresh_threads.get(name) is threading.current_thread():
                _refresh_threads.pop(name, None)


def stop_refreshes(timeout: float = 5.0) -> bool:
    """Запретить новые запросы и дождаться текущих сетевых обновлений."""
    global _stopping
    with _lock:
        _stopping = True
        threads = list(_refresh_threads.values())
    deadline = time.monotonic() + max(0.0, float(timeout))
    current = threading.current_thread()
    if current in threads:
        return False
    for thread in threads:
        thread.join(timeout=max(0.0, deadline - time.monotonic()))
    alive = [thread for thread in threads if thread.is_alive()]
    if alive:
        return False
    return True


def resume_refreshes():
    """Разрешить обновления после отменённого закрытия; старые ответы не попадут в новый кеш."""
    global _generation, _stopping
    with _lock:
        _generation += 1
        _stopping = False


def refresh_now(name: str = ""):
    """Кнопка «обновить»: сбросить кеш (всё или один виджет)."""
    with _lock:
        for k in ([name] if name else list(_cache)):
            _cache.pop(k, None)


# ---------- погода ----------
def _weather():
    geo = features._geocode(config.HOME_CITY)
    if not geo:
        return {"error": f"не нашёл город «{config.HOME_CITY}» — поправьте в настройках"}
    lat, lon, name = geo
    d = features._get_json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                           "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
                           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"
                           "&wind_speed_unit=ms&timezone=auto&forecast_days=3")
    c, daily = d["current"], d["daily"]
    days = []
    for i in range(3):
        days.append({"label": ["Сегодня", "Завтра", "Послезавтра"][i],
                     "min": round(daily["temperature_2m_min"][i]), "max": round(daily["temperature_2m_max"][i]),
                     "rain": daily["precipitation_probability_max"][i] or 0,
                     "desc": features.WMO.get(daily["weather_code"][i], ""), "code": daily["weather_code"][i]})
    return {"city": name, "temp": round(c["temperature_2m"]), "feels": round(c["apparent_temperature"]),
            "desc": features.WMO.get(c["weather_code"], ""), "code": c["weather_code"],
            "wind": round(c["wind_speed_10m"]), "days": days}


# ---------- курсы ЦБ ----------
def _rates():
    d = requests.get("https://www.cbr-xml-daily.ru/daily_json.js", timeout=10).json()
    out = []
    for code in ("USD", "EUR", "CNY"):
        v = d["Valute"].get(code)
        if v:
            value = v["Value"] / v.get("Nominal", 1)
            prev = v["Previous"] / v.get("Nominal", 1)
            out.append({"code": code, "value": round(value, 2), "delta": round(value - prev, 2)})
    return {"date": d.get("Date", "")[:10], "items": out}


# ---------- календарь: секретная ссылка iCal (Google Календарь → Настройки → «Секретный адрес в формате iCal») ----------
def _calendar():
    url = (config.CALENDAR_ICS_URL or "").strip()
    if not url:
        return {"setup": True}
    import icalendar
    import recurring_ical_events
    raw = requests.get(url, timeout=15).content
    cal = icalendar.Calendar.from_ical(raw)
    today = dt.date.today()
    events = []
    for ev in recurring_ical_events.of(cal).between(today, today + dt.timedelta(days=2)):
        start = ev.get("DTSTART").dt
        allday = not isinstance(start, dt.datetime)
        if not allday and start.tzinfo:
            start = start.astimezone().replace(tzinfo=None)
        day = start if allday else start.date()
        events.append({"title": str(ev.get("SUMMARY", "Без названия")),
                       "time": "весь день" if allday else start.strftime("%H:%M"),
                       "day": "сегодня" if day == today else "завтра",
                       "sort": (0 if day == today else 1, "" if allday else start.strftime("%H:%M"))})
    events.sort(key=lambda e: e["sort"])
    for e in events:
        e.pop("sort")
    return {"events": events[:12]}


# ---------- Todoist: личный токен API (Todoist → Настройки → Интеграции → Для разработчиков) ----------
def _todoist():
    token = (config.TODOIST_TOKEN or "").strip()
    if not token:
        return {"setup": True}
    h = {"Authorization": f"Bearer {token}"}
    r = requests.get("https://api.todoist.com/api/v1/tasks/filter", params={"query": "today | overdue"},
                     headers=h, timeout=15)
    if r.status_code == 404:   # на случай старого API
        r = requests.get("https://api.todoist.com/rest/v2/tasks", params={"filter": "today | overdue"},
                         headers=h, timeout=15)
    if r.status_code in (401, 403):
        return {"error": "Todoist не принял токен — проверьте его в настройках"}
    r.raise_for_status()
    data = r.json()
    items = data.get("results", data) if isinstance(data, dict) else data
    today = dt.date.today().isoformat()
    tasks = []
    for t in items:
        due = (t.get("due") or {}).get("date", "")[:10]
        tasks.append({"id": t.get("id"), "title": t.get("content", ""), "overdue": bool(due and due < today),
                      "priority": t.get("priority", 1)})
    tasks.sort(key=lambda t: (not t["overdue"], -t["priority"]))
    return {"tasks": tasks[:12]}


def close_todoist_task(task_id: str) -> bool:
    """Отметить задачу выполненной (галочка на виджете)."""
    token = (config.TODOIST_TOKEN or "").strip()
    if not token or not task_id:
        return False
    h = {"Authorization": f"Bearer {token}"}
    r = requests.post(f"https://api.todoist.com/api/v1/tasks/{task_id}/close", headers=h, timeout=15)
    if r.status_code == 404:
        r = requests.post(f"https://api.todoist.com/rest/v2/tasks/{task_id}/close", headers=h, timeout=15)
    ok = r.status_code in (200, 204)
    if ok:
        refresh_now("todoist")
    return ok


# ---------- компьютер ----------
def system() -> dict:
    import psutil
    out = {"cpu": round(psutil.cpu_percent(interval=None)), "ram": round(psutil.virtual_memory().percent)}
    try:
        disk = psutil.disk_usage("C:\\")
        out["disk_free"] = round(disk.free / 2**30)
        out["disk"] = round(disk.percent)
    except OSError:
        pass
    b = psutil.sensors_battery()
    if b:
        out["battery"] = round(b.percent)
        out["plugged"] = bool(b.power_plugged)
    return out


def widgets() -> dict:
    """Данные, которые не зависят от Mike (остальное добавляет mike.ui_home)."""
    return {"weather": _cached("weather", _weather), "rates": _cached("rates", _rates),
            "calendar": _cached("calendar", _calendar), "todoist": _cached("todoist", _todoist),
            "system": system()}
