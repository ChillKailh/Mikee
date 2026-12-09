"""Локальный SQLite-календарь Mike: события, повторения (в т.ч. чёт/нечёт недели), .ics, напоминания и утренний брифинг."""

from __future__ import annotations

import calendar as _pycal
import contextlib
import datetime
import os
import re
import sqlite3
import threading
import time
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache", "mike_calendar.db")

VALID_RECURRENCES = ("none", "daily", "weekly", "even_week", "odd_week", "monthly")
RECURRENCE_LABELS = {
    "none": "Разово",
    "daily": "Ежедневно",
    "weekly": "Каждую неделю",
    "even_week": "Чётная неделя",
    "odd_week": "Нечётная неделя",
    "monthly": "Каждый месяц",
}


class CalendarStore:
    def __init__(self, db_path: str = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self._lock = threading.Lock()
        self._ensure_db()

    @contextlib.contextmanager
    def _connect(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _ensure_db(self):
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    start_time TEXT DEFAULT '',
                    end_time TEXT DEFAULT '',
                    description TEXT DEFAULT '',
                    category TEXT DEFAULT 'general',
                    remind_minutes_before INTEGER DEFAULT 15,
                    reminded INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'manual',
                    recurrence_rule TEXT DEFAULT 'none',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);

                CREATE TABLE IF NOT EXISTS pending_events (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    start_time TEXT DEFAULT '',
                    description TEXT DEFAULT '',
                    source_recording TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pending_status ON pending_events(status);

                CREATE TABLE IF NOT EXISTS reminder_log (
                    event_id TEXT NOT NULL,
                    occurrence_date TEXT NOT NULL,
                    reminded_at REAL NOT NULL,
                    PRIMARY KEY (event_id, occurrence_date)
                );

                CREATE TABLE IF NOT EXISTS meta_kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            # Безопасная миграция для существующих БД без recurrence_rule
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(events)").fetchall()}
            if "recurrence_rule" not in cols:
                conn.execute("ALTER TABLE events ADD COLUMN recurrence_rule TEXT DEFAULT 'none'")

    @staticmethod
    def _norm_date(date_str: str) -> str:
        raw = str(date_str or "").strip()
        if not raw:
            return datetime.date.today().isoformat()
        try:
            return datetime.date.fromisoformat(raw[:10]).isoformat()
        except Exception:
            return datetime.date.today().isoformat()

    @staticmethod
    def _norm_recurrence(rule: str) -> str:
        r = str(rule or "none").strip().lower()
        return r if r in VALID_RECURRENCES else "none"

    @staticmethod
    def _occurs_on(ev: dict, target_date: datetime.date) -> bool:
        try:
            start_d = datetime.date.fromisoformat(str(ev["event_date"])[:10])
        except Exception:
            return False
        rule = str(ev.get("recurrence_rule") or "none").strip().lower()
        if rule == "none":
            return target_date == start_d
        if target_date < start_d:
            return False
        if rule == "daily":
            return True
        if rule == "weekly":
            return target_date.weekday() == start_d.weekday()
        if rule == "even_week":
            return target_date.weekday() == start_d.weekday() and (target_date.isocalendar()[1] % 2 == 0)
        if rule == "odd_week":
            return target_date.weekday() == start_d.weekday() and (target_date.isocalendar()[1] % 2 == 1)
        if rule == "monthly":
            last_day = _pycal.monthrange(target_date.year, target_date.month)[1]
            return target_date.day == min(start_d.day, last_day)
        return target_date == start_d

    def add_event(
        self,
        title: str,
        event_date: str,
        *,
        start_time: str = "",
        end_time: str = "",
        description: str = "",
        category: str = "general",
        remind_minutes_before: int = 15,
        source: str = "manual",
        recurrence_rule: str = "none",
    ) -> dict:
        t = str(title or "").strip()[:160]
        if not t:
            return {"ok": False, "error": "Укажите название события."}
        eid = uuid.uuid4().hex[:12]
        edate = self._norm_date(event_date)
        rule = self._norm_recurrence(recurrence_rule)
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events
                    (id, title, event_date, start_time, end_time, description, category,
                     remind_minutes_before, reminded, source, recurrence_rule, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    eid,
                    t,
                    edate,
                    str(start_time or "").strip()[:10],
                    str(end_time or "").strip()[:10],
                    str(description or "").strip()[:1000],
                    str(category or "general").strip()[:40],
                    max(0, int(remind_minutes_before or 0)),
                    str(source or "manual").strip()[:40],
                    rule,
                    now,
                ),
            )
        return {
            "ok": True,
            "event": {
                "id": eid,
                "title": t,
                "event_date": edate,
                "start_time": str(start_time or "").strip()[:10],
                "end_time": str(end_time or "").strip()[:10],
                "description": str(description or "").strip()[:1000],
                "category": str(category or "general").strip()[:40],
                "remind_minutes_before": max(0, int(remind_minutes_before or 0)),
                "reminded": 0,
                "source": str(source or "manual").strip()[:40],
                "recurrence_rule": rule,
                "created_at": now,
            },
        }

    def list_events(self, *, month: str = None, event_date: str = None, limit: int = 200) -> list:
        with self._lock, self._connect() as conn:
            all_rows = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY event_date ASC, start_time ASC").fetchall()]

        if event_date:
            target = datetime.date.fromisoformat(self._norm_date(event_date))
            out = []
            for ev in all_rows:
                if self._occurs_on(ev, target):
                    item = dict(ev)
                    item["occurrence_date"] = target.isoformat()
                    item["is_recurring"] = (item.get("recurrence_rule") or "none") != "none"
                    out.append(item)
            out.sort(key=lambda e: (e.get("start_time") or "99:99", e.get("created_at") or 0))
            return out[: int(limit)]

        if month:
            mstr = str(month).strip()[:7]
            try:
                yr, mo = [int(x) for x in mstr.split("-")]
                days_in_month = _pycal.monthrange(yr, mo)[1]
            except Exception:
                today = datetime.date.today()
                yr, mo = today.year, today.month
                days_in_month = _pycal.monthrange(yr, mo)[1]
            out = []
            for day_num in range(1, days_in_month + 1):
                cur_d = datetime.date(yr, mo, day_num)
                for ev in all_rows:
                    if self._occurs_on(ev, cur_d):
                        item = dict(ev)
                        item["occurrence_date"] = cur_d.isoformat()
                        if item["event_date"] != cur_d.isoformat():
                            item["event_date"] = cur_d.isoformat()
                        item["is_recurring"] = (item.get("recurrence_rule") or "none") != "none"
                        out.append(item)
                        if len(out) >= int(limit):
                            return out
            out.sort(key=lambda e: (e.get("event_date") or "", e.get("start_time") or "99:99"))
            return out[: int(limit)]

        for ev in all_rows:
            ev["occurrence_date"] = ev["event_date"]
            ev["is_recurring"] = (ev.get("recurrence_rule") or "none") != "none"
        return all_rows[: int(limit)]

    def move_event_date(self, event_id: str, new_date: str) -> dict:
        eid = str(event_id or "").strip()
        nd = self._norm_date(new_date)
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE events SET event_date = ? WHERE id = ?", (nd, eid))
        return {"ok": cur.rowcount > 0, "id": eid, "event_date": nd}

    def delete_event(self, event_id: str) -> dict:
        eid = str(event_id or "").strip()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM events WHERE id = ?", (eid,))
            conn.execute("DELETE FROM reminder_log WHERE event_id = ?", (eid,))
        return {"ok": cur.rowcount > 0, "deleted": eid}

    def due_reminders(self, now_dt: datetime.datetime = None) -> list:
        now = now_dt or datetime.datetime.now()
        dates_to_check = [now.date(), now.date() + datetime.timedelta(days=1)]
        with self._lock, self._connect() as conn:
            logged = {
                (r["event_id"], r["occurrence_date"])
                for r in conn.execute("SELECT event_id, occurrence_date FROM reminder_log").fetchall()
            }
        due = []
        for check_d in dates_to_check:
            d_str = check_d.isoformat()
            for ev in self.list_events(event_date=d_str):
                if not ev.get("start_time"):
                    continue
                if ev.get("reminded") and not ev.get("is_recurring"):
                    continue
                if (ev["id"], d_str) in logged:
                    continue
                try:
                    hh, mm = [int(x) for x in str(ev["start_time"]).split(":")[:2]]
                    ev_dt = datetime.datetime.combine(check_d, datetime.time(hh, mm))
                    remind_at = ev_dt - datetime.timedelta(minutes=int(ev.get("remind_minutes_before") or 0))
                    if remind_at <= now <= ev_dt + datetime.timedelta(hours=2):
                        ev_copy = dict(ev)
                        ev_copy["occurrence_date"] = d_str
                        due.append(ev_copy)
                except Exception:
                    continue
        return due

    def mark_reminded(self, event_id: str, occurrence_date: str = "") -> bool:
        eid = str(event_id or "").strip()
        occ = self._norm_date(occurrence_date) if occurrence_date else datetime.date.today().isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO reminder_log (event_id, occurrence_date, reminded_at) VALUES (?, ?, ?)",
                (eid, occ, time.time()),
            )
            cur = conn.execute(
                "UPDATE events SET reminded = 1 WHERE id = ? AND (recurrence_rule IS NULL OR recurrence_rule = 'none')",
                (eid,),
            )
        return cur.rowcount > 0 or bool(eid)

    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM meta_kv WHERE key = ?", (str(key),)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO meta_kv (key, value) VALUES (?, ?)", (str(key), str(value)))

    def add_pending_event(
        self,
        title: str,
        event_date: str,
        *,
        start_time: str = "",
        description: str = "",
        source_recording: str = "",
    ) -> dict:
        t = str(title or "").strip()[:160]
        if not t:
            return {"ok": False, "error": "Пустое название предложенного события."}
        pid = uuid.uuid4().hex[:12]
        edate = self._norm_date(event_date)
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pending_events (id, title, event_date, start_time, description, source_recording, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    pid,
                    t,
                    edate,
                    str(start_time or "").strip()[:10],
                    str(description or "").strip()[:1000],
                    str(source_recording or "").strip()[:200],
                    now,
                ),
            )
        return {
            "ok": True,
            "pending": {
                "id": pid,
                "title": t,
                "event_date": edate,
                "start_time": str(start_time or "").strip()[:10],
                "description": str(description or "").strip()[:1000],
                "source_recording": str(source_recording or "").strip()[:200],
                "status": "pending",
            },
        }

    def list_pending_events(self) -> list:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pending_events WHERE status = 'pending' ORDER BY created_at DESC LIMIT 50"
            ).fetchall()
        return [dict(r) for r in rows]

    def approve_pending_event(self, pending_id: str) -> dict:
        pid = str(pending_id or "").strip()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM pending_events WHERE id = ? AND status = 'pending'", (pid,)).fetchone()
            if not row:
                return {"ok": False, "error": "Предложенное событие не найдено."}
            ev_data = dict(row)
            conn.execute("UPDATE pending_events SET status = 'approved' WHERE id = ?", (ev_data["id"],))
        return self.add_event(
            ev_data["title"],
            ev_data["event_date"],
            start_time=ev_data.get("start_time", ""),
            description=ev_data.get("description", ""),
            category="from_recording",
            source="recording",
        )

    def dismiss_pending_event(self, pending_id: str) -> dict:
        pid = str(pending_id or "").strip()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE pending_events SET status = 'dismissed' WHERE id = ? AND status = 'pending'",
                (pid,),
            )
        return {"ok": cur.rowcount > 0, "dismissed": pid}

    def get_day_digest(self, date_str: str = None) -> str:
        target = self._norm_date(date_str or datetime.date.today().isoformat())
        evs = self.list_events(event_date=target)
        if not evs:
            return f"На {target} событий в календаре Mike нет."
        lines = [f"События Mike на {target}:"]
        for e in evs:
            tm = f"{e['start_time']} — " if e.get("start_time") else ""
            rec = f" [{RECURRENCE_LABELS.get(e.get('recurrence_rule', 'none'), '')}]" if e.get("is_recurring") else ""
            lines.append(f"• {tm}{e['title']}{rec}" + (f" ({e['description']})" if e.get("description") else ""))
        return "\n".join(lines)

    def build_morning_briefing(self, date_str: str = None) -> dict:
        """Сформировать утренний брифинг: сегодняшние события, ближайшие 3 дня и неподтверждённые из записей."""
        target = datetime.date.fromisoformat(self._norm_date(date_str or datetime.date.today().isoformat()))
        today_evs = self.list_events(event_date=target.isoformat())
        upcoming = []
        for delta in (1, 2, 3):
            d = target + datetime.timedelta(days=delta)
            for ev in self.list_events(event_date=d.isoformat()):
                upcoming.append(ev)
        pending = self.list_pending_events()

        week_parity = "чётная" if target.isocalendar()[1] % 2 == 0 else "нечётная"
        lines = [f"Утренний брифинг Mike на {target.isoformat()} (неделя {target.isocalendar()[1]}, {week_parity}):"]
        if today_evs:
            lines.append(f"\nСегодня ({len(today_evs)}):")
            for e in today_evs:
                tm = f"{e['start_time']} — " if e.get("start_time") else ""
                lines.append(f"• {tm}{e['title']}" + (f" ({e['description']})" if e.get("description") else ""))
        else:
            lines.append("\nСегодня запланированных событий нет.")

        if upcoming:
            lines.append(f"\nБлижайшие 3 дня ({len(upcoming)}):")
            for e in upcoming[:6]:
                tm = f" {e['start_time']}" if e.get("start_time") else ""
                lines.append(f"• {e['occurrence_date']}{tm} — {e['title']}")

        if pending:
            lines.append(f"\nЖдут подтверждения из аудиозаписей: {len(pending)}")
            for p in pending[:3]:
                lines.append(f"• {p['event_date']} — {p['title']}")

        return {
            "ok": True,
            "date": target.isoformat(),
            "week_parity": week_parity,
            "today_count": len(today_evs),
            "upcoming_count": len(upcoming),
            "pending_count": len(pending),
            "text": "\n".join(lines),
        }

    # ── Экспорт / Импорт iCalendar (.ics, RFC 5545) ──

    @staticmethod
    def _ics_escape(val: str) -> str:
        return (
            str(val or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\n", "\\n")
        )

    @staticmethod
    def _ics_unescape(val: str) -> str:
        return (
            str(val or "")
            .replace("\\n", "\n")
            .replace("\\,", ",")
            .replace("\\;", ";")
            .replace("\\\\", "\\")
        )

    def export_ics(self) -> str:
        with self._lock, self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY event_date ASC, start_time ASC").fetchall()]

        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Mike Assistant//Local Calendar//RU",
            "CALSCALE:GREGORIAN",
        ]
        rrule_map = {
            "daily": "FREQ=DAILY",
            "weekly": "FREQ=WEEKLY",
            "even_week": "FREQ=WEEKLY;INTERVAL=2",
            "odd_week": "FREQ=WEEKLY;INTERVAL=2",
            "monthly": "FREQ=MONTHLY",
        }
        for ev in rows:
            d_clean = str(ev["event_date"]).replace("-", "")[:8]
            st = str(ev.get("start_time") or "").strip()
            et = str(ev.get("end_time") or "").strip()
            lines.append("BEGIN:VEVENT")
            lines.append(f"UID:{ev['id']}@mike.local")
            if st and ":" in st:
                hh, mm = st.split(":")[:2]
                lines.append(f"DTSTART:{d_clean}T{hh.zfill(2)}{mm.zfill(2)}00")
                if et and ":" in et:
                    eh, em = et.split(":")[:2]
                    lines.append(f"DTEND:{d_clean}T{eh.zfill(2)}{em.zfill(2)}00")
            else:
                lines.append(f"DTSTART;VALUE=DATE:{d_clean}")
            lines.append(f"SUMMARY:{self._ics_escape(ev['title'])}")
            if ev.get("description"):
                lines.append(f"DESCRIPTION:{self._ics_escape(ev['description'])}")
            rule = str(ev.get("recurrence_rule") or "none").lower()
            if rule in rrule_map:
                lines.append(f"RRULE:{rrule_map[rule]}")
            lines.append("END:VEVENT")
        lines.append("END:VCALENDAR")
        return "\r\n".join(lines) + "\r\n"

    def import_ics(self, ics_text: str) -> dict:
        raw = str(ics_text or "")
        if "BEGIN:VEVENT" not in raw:
            return {"ok": False, "error": "Файл не содержит событий VEVENT (.ics)."}
        # RFC 5545 unfolding
        unfolded = re.sub(r"\r?\n[ \t]", "", raw)
        blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, re.S)
        imported = []
        for blk in blocks:
            fields = {}
            for line in blk.splitlines():
                line = line.strip()
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k_base = k.split(";", 1)[0].upper()
                fields[k_base] = v.strip()
            summary = self._ics_unescape(fields.get("SUMMARY", "")).strip()
            dtstart = fields.get("DTSTART", "")
            if not summary or len(dtstart) < 8:
                continue
            m_date = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?", dtstart)
            if not m_date:
                continue
            ev_date = f"{m_date.group(1)}-{m_date.group(2)}-{m_date.group(3)}"
            st_time = f"{m_date.group(4)}:{m_date.group(5)}" if m_date.group(4) else ""
            et_time = ""
            if fields.get("DTEND"):
                m_end = re.match(r"\d{8}T(\d{2})(\d{2})", fields["DTEND"])
                if m_end:
                    et_time = f"{m_end.group(1)}:{m_end.group(2)}"
            rrule = fields.get("RRULE", "").upper()
            rec = "none"
            if "FREQ=DAILY" in rrule:
                rec = "daily"
            elif "FREQ=MONTHLY" in rrule:
                rec = "monthly"
            elif "FREQ=WEEKLY" in rrule:
                if "INTERVAL=2" in rrule:
                    wk = datetime.date.fromisoformat(ev_date).isocalendar()[1]
                    rec = "even_week" if wk % 2 == 0 else "odd_week"
                else:
                    rec = "weekly"
            res = self.add_event(
                summary,
                ev_date,
                start_time=st_time,
                end_time=et_time,
                description=self._ics_unescape(fields.get("DESCRIPTION", "")),
                source="ics_import",
                recurrence_rule=rec,
            )
            if res.get("ok"):
                imported.append(res["event"])
        return {"ok": True, "imported": len(imported), "events": imported}


class CalendarReminderService:
    """Тихий фоновый сервис напоминаний календаря (Windows Toast / callback + Telegram + утренний брифинг)."""

    def __init__(self, store: CalendarStore = None, *, on_notify=None, briefing_hour: int = 8, evening_hour: int = 21, poll_sec: float = 60.0):
        self.store = store or get_calendar_store()
        self.on_notify = on_notify
        self.briefing_hour = max(0, min(23, int(briefing_hour)))
        self.evening_hour = max(0, min(23, int(evening_hour)))
        self.poll_sec = max(5.0, float(poll_sec))
        self._stop = threading.Event()
        self._thread = None

    def _deliver(self, title: str, body: str) -> None:
        if callable(self.on_notify):
            try:
                self.on_notify(title, body)
            except Exception:
                pass
        try:
            import telegram_bridge
            tg = telegram_bridge.get_telegram_bridge()
            if tg and hasattr(tg, "send_notification"):
                tg.send_notification(f"{title}\n{body}")
        except Exception:
            pass

    def tick(self, now_dt: datetime.datetime = None) -> dict:
        now = now_dt or datetime.datetime.now()
        sent_reminders = 0
        for ev in self.store.due_reminders(now_dt=now):
            tm = f" в {ev['start_time']}" if ev.get("start_time") else ""
            self._deliver(f"Напоминание Mike: {ev['title']}", f"{ev['occurrence_date']}{tm}")
            self.store.mark_reminded(ev["id"], ev.get("occurrence_date", ""))
            sent_reminders += 1

        briefing_sent = False
        today_key = now.date().isoformat()
        if now.hour >= self.briefing_hour and self.store.get_meta("last_briefing_date") != today_key:
            brief = self.store.build_morning_briefing(today_key)
            if brief.get("today_count", 0) > 0 or brief.get("pending_count", 0) > 0:
                self._deliver("Утренний брифинг Mike", brief["text"])
                briefing_sent = True
            self.store.set_meta("last_briefing_date", today_key)

        evening_sent = False
        if now.hour >= self.evening_hour and self.store.get_meta("last_evening_review_date") != today_key:
            try:
                import daily_review
                rev = daily_review.build_evening_review(today_key, cal_store=self.store)
                if rev.get("ok") and rev.get("text"):
                    self._deliver("Вечерний разбор дня Mike", rev["text"])
                    evening_sent = True
            except Exception:
                pass
            self.store.set_meta("last_evening_review_date", today_key)

        return {"reminders_sent": sent_reminders, "briefing_sent": briefing_sent, "evening_sent": evening_sent}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mike-calendar-reminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self._stop.wait(self.poll_sec)


_CALENDAR = None


def get_calendar_store(db_path: str = None) -> CalendarStore:
    global _CALENDAR
    if db_path:
        return CalendarStore(db_path=db_path)
    if _CALENDAR is None:
        _CALENDAR = CalendarStore()
    return _CALENDAR
