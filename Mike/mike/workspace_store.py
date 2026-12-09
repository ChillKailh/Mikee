"""Локальное хранилище чатов, проектов, 3-уровневой памяти и ручных резервных копий (SQLite WAL)."""
import contextlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(HERE, "mike_workspace.db")

SCHEMA_VERSION = 1

_SKIP_TREE_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache", ".ruff_cache", "dist", "build"}


def _now() -> float:
    return time.time()


def _uid() -> str:
    return uuid.uuid4().hex[:12]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


class WorkspaceStore:
    """Потокобезопасное локальное хранилище Mike (чаты, проекты, память, экспорт/бэкап)."""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self._lock = threading.RLock()
        self._ensure_db()

    @contextlib.contextmanager
    def _connect(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            with conn:
                yield conn
        finally:
            conn.close()

    def _ensure_db(self):
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    folder_path TEXT NOT NULL DEFAULT '',
                    instructions TEXT NOT NULL DEFAULT '',
                    model_fast TEXT NOT NULL DEFAULT '',
                    model_default TEXT NOT NULL DEFAULT '',
                    model_deep TEXT NOT NULL DEFAULT '',
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_documents (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    path TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    content_preview TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    added_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'normal',
                    project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    model_override TEXT NOT NULL DEFAULT '',
                    mode TEXT NOT NULL DEFAULT 'auto',
                    network_enabled INTEGER NOT NULL DEFAULT 1,
                    session_state TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    parent_id TEXT,
                    branch_id TEXT NOT NULL DEFAULT 'main',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    model_used TEXT NOT NULL DEFAULT '',
                    stopped INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    edited_at REAL
                );
                CREATE TABLE IF NOT EXISTS memory_items (
                    id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    scope_id TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    norm_content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'fact',
                    source TEXT NOT NULL DEFAULT 'user',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_chats_cat_upd ON chats(category, pinned, updated_at);
                CREATE INDEX IF NOT EXISTS idx_memory_scope ON memory_items(scope, scope_id);
                """
            )
            cur = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
            ver = cur[0] if cur and cur[0] is not None else 0
            if ver < SCHEMA_VERSION:
                conn.execute(
                    "INSERT OR REPLACE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, _now()),
                )

    def check_integrity(self) -> dict:
        """Проверить целостность SQLite-базы."""
        with self._lock, self._connect() as conn:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            status = row[0] if row else "unknown"
            ver = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            return {"ok": status == "ok", "status": status, "schema_version": ver}

    # ---------- Проекты ----------

    def create_project(
        self,
        name: str,
        *,
        description: str = "",
        folder_path: str = "",
        instructions: str = "",
        model_fast: str = "",
        model_default: str = "",
        model_deep: str = "",
    ) -> dict:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Название проекта не может быть пустым.")
        pid = _uid()
        now = _now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO projects
                   (id, name, description, folder_path, instructions, model_fast, model_default, model_deep, archived, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (
                    pid,
                    clean_name[:160],
                    str(description or "")[:2000],
                    str(folder_path or "").strip(),
                    str(instructions or "")[:8000],
                    str(model_fast or "").strip(),
                    str(model_default or "").strip(),
                    str(model_deep or "").strip(),
                    now,
                    now,
                ),
            )
        return self.get_project(pid)

    def get_project(self, project_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                return None
            proj = dict(row)
            proj["models"] = {
                "fast": proj["model_fast"],
                "default": proj["model_default"],
                "deep": proj["model_deep"],
            }
            docs = conn.execute(
                "SELECT id, path, title, size_bytes, added_at FROM project_documents WHERE project_id = ? ORDER BY added_at DESC",
                (project_id,),
            ).fetchall()
            proj["documents"] = [dict(d) for d in docs]
            chats = conn.execute(
                "SELECT id, title, category, pinned, archived, updated_at FROM chats WHERE project_id = ? ORDER BY pinned DESC, updated_at DESC",
                (project_id,),
            ).fetchall()
            proj["chats"] = [dict(c) for c in chats]
            return proj

    def list_projects(self, *, include_archived: bool = False) -> list:
        with self._lock, self._connect() as conn:
            q = "SELECT * FROM projects"
            if not include_archived:
                q += " WHERE archived = 0"
            q += " ORDER BY updated_at DESC"
            rows = conn.execute(q).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["models"] = {
                    "fast": item["model_fast"],
                    "default": item["model_default"],
                    "deep": item["model_deep"],
                }
                out.append(item)
            return out

    def update_project(self, project_id: str, **fields) -> dict | None:
        allowed = {"name", "description", "folder_path", "instructions", "model_fast", "model_default", "model_deep", "archived"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_project(project_id)
        if "name" in updates:
            updates["name"] = str(updates["name"] or "").strip()[:160]
            if not updates["name"]:
                raise ValueError("Название проекта не может быть пустым.")
        updates["updated_at"] = _now()
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [project_id]
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE projects SET {cols} WHERE id = ?", vals)
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM memory_items WHERE scope = 'project' AND scope_id = ?", (project_id,))
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    def add_project_document(self, project_id: str, title: str, *, path: str = "", content_preview: str = "", size_bytes: int = 0) -> dict:
        did = _uid()
        now = _now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO project_documents (id, project_id, path, title, content_preview, size_bytes, added_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (did, project_id, str(path or ""), str(title or "Документ")[:200], str(content_preview or "")[:12000], int(size_bytes or 0), now),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
        return {"id": did, "project_id": project_id, "path": path, "title": title, "size_bytes": size_bytes, "added_at": now}

    def remove_project_document(self, document_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM project_documents WHERE id = ?", (document_id,))
            return cur.rowcount > 0

    def get_project_tree(self, project_id: str, *, max_depth: int = 3, max_entries: int = 200) -> list:
        proj = self.get_project(project_id)
        if not proj or not proj.get("folder_path"):
            return []
        root = os.path.abspath(proj["folder_path"])
        if not os.path.isdir(root):
            return []
        entries = []
        for dirpath, dirnames, filenames in os.walk(root):
            rel = os.path.relpath(dirpath, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            dirnames[:] = [d for d in sorted(dirnames) if d not in _SKIP_TREE_DIRS and not d.startswith(".")]
            if depth >= max_depth:
                dirnames[:] = []
            for d in dirnames:
                entries.append({"path": os.path.relpath(os.path.join(dirpath, d), root).replace("\\", "/"), "type": "dir"})
                if len(entries) >= max_entries:
                    return entries
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                entries.append({"path": os.path.relpath(os.path.join(dirpath, fn), root).replace("\\", "/"), "type": "file"})
                if len(entries) >= max_entries:
                    return entries
        return entries

    # ---------- Чаты и история ----------

    def create_chat(
        self,
        title: str = "Новый чат",
        *,
        category: str = "normal",
        project_id: str = None,
        model_override: str = "",
        mode: str = "auto",
        network_enabled: bool = True,
    ) -> dict:
        cat = category if category in ("normal", "cowork", "coding") else "normal"
        cid = _uid()
        now = _now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO chats
                   (id, title, category, project_id, pinned, archived, model_override, mode, network_enabled, session_state, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 0, 0, ?, ?, ?, '{}', ?, ?)""",
                (
                    cid,
                    str(title or "Новый чат").strip()[:160] or "Новый чат",
                    cat,
                    project_id,
                    str(model_override or "").strip(),
                    mode if mode in ("auto", "fast", "default", "deep") else "auto",
                    1 if network_enabled else 0,
                    now,
                    now,
                ),
            )
        return self.get_chat(cid)

    def get_chat(self, chat_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item["pinned"] = bool(item["pinned"])
            item["archived"] = bool(item["archived"])
            item["network_enabled"] = bool(item["network_enabled"])
            try:
                item["session_state"] = json.loads(item["session_state"] or "{}")
            except json.JSONDecodeError:
                item["session_state"] = {}
            return item

    def list_chats(
        self,
        *,
        category: str = None,
        project_id: str = None,
        include_archived: bool = False,
        search: str = "",
        limit: int = 200,
    ) -> list:
        clauses, params = [], []
        if category in ("normal", "cowork", "coding"):
            clauses.append("c.category = ?")
            params.append(category)
        if project_id is not None:
            clauses.append("c.project_id = ?")
            params.append(project_id)
        if not include_archived:
            clauses.append("c.archived = 0")
        q_search = str(search or "").strip()
        if q_search:
            clauses.append("(c.title LIKE ? OR EXISTS (SELECT 1 FROM messages m WHERE m.chat_id = c.id AND m.content LIKE ?))")
            like = f"%{q_search}%"
            params.extend([like, like])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT c.* FROM chats c{where} ORDER BY c.pinned DESC, c.updated_at DESC LIMIT ?"
        params.append(int(limit))
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["pinned"] = bool(d["pinned"])
                d["archived"] = bool(d["archived"])
                d["network_enabled"] = bool(d["network_enabled"])
                out.append(d)
            return out

    def update_chat(self, chat_id: str, **fields) -> dict | None:
        allowed = {"title", "category", "project_id", "pinned", "archived", "model_override", "mode", "network_enabled", "session_state"}
        updates = {}
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in ("pinned", "archived", "network_enabled"):
                updates[k] = 1 if v else 0
            elif k == "session_state":
                updates[k] = json.dumps(v if isinstance(v, dict) else {}, ensure_ascii=False)
            elif k == "title":
                updates[k] = str(v or "Чат").strip()[:160] or "Чат"
            else:
                updates[k] = v
        if not updates:
            return self.get_chat(chat_id)
        updates["updated_at"] = _now()
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [chat_id]
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE chats SET {cols} WHERE id = ?", vals)
        return self.get_chat(chat_id)

    def delete_chat(self, chat_id: str) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM memory_items WHERE scope = 'chat' AND scope_id = ?", (chat_id,))
            cur = conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
            return cur.rowcount > 0

    def add_message(
        self,
        chat_id: str,
        role: str,
        content: str,
        *,
        attachments: list = None,
        parent_id: str = None,
        branch_id: str = "main",
        model_used: str = "",
        stopped: bool = False,
    ) -> dict:
        mid = _uid()
        now = _now()
        att_json = json.dumps(attachments or [], ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO messages
                   (id, chat_id, parent_id, branch_id, role, content, attachments_json, model_used, stopped, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (mid, chat_id, parent_id, str(branch_id or "main"), str(role), str(content or ""), att_json, str(model_used or ""), 1 if stopped else 0, now),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
        return self._row_to_message(row)

    def get_messages(self, chat_id: str, *, branch_id: str = "main") -> list:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE chat_id = ? AND branch_id = ? ORDER BY created_at ASC, rowid ASC",
                (chat_id, branch_id),
            ).fetchall()
            return [self._row_to_message(r) for r in rows]

    def edit_message(self, message_id: str, new_content: str) -> dict | None:
        now = _now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE messages SET content = ?, edited_at = ? WHERE id = ?",
                (str(new_content or ""), now, message_id),
            )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, row["chat_id"]))
            return self._row_to_message(row)

    def delete_messages_after(self, chat_id: str, message_id: str, *, inclusive: bool = False, branch_id: str = "main") -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT rowid FROM messages WHERE id = ? AND chat_id = ?", (message_id, chat_id)).fetchone()
            if not row:
                return 0
            op = ">=" if inclusive else ">"
            cur = conn.execute(
                f"DELETE FROM messages WHERE chat_id = ? AND branch_id = ? AND rowid {op} ?",
                (chat_id, branch_id, row["rowid"]),
            )
            return cur.rowcount

    def branch_chat_from(self, chat_id: str, message_id: str, *, new_title: str = None) -> dict | None:
        """Создать новый чат-ветку с историей вплоть до указанного сообщения."""
        source = self.get_chat(chat_id)
        if not source:
            return None
        msgs = self.get_messages(chat_id)
        cutoff = []
        found = False
        for m in msgs:
            cutoff.append(m)
            if m["id"] == message_id:
                found = True
                break
        if not found:
            return None
        title = new_title or f"{source['title']} (ветка)"
        branched = self.create_chat(
            title,
            category=source["category"],
            project_id=source["project_id"],
            model_override=source["model_override"],
            mode=source["mode"],
            network_enabled=source["network_enabled"],
        )
        for m in cutoff:
            self.add_message(
                branched["id"],
                m["role"],
                m["content"],
                attachments=m["attachments"],
                model_used=m["model_used"],
                stopped=m["stopped"],
            )
        return branched

    def search_messages(self, query: str, *, project_id: str = None, category: str = None, limit: int = 50) -> list:
        q = str(query or "").strip()
        if not q:
            return []
        clauses = ["m.content LIKE ?"]
        params = [f"%{q}%"]
        if project_id:
            clauses.append("c.project_id = ?")
            params.append(project_id)
        if category in ("normal", "cowork", "coding"):
            clauses.append("c.category = ?")
            params.append(category)
        params.append(int(limit))
        sql = (
            "SELECT m.*, c.title AS chat_title, c.category AS chat_category, c.project_id AS project_id "
            "FROM messages m JOIN chats c ON c.id = m.chat_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY m.created_at DESC LIMIT ?"
        )
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                d = self._row_to_message(r)
                d["chat_title"] = r["chat_title"]
                d["chat_category"] = r["chat_category"]
                d["project_id"] = r["project_id"]
                out.append(d)
            return out

    def export_chat(self, chat_id: str, *, fmt: str = "markdown") -> str | None:
        chat = self.get_chat(chat_id)
        if not chat:
            return None
        msgs = self.get_messages(chat_id)
        if fmt == "json":
            return json.dumps({"chat": chat, "messages": msgs}, ensure_ascii=False, indent=2)
        lines = [f"# {chat['title']}", ""]
        for m in msgs:
            who = "Пользователь" if m["role"] == "user" else ("Mike" if m["role"] == "assistant" else m["role"])
            lines.append(f"## {who}")
            lines.append(m["content"])
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _row_to_message(row) -> dict:
        d = dict(row)
        d["stopped"] = bool(d.get("stopped"))
        try:
            d["attachments"] = json.loads(d.pop("attachments_json", "[]") or "[]")
        except json.JSONDecodeError:
            d["attachments"] = []
        return d

    # ---------- 3-уровневая память ----------

    def remember(
        self,
        content: str,
        *,
        scope: str = "global",
        scope_id: str = "",
        category: str = "fact",
        source: str = "user",
    ) -> dict:
        clean = str(content or "").strip()
        if not clean:
            raise ValueError("Текст памяти не может быть пустым.")
        sc = scope if scope in ("global", "project", "chat") else "global"
        sid = "" if sc == "global" else str(scope_id or "").strip()
        if sc in ("project", "chat") and not sid:
            raise ValueError(f"Для уровня памяти {sc} требуется scope_id.")
        norm = _norm(clean)
        now = _now()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM memory_items WHERE scope = ? AND scope_id = ? AND norm_content = ?",
                (sc, sid, norm),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE memory_items SET content = ?, category = ?, source = ?, updated_at = ? WHERE id = ?",
                    (clean[:2000], category, source, now, existing["id"]),
                )
                mid = existing["id"]
            else:
                mid = _uid()
                conn.execute(
                    """INSERT INTO memory_items (id, scope, scope_id, content, norm_content, category, source, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (mid, sc, sid, clean[:2000], norm, category, source, now, now),
                )
            row = conn.execute("SELECT * FROM memory_items WHERE id = ?", (mid,)).fetchone()
            return dict(row)

    def list_memory(self, *, scope: str = None, scope_id: str = None, query: str = "") -> list:
        clauses, params = [], []
        if scope in ("global", "project", "chat"):
            clauses.append("scope = ?")
            params.append(scope)
        if scope_id is not None:
            clauses.append("scope_id = ?")
            params.append(scope_id)
        if str(query or "").strip():
            clauses.append("content LIKE ?")
            params.append(f"%{query.strip()}%")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM memory_items{where} ORDER BY updated_at DESC", params).fetchall()
            return [dict(r) for r in rows]

    def update_memory(self, item_id: str, content: str) -> dict | None:
        clean = str(content or "").strip()
        if not clean:
            raise ValueError("Текст памяти не может быть пустым.")
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE memory_items SET content = ?, norm_content = ?, updated_at = ? WHERE id = ?",
                (clean[:2000], _norm(clean), _now(), item_id),
            )
            row = conn.execute("SELECT * FROM memory_items WHERE id = ?", (item_id,)).fetchone()
            return dict(row) if row else None

    def delete_memory(self, item_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memory_items WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    def clear_memory(self, *, scope: str = None, scope_id: str = None) -> int:
        clauses, params = [], []
        if scope in ("global", "project", "chat"):
            clauses.append("scope = ?")
            params.append(scope)
        if scope_id is not None:
            clauses.append("scope_id = ?")
            params.append(scope_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock, self._connect() as conn:
            cur = conn.execute(f"DELETE FROM memory_items{where}", params)
            return cur.rowcount

    def get_memory_context(self, *, project_id: str = None, chat_id: str = None, limit_per_scope: int = 12) -> str:
        """Собрать изолированный контекст памяти: глобальная + выбранного проекта + выбранного чата."""
        sections = []
        glob = self.list_memory(scope="global", scope_id="")[:limit_per_scope]
        if glob:
            sections.append("Глобальная память:\n" + "\n".join(f"- {m['content']}" for m in glob))
        if project_id:
            proj = self.list_memory(scope="project", scope_id=project_id)[:limit_per_scope]
            if proj:
                sections.append("Память проекта:\n" + "\n".join(f"- {m['content']}" for m in proj))
        if chat_id:
            ch = self.list_memory(scope="chat", scope_id=chat_id)[:limit_per_scope]
            if ch:
                sections.append("Контекст чата:\n" + "\n".join(f"- {m['content']}" for m in ch))
        return "\n\n".join(sections)

    @staticmethod
    def extract_memory_candidates(text: str) -> list:
        """Локальное извлечение явных предпочтений и договорённостей из текста."""
        patterns = [
            (r"(?:запомни(?:\s+что)?|учти(?:\s+что)?|всегда\s+используй|предпочитаю)\s*[:,-]?\s*(.+)", "preference"),
            (r"(?:договорились|правило\s+проекта)\s*[:,-]?\s*(.+)", "agreement"),
        ]
        found = []
        for raw_line in str(text or "").splitlines():
            line = raw_line.strip()
            if not line or len(line) > 300:
                continue
            for rx, cat in patterns:
                m = re.match(rx, line, re.IGNORECASE)
                if m:
                    fact = m.group(1).strip(" .")
                    if len(fact) >= 4:
                        found.append({"content": fact, "category": cat})
                    break
        return found

    # ---------- Ручной экспорт, импорт и резервное копирование ----------

    def export_bundle(self, output_path: str) -> dict:
        """Экспортировать все проекты, чаты, сообщения и память в JSON-файл."""
        with self._lock, self._connect() as conn:
            payload = {
                "format": "mike-workspace-backup",
                "schema_version": SCHEMA_VERSION,
                "exported_at": _now(),
                "projects": [dict(r) for r in conn.execute("SELECT * FROM projects").fetchall()],
                "project_documents": [dict(r) for r in conn.execute("SELECT * FROM project_documents").fetchall()],
                "chats": [dict(r) for r in conn.execute("SELECT * FROM chats").fetchall()],
                "messages": [dict(r) for r in conn.execute("SELECT * FROM messages").fetchall()],
                "memory_items": [dict(r) for r in conn.execute("SELECT * FROM memory_items").fetchall()],
            }
        target = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".mike-backup-", suffix=".tmp", dir=os.path.dirname(target))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return {
            "ok": True,
            "path": target,
            "counts": {k: len(payload[k]) for k in ("projects", "chats", "messages", "memory_items")},
        }

    def import_bundle(self, input_path: str, *, replace_existing: bool = False) -> dict:
        """Импортировать резервную копию рабочего пространства из JSON-файла."""
        with open(input_path, encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict) or payload.get("format") != "mike-workspace-backup":
            raise ValueError("Некорректный формат резервной копии Mike.")
        with self._lock, self._connect() as conn:
            if replace_existing:
                conn.executescript(
                    "DELETE FROM memory_items; DELETE FROM messages; DELETE FROM chats; "
                    "DELETE FROM project_documents; DELETE FROM projects;"
                )
            for p in payload.get("projects", []):
                conn.execute(
                    """INSERT OR IGNORE INTO projects
                       (id, name, description, folder_path, instructions, model_fast, model_default, model_deep, archived, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        p["id"], p["name"], p.get("description", ""), p.get("folder_path", ""),
                        p.get("instructions", ""), p.get("model_fast", ""), p.get("model_default", ""),
                        p.get("model_deep", ""), int(p.get("archived", 0)), p["created_at"], p["updated_at"],
                    ),
                )
            for d in payload.get("project_documents", []):
                conn.execute(
                    """INSERT OR IGNORE INTO project_documents
                       (id, project_id, path, title, content_preview, size_bytes, added_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (d["id"], d["project_id"], d.get("path", ""), d["title"], d.get("content_preview", ""), int(d.get("size_bytes", 0)), d["added_at"]),
                )
            for c in payload.get("chats", []):
                conn.execute(
                    """INSERT OR IGNORE INTO chats
                       (id, title, category, project_id, pinned, archived, model_override, mode, network_enabled, session_state, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        c["id"], c["title"], c.get("category", "normal"), c.get("project_id"),
                        int(c.get("pinned", 0)), int(c.get("archived", 0)), c.get("model_override", ""),
                        c.get("mode", "auto"), int(c.get("network_enabled", 1)), c.get("session_state", "{}"),
                        c["created_at"], c["updated_at"],
                    ),
                )
            for m in payload.get("messages", []):
                conn.execute(
                    """INSERT OR IGNORE INTO messages
                       (id, chat_id, parent_id, branch_id, role, content, attachments_json, model_used, stopped, created_at, edited_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        m["id"], m["chat_id"], m.get("parent_id"), m.get("branch_id", "main"),
                        m["role"], m["content"], m.get("attachments_json", "[]"), m.get("model_used", ""),
                        int(m.get("stopped", 0)), m["created_at"], m.get("edited_at"),
                    ),
                )
            for mem in payload.get("memory_items", []):
                conn.execute(
                    """INSERT OR IGNORE INTO memory_items
                       (id, scope, scope_id, content, norm_content, category, source, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        mem["id"], mem["scope"], mem.get("scope_id", ""), mem["content"],
                        mem.get("norm_content", _norm(mem["content"])), mem.get("category", "fact"),
                        mem.get("source", "user"), mem["created_at"], mem["updated_at"],
                    ),
                )
        return {
            "ok": True,
            "counts": {k: len(payload.get(k, [])) for k in ("projects", "chats", "messages", "memory_items")},
        }

    def get_usage_stats(self, *, days: int | None = None) -> dict:
        """Статистика сессий, сообщений, токенов и тепловая карта активности по дням."""
        import datetime

        now_ts = _now()
        cutoff = (now_ts - int(days) * 86400) if days else 0.0
        with self._connect() as conn:
            chat_rows = conn.execute(
                "SELECT id, created_at FROM chats WHERE created_at >= ?", (cutoff,)
            ).fetchall()
            msg_rows = conn.execute(
                "SELECT role, content, model_used, created_at FROM messages WHERE created_at >= ?", (cutoff,)
            ).fetchall()

        sessions = len(chat_rows)
        messages_count = len(msg_rows)
        total_tokens = 0
        day_counts = {}
        hour_counts = {}
        model_counts = {}

        for r in msg_rows:
            content = str(r["content"] or "")
            total_tokens += max(1, len(content) // 4) if content else 0
            ts = float(r["created_at"] or 0.0)
            if ts > 0:
                dt = datetime.datetime.fromtimestamp(ts)
                day_key = dt.strftime("%Y-%m-%d")
                day_counts[day_key] = day_counts.get(day_key, 0) + 1
                hour_counts[dt.hour] = hour_counts.get(dt.hour, 0) + 1
            mdl = str(r["model_used"] or "").strip()
            if mdl and mdl != "без ИИ":
                model_counts[mdl] = model_counts.get(mdl, 0) + 1

        active_days = len(day_counts)
        sorted_days = sorted(day_counts.keys())
        longest_streak = 0
        cur_run = 0
        prev_d = None
        for ds in sorted_days:
            d = datetime.date.fromisoformat(ds)
            if prev_d is not None and (d - prev_d).days == 1:
                cur_run += 1
            else:
                cur_run = 1
            longest_streak = max(longest_streak, cur_run)
            prev_d = d

        today = datetime.date.today()
        current_streak = 0
        probe = today
        if probe.isoformat() not in day_counts:
            probe = today - datetime.timedelta(days=1)
        while probe.isoformat() in day_counts:
            current_streak += 1
            probe -= datetime.timedelta(days=1)

        peak_hour = "—"
        if hour_counts:
            best_h = max(hour_counts.items(), key=lambda kv: kv[1])[0]
            peak_hour = f"{best_h:02d}:00"

        favorite_model = "—"
        if model_counts:
            favorite_model = max(model_counts.items(), key=lambda kv: kv[1])[0]

        # 26 недель (182 дня) для GitHub-style heatmap
        heatmap = []
        start_day = today - datetime.timedelta(days=181)
        for i in range(182):
            d = start_day + datetime.timedelta(days=i)
            key = d.isoformat()
            cnt = day_counts.get(key, 0)
            level = 0 if cnt == 0 else (1 if cnt <= 2 else (2 if cnt <= 6 else (3 if cnt <= 14 else 4)))
            heatmap.append({"date": key, "count": cnt, "level": level})

        models_breakdown = [
            {"model": k, "messages": v}
            for k, v in sorted(model_counts.items(), key=lambda kv: kv[1], reverse=True)
        ]

        return {
            "sessions": sessions,
            "messages": messages_count,
            "total_tokens": total_tokens,
            "active_days": active_days,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "peak_hour": peak_hour,
            "favorite_model": favorite_model,
            "models": models_breakdown,
            "heatmap": heatmap,
        }
