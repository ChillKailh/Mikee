"""Центр активности Mike: учёт задач и субагентов, пауза/отмена/подтверждение, восстановление после перезапуска."""
import contextlib
import json
import os
import sqlite3
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ACTIVITY_DB = os.path.join(HERE, "mike_activity.db")


TERMINAL_STATES = frozenset({"completed", "cancelled", "failed"})


class ActivityCenter:
    """Постоянное хранилище задач, субагентов, ошибок и ожидающих подтверждений."""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or DEFAULT_ACTIVITY_DB
        self._lock = threading.RLock()
        self._ensure_db()

    @contextlib.contextmanager
    def _connect(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            with conn:
                yield conn
        finally:
            conn.close()

    def _ensure_db(self):
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'task',
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    model_used TEXT NOT NULL DEFAULT '',
                    current_action TEXT NOT NULL DEFAULT '',
                    subagents_json TEXT NOT NULL DEFAULT '[]',
                    safe_to_resume INTEGER NOT NULL DEFAULT 1,
                    session_id TEXT NOT NULL DEFAULT '',
                    context_json TEXT NOT NULL DEFAULT '{}',
                    result_summary TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_operations (
                    task_id TEXT NOT NULL,
                    op_key TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'started',
                    result_summary TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (task_id, op_key)
                )
                """
            )
        try:
            import db_migrations
            db_migrations.run_migrations(
                self.db_path,
                [(1, "CREATE INDEX IF NOT EXISTS idx_activity_tasks_status ON activity_tasks(status);")],
            )
        except Exception:
            pass

    def create_task(
        self,
        title: str,
        *,
        kind: str = "task",
        model_used: str = "",
        safe_to_resume: bool = True,
        session_id: str = "",
        context: dict = None,
        status: str = "running",
    ) -> dict:
        tid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO activity_tasks
                   (id, title, kind, status, progress, model_used, current_action, subagents_json,
                    safe_to_resume, session_id, context_json, result_summary, error, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 0, ?, '', '[]', ?, ?, ?, '', '', ?, ?)""",
                (
                    tid,
                    str(title or "Задача")[:200],
                    str(kind or "task"),
                    str(status or "running"),
                    str(model_used or ""),
                    1 if safe_to_resume else 0,
                    str(session_id or ""),
                    json.dumps(context or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return self.get_task(tid)

    def update_task(
        self,
        task_id: str,
        *,
        status: str = None,
        progress: int = None,
        current_action: str = None,
        model_used: str = None,
        subagents: list = None,
        result_summary: str = None,
        error: str = None,
        expected_statuses: tuple[str, ...] = None,
        reject_statuses: tuple[str, ...] = None,
    ) -> dict | None:
        updates = {}
        if status is not None:
            updates["status"] = str(status)
        if progress is not None:
            updates["progress"] = max(0, min(100, int(progress)))
        if current_action is not None:
            updates["current_action"] = str(current_action)[:300]
        if model_used is not None:
            updates["model_used"] = str(model_used)
        if subagents is not None:
            updates["subagents_json"] = json.dumps(subagents, ensure_ascii=False)
        if result_summary is not None:
            updates["result_summary"] = str(result_summary)[:4000]
        if error is not None:
            updates["error"] = str(error)[:1000]
        if not updates:
            return self.get_task(task_id)
        updates["updated_at"] = time.time()
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [task_id]
        with self._lock, self._connect() as conn:
            where = "id = ?"
            if "status" in updates:
                # Keep every transition precondition in the UPDATE itself: a prior SELECT
                # is only an observation and may be stale by the time this write executes.
                if expected_statuses is not None:
                    allowed = tuple(str(value) for value in expected_statuses)
                    if allowed:
                        marks = ", ".join("?" for _ in allowed)
                        where += f" AND status IN ({marks})"
                        vals.extend(allowed)
                    else:
                        where += " AND 0"
                if reject_statuses:
                    rejected = tuple(str(value) for value in reject_statuses)
                    marks = ", ".join("?" for _ in rejected)
                    where += f" AND status NOT IN ({marks})"
                    vals.extend(rejected)
                terminal_marks = ", ".join("?" for _ in TERMINAL_STATES)
                where += f" AND (status NOT IN ({terminal_marks}) OR status = ?)"
                vals.extend(list(TERMINAL_STATES))
                vals.append(updates["status"])
            conn.execute(f"UPDATE activity_tasks SET {cols} WHERE {where}", vals)
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM activity_tasks WHERE id = ?", (task_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def list_tasks(self, *, status: str = None, limit: int = 100) -> list:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM activity_tasks WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                    (status, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM activity_tasks ORDER BY updated_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def pause_task(self, task_id: str) -> dict | None:
        task = self.get_task(task_id)
        if not task or task["status"] not in ("running", "queued"):
            return task
        return self.update_task(
            task_id, status="paused", current_action="Приостановлено пользователем",
            expected_statuses=("running", "queued"),
        )

    def resume_task(self, task_id: str) -> dict | None:
        task = self.get_task(task_id)
        if not task or task["status"] not in ("paused", "queued"):
            return task
        return self.update_task(
            task_id, status="running", current_action="Возобновлено",
            expected_statuses=("paused", "queued"),
        )

    def cancel_task(self, task_id: str) -> dict | None:
        task = self.get_task(task_id)
        if not task or task["status"] in ("completed", "cancelled"):
            return task
        return self.update_task(
            task_id, status="cancelled", current_action="Отменено пользователем",
            reject_statuses=tuple(TERMINAL_STATES),
        )

    def confirm_task(self, task_id: str, *, approved: bool) -> dict | None:
        task = self.get_task(task_id)
        if not task or task["status"] != "waiting_confirm":
            return task
        if approved:
            return self.update_task(
                task_id, status="running", current_action="Подтверждено пользователем",
                expected_statuses=("waiting_confirm",),
            )
        return self.update_task(
            task_id, status="cancelled", current_action="Отклонено пользователем",
            expected_statuses=("waiting_confirm",),
        )

    def recover_after_restart(self) -> dict:
        """Восстановить прерванные задачи: безопасные -> в очередь, рискованные -> ожидание подтверждения; завершённые не трогать."""
        auto_resumed = []
        awaiting_confirm = []
        with self._lock, self._connect() as conn:
            # Acquire the SQLite write reservation before reading the recovery snapshot.
            # This serializes recovery across ActivityCenter instances/processes.
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT * FROM activity_tasks WHERE status IN ('running', 'queued')"
            ).fetchall()
            now = time.time()
            for r in rows:
                if r["safe_to_resume"]:
                    if r["status"] == "running":
                        conn.execute(
                            "UPDATE activity_tasks SET status = 'queued', current_action = 'Готово к безопасному возобновлению', updated_at = ? WHERE id = ?",
                            (now, r["id"]),
                        )
                    # A safe task already queued needs no write: keep recovery idempotent.
                    auto_resumed.append(r["id"])
                else:
                    conn.execute(
                        "UPDATE activity_tasks SET status = 'waiting_confirm', current_action = 'Ожидает подтверждения после перезапуска', updated_at = ? WHERE id = ?",
                        (now, r["id"]),
                    )
                    awaiting_confirm.append(r["id"])
        return {"auto_resumed": auto_resumed, "awaiting_confirm": awaiting_confirm}


    def record_operation(
        self,
        task_id: str,
        op_key: str,
        *,
        status: str = "started",
        result_summary: str = "",
    ) -> dict:
        """Зафиксировать идемпотентный ключ побочной операции (started -> verified/completed/failed)."""
        now = time.time()
        tid = str(task_id or "").strip()
        key = str(op_key or "").strip()[:160]
        if not tid or not key:
            raise ValueError("task_id и op_key обязательны")
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO activity_operations (task_id, op_key, status, result_summary, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(task_id, op_key) DO UPDATE SET
                     status = excluded.status,
                     result_summary = excluded.result_summary,
                     updated_at = excluded.updated_at""",
                (tid, key, str(status or "started"), str(result_summary or "")[:1000], now, now),
            )
        return self.get_operation(tid, key)

    def get_operation(self, task_id: str, op_key: str) -> dict | None:
        """Проверить статус ранее зарегистрированной побочной операции (для безопасного повтора после сбоя)."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM activity_operations WHERE task_id = ? AND op_key = ?",
                (str(task_id or ""), str(op_key or "")),
            ).fetchone()
            return dict(row) if row else None

    @staticmethod
    def _row_to_dict(row) -> dict:
        d = dict(row)
        d["safe_to_resume"] = bool(d["safe_to_resume"])
        try:
            d["subagents"] = json.loads(d.pop("subagents_json", "[]") or "[]")
        except json.JSONDecodeError:
            d["subagents"] = []
        try:
            d["context"] = json.loads(d.pop("context_json", "{}") or "{}")
        except json.JSONDecodeError:
            d["context"] = {}
        return d
