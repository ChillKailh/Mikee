"""Локальный учебный тренажёр Mike: карточки интервального повторения (SM-2) и генерация вопросов из конспектов."""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import sqlite3
import threading
import time
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache", "mike_study_cards.db")


class StudyCardsStore:
    """Хранилище учебных карточек с алгоритмом интервального повторения SM-2."""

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
                CREATE TABLE IF NOT EXISTS cards (
                    id TEXT PRIMARY KEY,
                    deck TEXT NOT NULL DEFAULT 'Общее',
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    source_file TEXT DEFAULT '',
                    ease REAL NOT NULL DEFAULT 2.5,
                    interval_days INTEGER NOT NULL DEFAULT 0,
                    reps INTEGER NOT NULL DEFAULT 0,
                    due_date TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due_date);
                CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck);
                """
            )

    def add_card(self, question: str, answer: str, *, deck: str = "Общее", source_file: str = "") -> dict:
        q = str(question or "").strip()[:600]
        a = str(answer or "").strip()[:1500]
        if not q or not a:
            return {"ok": False, "error": "Нужны вопрос и ответ для карточки."}
        cid = uuid.uuid4().hex[:12]
        today = datetime.date.today().isoformat()
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cards (id, deck, question, answer, source_file, ease, interval_days, reps, due_date, created_at)
                VALUES (?, ?, ?, ?, ?, 2.5, 0, 0, ?, ?)
                """,
                (cid, str(deck or "Общее").strip()[:80], q, a, str(source_file or "").strip()[:260], today, now),
            )
        return {
            "ok": True,
            "card": {
                "id": cid,
                "deck": str(deck or "Общее").strip()[:80],
                "question": q,
                "answer": a,
                "source_file": str(source_file or "").strip()[:260],
                "ease": 2.5,
                "interval_days": 0,
                "reps": 0,
                "due_date": today,
            },
        }

    def list_cards(self, *, deck: str = "", due_only: bool = False, limit: int = 100) -> list:
        today = datetime.date.today().isoformat()
        clauses = []
        params = []
        if deck:
            clauses.append("deck = ?")
            params.append(str(deck).strip())
        if due_only:
            clauses.append("due_date <= ?")
            params.append(today)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(int(limit))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM cards{where} ORDER BY due_date ASC, created_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        today = datetime.date.today().isoformat()
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS c FROM cards").fetchone()["c"]
            due = conn.execute("SELECT COUNT(*) AS c FROM cards WHERE due_date <= ?", (today,)).fetchone()["c"]
            mastered = conn.execute("SELECT COUNT(*) AS c FROM cards WHERE reps >= 3").fetchone()["c"]
            decks = [
                {"deck": r["deck"], "count": r["c"]}
                for r in conn.execute("SELECT deck, COUNT(*) AS c FROM cards GROUP BY deck ORDER BY c DESC").fetchall()
            ]
        return {"total": total, "due": due, "mastered": mastered, "decks": decks}

    def review_card(self, card_id: str, quality: int) -> dict:
        """Обновить интервал карточки по SM-2 (quality: 1=Снова, 3=Трудно, 4=Хорошо, 5=Легко)."""
        cid = str(card_id or "").strip()
        q = max(0, min(5, int(quality)))
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM cards WHERE id = ?", (cid,)).fetchone()
            if not row:
                return {"ok": False, "error": "Карточка не найдена."}
            ease = float(row["ease"])
            interval = int(row["interval_days"])
            reps = int(row["reps"])

            if q < 3:
                reps = 0
                interval = 1
            else:
                if reps == 0:
                    interval = 1
                elif reps == 1:
                    interval = 6
                else:
                    interval = max(1, round(interval * ease))
                reps += 1

            ease = max(1.3, ease + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
            next_due = (datetime.date.today() + datetime.timedelta(days=interval)).isoformat()
            conn.execute(
                "UPDATE cards SET ease = ?, interval_days = ?, reps = ?, due_date = ? WHERE id = ?",
                (round(ease, 3), interval, reps, next_due, cid),
            )
        return {"ok": True, "id": cid, "interval_days": interval, "due_date": next_due, "reps": reps, "ease": round(ease, 3)}

    def delete_card(self, card_id: str) -> dict:
        cid = str(card_id or "").strip()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM cards WHERE id = ?", (cid,))
        return {"ok": cur.rowcount > 0, "deleted": cid}


def _heuristic_cards_from_text(text: str, *, max_cards: int = 8) -> list[dict]:
    """Детерминированное извлечение карточек из Markdown-конспекта (работает без LLM и офлайн)."""
    cards = []
    seen = set()
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    current_heading = ""

    for ln in lines:
        if ln.startswith("#"):
            current_heading = ln.lstrip("#").strip()
            continue
        clean = re.sub(r"^[-*•\d.)]+\s*", "", ln).strip()
        if len(clean) < 12:
            continue
        # Формат «Термин — определение» или «Термин: определение»
        m = re.match(r"^\*{0,2}([^—–:]{3,80}?)\*{0,2}\s*(?:—|–|:)\s+(.{10,})$", clean)
        if m:
            term = m.group(1).strip(" *`")
            defn = m.group(2).strip()
            key = term.lower()
            if key not in seen:
                seen.add(key)
                cards.append({"question": f"Что такое «{term}»?", "answer": defn})
        elif current_heading and len(clean) >= 24:
            q = f"Ключевой тезис по теме «{current_heading}»?"
            key = (q + clean[:25]).lower()
            if key not in seen:
                seen.add(key)
                cards.append({"question": q, "answer": clean})
        if len(cards) >= max_cards:
            break

    if not cards and lines:
        # Фолбэк: разбить на абзацы
        body = " ".join(ln for ln in lines if not ln.startswith("#"))[:600].strip()
        if body:
            cards.append({"question": f"Главная суть: {current_heading or 'конспект'}", "answer": body})
    return cards[:max_cards]


def generate_cards_from_text(
    text: str,
    *,
    deck: str = "Конспект",
    source_file: str = "",
    max_cards: int = 8,
    use_llm: bool = True,
    store: StudyCardsStore = None,
) -> dict:
    """Сгенерировать карточки из текста/конспекта (локальная Ollama при доступности, иначе эвристика) и сохранить."""
    raw = str(text or "").strip()
    if not raw:
        return {"ok": False, "error": "Пустой текст конспекта."}

    extracted = []
    if use_llm:
        try:
            import local_llm
            prompt = (
                f"Извлеки до {int(max_cards)} учебных карточек (вопрос-ответ) для подготовки к зачёту по этому конспекту.\n"
                "Верни строго JSON-массив объектов вида [{\"question\": \"...\", \"answer\": \"...\"}] без пояснений.\n\n"
                f"Конспект:\n{raw[:6000]}"
            )
            resp = local_llm.chat(prompt, "Ты преподаватель. Генерируешь чёткие учебные карточки строго в JSON.", timeout=25)
            m = re.search(r"\[.*\]", str(resp or ""), re.S)
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict) and item.get("question") and item.get("answer"):
                            extracted.append({"question": str(item["question"]), "answer": str(item["answer"])})
        except Exception:
            extracted = []

    if not extracted:
        extracted = _heuristic_cards_from_text(raw, max_cards=max_cards)

    st = store or get_study_cards_store()
    created = []
    for item in extracted[:max_cards]:
        res = st.add_card(item["question"], item["answer"], deck=deck, source_file=source_file)
        if res.get("ok"):
            created.append(res["card"])

    return {"ok": True, "created": len(created), "cards": created, "deck": deck}


def generate_cards_from_file(path: str, *, deck: str = "", max_cards: int = 8, use_llm: bool = True, store: StudyCardsStore = None) -> dict:
    p = str(path or "").strip()
    if not p or not os.path.isfile(p):
        return {"ok": False, "error": "Файл конспекта не найден."}
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError as exc:
        return {"ok": False, "error": f"Не удалось прочитать файл: {exc}"}
    deck_name = deck or os.path.splitext(os.path.basename(p))[0][:60]
    return generate_cards_from_text(content, deck=deck_name, source_file=p, max_cards=max_cards, use_llm=use_llm, store=store)


_STORE = None


def get_study_cards_store(db_path: str = None) -> StudyCardsStore:
    global _STORE
    if db_path:
        return StudyCardsStore(db_path=db_path)
    if _STORE is None:
        _STORE = StudyCardsStore()
    return _STORE
