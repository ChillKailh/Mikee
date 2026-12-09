"""Локальный SQLite-календарь Mike: события, напоминания, дневная сводка и предложенные события из записей."""

from __future__ import annotations

import contextlib
import datetime
import os
import sqlite3
import threading
import time
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache", "mike_calendar.db")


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
                """
            )

    @staticmethod
    def _norm_date(date_str: str) -> str:
        raw = str(date_str or "").strip()
        if not raw:
            return datetime.date.today().isoformat()
        try:
            return datetime.date.fromisoformat(raw[:10]).isoformat()
        except Exception:
            return datetime.date.today().isoformat()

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
    ) -> dict:
        t = str(title or "").strip()[:160]
        if not t:
            return {"ok": False, "error": "Укажите название события."}
        eid = uuid.uuid4().hex[:12]
        edate = self._norm_date(event_date)
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events
                    (id, title, event_date, start_time, end_time, description, category, remind_minutes_before, reminded, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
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
                "created_at": now,
            },
        }

    def list_events(self, *, month: str = None, event_date: str = None, limit: int = 200) -> list:
        with self._lock, self._connect() as conn:
            if event_date:
                rows = conn.execute(
                    "SELECT * FROM events WHERE event_date = ? ORDER BY start_time ASC, created_at ASC LIMIT ?",
                    (self._norm_date(event_date), int(limit)),
                ).fetchall()
            elif month:
                prefix = str(month).strip()[:7] + "%"
                rows = conn.execute(
                    "SELECT * FROM events WHERE event_date LIKE ? ORDER BY event_date ASC, start_time ASC LIMIT ?",
                    (prefix, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events ORDER BY event_date ASC, start_time ASC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [dict(r) for r in rows]

    def delete_event(self, event_id: str) -> dict:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM events WHERE id = ?", (str(event_id or ""),))
        return {"ok": cur.rowcount > 0, "deleted": str(event_id or "")}

    def due_reminders(self, now_dt: datetime.datetime = None) -> list:
        now = now_dt or datetime.datetime.now()
        today_str = now.date().isoformat()
        tomorrow_str = (now.date() + datetime.timedelta(days=1)).isoformat()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE reminded = 0 AND event_date IN (?, ?) AND start_time != ''",
                (today_str, tomorrow_str),
            ).fetchall()
        due = []
        for r in rows:
            ev = dict(r)
            try:
                hh, mm = [int(x) for x in ev["start_time"].split(":")[:2]]
                ev_dt = datetime.datetime.combine(datetime.date.fromisoformat(ev["event_date"]), datetime.time(hh, mm))
                remind_at = ev_dt - datetime.timedelta(minutes=int(ev.get("remind_minutes_before") or 0))
                if remind_at <= now <= ev_dt + datetime.timedelta(hours=2):
                    due.append(ev)
            except Exception:
                continue
        return due

    def mark_reminded(self, event_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE events SET reminded = 1 WHERE id = ?", (str(event_id or ""),))
        return cur.rowcount > 0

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
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM pending_events WHERE id = ? AND status = 'pending'", (str(pending_id or ""),)).fetchone()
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
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE pending_events SET status = 'dismissed' WHERE id = ? AND status = 'pending'",
                (str(pending_id or ""),),
            )
        return {"ok": cur.rowcount > 0, "dismissed": str(pending_id or "")}

    def get_day_digest(self, date_str: str = None) -> str:
        target = self._norm_date(date_str or datetime.date.today().isoformat())
        evs = self.list_events(event_date=target)
        if not evs:
            return f"На {target} событий в календаре Mike нет."
        lines = [f"📅 События Mike на {target}:"]
        for e in evs:
            tm = f"{e['start_time']} — " if e.get("start_time") else ""
            lines.append(f"• {tm}{e['title']}" + (f" ({e['description']})" if e.get("description") else ""))
        return "\n".join(lines)


_CALENDAR = None


def get_calendar_store(db_path: str = None) -> CalendarStore:
    global _CALENDAR
    if db_path:
        return CalendarStore(db_path=db_path)
    if _CALENDAR is None:
        _CALENDAR = CalendarStore()
    return _CALENDAR
