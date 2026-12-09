"""База знаний Mike — локальная векторная база: поиск по смыслу во всём, что Mike о вас знает.

Что в ней: долгая память («запомни, что…»), заметки, история разговоров, записи «добавь в базу…»
(файл knowledge.md), дневники проектов «Кода» (LESSONS.md) и ваши папки с документами (.md .txt .pdf .docx).

Как устроена:
- смысл текста — вектор из локальной модели paraphrase-multilingual-MiniLM-L12-v2 (fastembed/ONNX, ~220 МБ,
  русский язык; поиск выполняется локально, без обращения к внешнему ИИ);
- хранилище — SQLite: векторы в sqlite-vec, плюс полнотекстовый индекс FTS5 для имён и редких слов;
  поиск гибридный (оба списка сливаются по RRF);
- индекс — производные данные (%LOCALAPPDATA%\\Mike\\knowledge.db): его можно удалить, Mike построит заново.
  Исходники остаются в папке mike и в ваших папках.
"""
import datetime as dt
import hashlib
import math
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import config

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(HERE, "cache"), "Mike")
DB_FILE = os.path.join(DATA_DIR, "knowledge.db")
MODELS_DIR = os.path.join(DATA_DIR, "models")
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIM = 384
KB_NOTES_FILE = os.path.join(HERE, "knowledge.md")          # записи «добавь в базу…» (человекочитаемо)
FOLDERS_FILE = os.path.join(HERE, "knowledge_folders.json")  # ваши папки с документами

FILE_TYPES = (".md", ".txt", ".pdf", ".docx")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "cache"}
MAX_FILE_MB = 15
CHUNK, OVERLAP = 900, 150

SOURCE_RU = {"memory": "память", "notes": "заметка", "history": "разговор", "kb": "база", "diary": "дневник",
             "handnotes": "конспект",
             "files": "файл", "project": "проект"}


# ---------- текст → куски ----------
def chunk_text(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list:
    """Split text by sentence/paragraph while guaranteeing each chunk <= size."""
    if (isinstance(size, bool) or not isinstance(size, int) or size < 1 or
            isinstance(overlap, bool) or not isinstance(overlap, int) or overlap < 0 or overlap >= size):
        raise ValueError("size должен быть положительным, overlap — от 0 до size-1.")
    text = re.sub(r"[ \t]+", " ", text.replace("\r", "")).strip()
    if len(text) <= size:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?…])\s+|\n{2,}", text)
    chunks, current = [], ""

    def split_long(part):
        pieces = []
        while len(part) > size:
            cut = part.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            pieces.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            pieces.append(part)
        return pieces

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        for piece in split_long(sentence):
            if current and len(current) + len(piece) + 1 > size:
                chunks.append(current)
                tail = current[-overlap:].strip() if overlap else ""
                if tail:
                    tail = tail.split(" ", 1)[-1]
                current = (tail + " " + piece).strip() if tail and len(tail) + len(piece) + 1 <= size else piece
            else:
                current = (current + " " + piece).strip()
    if current:
        chunks.append(current)
    return chunks



def read_file(path: str) -> str:
    """Прочитать текстовый документ, не индексируя файлы с секретами."""
    if not _safe_kb_file(path):
        return ""  # при недоступности фильтра безопаснее не индексировать файл
    ext = os.path.splitext(path)[1].lower()
    text = ""
    if ext in (".md", ".txt"):
        for enc in ("utf-8", "cp1251"):
            try:
                with open(path, encoding=enc) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue
        else:
            return ""
    elif ext == ".pdf":
        from pypdf import PdfReader
        text = "\n\n".join((page.extract_text() or "") for page in PdfReader(path).pages)
    elif ext == ".docx":
        import docx
        text = "\n\n".join(p.text for p in docx.Document(path).paragraphs)
    return _safe_kb_text(text)


def _safe_kb_file(path: str) -> bool:
    """Фильтр имени/пути перед включением файла в базу знаний."""
    try:
        import local_code
        return not local_code.is_sensitive_path(path)
    except Exception:
        return False



def _safe_kb_text(text: str) -> str:
    """Очистить любой текст до сохранения в векторный и полнотекстовый индекс."""
    try:
        import local_code
        return local_code._redact_sensitive_lines(str(text or ""))
    except Exception:
        return ""


def _h(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# ---------- модель эмбеддингов ----------
IDLE_UNLOAD = 600   # модель смысла (~500 МБ) выгружается после 10 минут без поиска и индексации


class Embedder:
    """Ленивая модель: грузится при поиске или индексации (~1,7 с) и выгружается после IDLE_UNLOAD простоя.
    warm() — загрузить заранее в фоне (Mike зовёт её, когда вы начинаете говорить), чтобы не ждать."""

    def __init__(self):
        self._m = None
        self._lock = threading.Lock()
        self.last_used = 0.0
        self._watch_stop = threading.Event()
        self._watch_thread = None
        self._warm_thread = None
        self._closed = False

    def _model(self):
        with self._lock:
            if self._closed:
                raise RuntimeError("Модель базы знаний уже закрыта.")
            self.last_used = time.time()
            if self._m is None:
                os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                from fastembed import TextEmbedding
                os.makedirs(MODELS_DIR, exist_ok=True)
                try:   # уже скачана — без обращения к интернету
                    model = TextEmbedding(MODEL, cache_dir=MODELS_DIR, threads=2, local_files_only=True)
                except Exception:
                    if self._closed:
                        raise RuntimeError("Загрузка модели отменена: Embedder закрывается.")
                    model = TextEmbedding(MODEL, cache_dir=MODELS_DIR, threads=2)
                if self._closed:
                    raise RuntimeError("Загрузка модели отменена: Embedder закрывается.")
                self._m = model
            self._start_idle_watcher()
            return self._m

    def _start_idle_watcher(self):
        """Запустить выгрузку модели в фоне; отказ watcher не должен ломать поиск."""
        if self._closed:
            return False
        if self._watch_thread is not None and self._watch_thread.is_alive():
            return True
        self._watch_stop.clear()
        watcher = threading.Thread(
            target=self._watch, args=(self._watch_stop,), name="Mike-KB-embedder-watch", daemon=True)
        self._watch_thread = watcher
        try:
            watcher.start()
        except Exception as exc:
            self._watch_thread = None
            self._watch_stop.set()
            print(f"база знаний: не удалось запустить контроль простоя ({type(exc).__name__})")
            return False
        return True

    def _watch(self, stop_event):
        import gc
        while not stop_event.wait(60):
            with self._lock:
                if self._closed:
                    return
                if self._m is not None and time.time() - self.last_used > IDLE_UNLOAD:
                    self._m = None
                    gc.collect()

    def _warm_load(self):
        try:
            self._model()
        except Exception as exc:
            if not self._closed:
                print(f"база знаний: предварительная загрузка не удалась ({type(exc).__name__})")

    @property
    def loaded(self) -> bool:
        with self._lock:
            return self._m is not None

    def warm(self):
        with self._lock:
            if self._closed:
                return False
            if self._m is not None:
                self.last_used = time.time()
                return True
            if self._warm_thread is not None and self._warm_thread.is_alive():
                return True
            worker = threading.Thread(
                target=self._warm_load, name="Mike-KB-embedder-warm", daemon=True)
            self._warm_thread = worker
            try:
                worker.start()
            except Exception as exc:
                self._warm_thread = None
                print(f"база знаний: не удалось запустить предварительную загрузку ({type(exc).__name__})")
                return False
            return True

    def close(self, timeout=0.5):
        """Остановить watcher и не допустить публикации модели после закрытия."""
        self._closed = True
        self._watch_stop.set()
        threads = (self._warm_thread, self._watch_thread)
        for thread in threads:
            if thread and thread is not threading.current_thread():
                thread.join(timeout=max(0.0, float(timeout)))
        if self._lock.acquire(timeout=max(0.0, float(timeout))):
            try:
                self._m = None
            finally:
                self._lock.release()

    def __call__(self, texts: list, query: bool = False) -> np.ndarray:
        m = self._model()
        # пачки по 8: меньше пиковая память onnxruntime, на скорости почти не сказывается
        vecs = np.array(list(m.query_embed(texts) if query else m.embed(texts, batch_size=8)), dtype=np.float32)
        self.last_used = time.time()
        return vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9)


# ---------- база ----------
class KB:
    def __init__(self, path: str = DB_FILE, embed=None, dim: int = DIM):
        if isinstance(dim, bool) or not isinstance(dim, int) or dim < 1 or dim > 4096:
            raise ValueError("Размер эмбеддинга должен быть целым числом от 1 до 4096.")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        import sqlite_vec
        self.embed = embed or Embedder()
        self.dim = dim
        self.lock = threading.RLock()
        self._closed = False
        self.db = sqlite3.connect(path, check_same_thread=False)
        try:
            self.db.enable_load_extension(True)
            try:
                sqlite_vec.load(self.db)
            finally:
                self.db.enable_load_extension(False)
            self.db.executescript(f"""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS docs(source TEXT, ref TEXT, hash TEXT, title TEXT, ts REAL,
                                                PRIMARY KEY(source, ref));
                CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, source TEXT, ref TEXT, chunk INTEGER,
                                                 text TEXT, title TEXT, ts REAL);
                CREATE INDEX IF NOT EXISTS items_doc ON items(source, ref);
                CREATE VIRTUAL TABLE IF NOT EXISTS vec USING vec0(embedding float[{dim}]);
                CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(text, tokenize='unicode61 remove_diacritics 2');
            """)
            self.db.commit()
        except Exception:
            self.db.close()
            closer = getattr(self.embed, "close", None)
            if callable(closer):
                closer()
            raise

    def close(self):
        """Закрыть SQLite и связанные с ним фоновые ресурсы один раз."""
        with self.lock:
            if self._closed:
                return
            self._closed = True
            self.db.close()
        closer = getattr(self.embed, "close", None)
        if callable(closer):
            closer()

    # --- запись ---
    def _delete_doc(self, source: str, ref: str):
        ids = [r[0] for r in self.db.execute("SELECT id FROM items WHERE source=? AND ref=?", (source, ref))]
        for i in ids:
            self.db.execute("DELETE FROM vec WHERE rowid=?", (i,))
            self.db.execute("DELETE FROM fts WHERE rowid=?", (i,))
        self.db.execute("DELETE FROM items WHERE source=? AND ref=?", (source, ref))
        self.db.execute("DELETE FROM docs WHERE source=? AND ref=?", (source, ref))

    def _put_doc(self, source: str, ref: str, hsh: str, title: str, ts: float, chunks: list, vecs):
        self._delete_doc(source, ref)
        for n, (text, v) in enumerate(zip(chunks, vecs)):
            cur = self.db.execute("INSERT INTO items(source, ref, chunk, text, title, ts) VALUES(?,?,?,?,?,?)",
                                  (source, ref, n, text, title, ts))
            self.db.execute("INSERT INTO vec(rowid, embedding) VALUES(?, ?)", (cur.lastrowid, v.astype(np.float32).tobytes()))
            self.db.execute("INSERT INTO fts(rowid, text) VALUES(?, ?)", (cur.lastrowid, text))
        self.db.execute("INSERT INTO docs(source, ref, hash, title, ts) VALUES(?,?,?,?,?)", (source, ref, hsh, title, ts))

    def sync_source(self, source: str, docs: list, complete: bool = True) -> int:
        """docs: [(ref, hash, title, ts, loader)], loader() → список кусков текста.
        Меняется только то, что изменилось; complete=True — удалить документы, которых больше нет."""
        changed = 0
        with self.lock:
            known = dict(self.db.execute("SELECT ref, hash FROM docs WHERE source=?", (source,)).fetchall())
        seen = set()
        for ref, hsh, title, ts, loader in docs:
            seen.add(ref)
            if known.get(ref) == hsh:
                continue
            # чтение файла и векторы — без блокировки: поиск в это время работает
            try:
                chunks = [c for c in loader() if c.strip()]
                vecs = self.embed(chunks) if chunks else []
                if len(vecs) != len(chunks):
                    raise ValueError("embedding count does not match chunk count")
            except Exception as e:
                # Не фиксируем хеш: при следующей синхронизации источник будет повторен.
                print(f"база знаний: не прочитал {title}: {type(e).__name__}")
                continue
            # Замена документа атомарна: при ошибке старый индекс и хеш сохраняются.
            with self.lock:
                try:
                    self.db.execute("BEGIN")
                    self._put_doc(source, ref, hsh, title, ts, chunks, vecs)
                    self.db.commit()
                except Exception as e:
                    self.db.rollback()
                    print(f"база знаний: не сохранил {title}: {type(e).__name__}")
                    continue
            changed += 1
        if complete:
            with self.lock:
                for ref in set(known) - seen:
                    self._delete_doc(source, ref)
                    changed += 1
                self.db.commit()
        return changed

    # --- поиск ---
    def search(self, query: str, k: int = 5, sources=None, min_score: float = 0.0) -> list:
        """Гибридный поиск: по смыслу (векторы) + по словам (FTS5), слияние RRF.
        score — косинусная близость (0…1) для найденного по смыслу, иначе 0."""
        query = (query or "").strip()
        if not query:
            return []
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            return []
        k = min(k, 100)
        try:
            min_score = float(min_score)
            if not math.isfinite(min_score):
                min_score = 0.0
        except (TypeError, ValueError, OverflowError):
            min_score = 0.0
        min_score = max(0.0, min(1.0, min_score))
        qv = self.embed([query], query=True)[0]
        with self.lock:
            n_items = self.db.execute("SELECT count(*) FROM items").fetchone()[0]
            if not n_items:
                return []
            pool = min(max(k * 6, 30), n_items)
            vec_hits = self.db.execute("SELECT rowid, distance FROM vec WHERE embedding MATCH ? AND k = ?",
                                       (qv.astype(np.float32).tobytes(), pool)).fetchall()
            words = [w for w in re.findall(r"\w+", query.lower()) if len(w) >= 3][:12]
            fts_hits = []
            if words:
                # грубая «основа» слова: «микрофона» найдёт «микрофон», «микрофоны»
                q = " OR ".join(f'"{w[:max(4, len(w) - 2)]}"*' for w in words)
                try:
                    fts_hits = self.db.execute("SELECT rowid FROM fts WHERE fts MATCH ? ORDER BY rank LIMIT ?",
                                               (q, pool)).fetchall()
                except sqlite3.OperationalError:
                    fts_hits = []
            scores, cos = {}, {}
            fts_ids = {r[0] for r in fts_hits}
            for rank, (rid, dist) in enumerate(vec_hits):
                scores[rid] = scores.get(rid, 0) + 1 / (60 + rank)
                cos[rid] = max(0.0, 1 - float(dist) ** 2 / 2)       # векторы нормированы: L2 → косинус
            for rank, (rid,) in enumerate(fts_hits):
                scores[rid] = scores.get(rid, 0) + 1 / (60 + rank)
            out = []
            for rid in sorted(scores, key=scores.get, reverse=True):
                row = self.db.execute("SELECT source, ref, chunk, text, title, ts FROM items WHERE id=?", (rid,)).fetchone()
                if not row or (sources and row[0] not in sources):
                    continue
                score = cos.get(rid, 0.0)
                keyword = rid in fts_ids
                if score < min_score and not (keyword and score >= min_score * 0.75):
                    continue
                out.append({"source": row[0], "ref": row[1], "chunk": row[2], "text": row[3], "title": row[4],
                            "ts": row[5], "score": round(score, 3), "keyword": keyword})
                if len(out) >= k:
                    break
            return out

    def stats(self) -> dict:
        with self.lock:
            by = dict(self.db.execute("SELECT source, count(*) FROM items GROUP BY source").fetchall())
            docs = dict(self.db.execute("SELECT source, count(*) FROM docs GROUP BY source").fetchall())
        return {"items": sum(by.values()), "by_source": by, "docs": docs}


# ---------- источники Mike ----------
def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def _is_link_or_junction(path: str) -> bool:
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _has_link_component(path: str) -> bool:
    """Reject configured roots reached through symlinks/junctions, not just linked roots."""
    absolute = os.path.abspath(path)
    drive, tail = os.path.splitdrive(absolute)
    current = drive + os.sep
    for part in tail.strip(os.sep).split(os.sep):
        if not part:
            continue
        current = os.path.join(current, part)
        if os.path.lexists(current) and _is_link_or_junction(current):
            return True
    return False


def load_folders_config(path: str = None):
    """Return configured roots, or None when the config cannot be trusted.

    An empty list is a valid, explicit configuration. None means that a full
    file-source sync must be skipped so an unreadable config cannot erase the
    existing search index.
    """
    target = FOLDERS_FILE if path is None else path
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, list):
        return None
    return [p for p in data if isinstance(p, str) and os.path.isdir(p) and
            not _has_link_component(p)]


def folders() -> list:
    # Preserve the existing UI-facing list contract; sync uses the tri-state
    # loader below to distinguish an empty config from an unavailable one.
    return load_folders_config() or []


def set_folders(paths: list):
    uniq = []
    for p in paths if isinstance(paths, (list, tuple)) else []:
        if not isinstance(p, (str, os.PathLike)):
            continue
        p = os.path.normpath(os.fspath(p))
        if (os.path.isdir(p) and not _has_link_component(p) and
                os.path.normcase(p) not in [os.path.normcase(x) for x in uniq]):
            uniq.append(p)
    fd = None
    temporary = None
    try:
        parent = os.path.dirname(os.path.abspath(FOLDERS_FILE))
        fd, temporary = tempfile.mkstemp(prefix=".knowledge-folders-", suffix=".tmp", dir=parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            fd = None
            json.dump(uniq, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, FOLDERS_FILE)
        temporary = None
    finally:
        if fd is not None:
            os.close(fd)
        if temporary is not None:
            try:
                os.remove(temporary)
            except OSError:
                pass
    return uniq


def add_entry(text: str) -> str:
    """«Добавь в базу: …» — строка в knowledge.md (её Mike проиндексирует)."""
    text = " ".join(text.split())
    text = " ".join(_safe_kb_text(text).split())
    if not text:
        return ""
    with open(KB_NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%d.%m.%Y %H:%M} — {text}\n")
    return text


def _lines_docs(path: str) -> list:
    """Файл со строками «- …»: каждую запись очищаем до индексации."""
    try:
        with open(path, encoding="utf-8") as f:
            raw_lines = [ln.strip()[2:].strip() for ln in f if ln.startswith("- ")]
    except OSError:
        return []
    docs = []
    for line in raw_lines:
        safe = _safe_kb_text(line).strip()
        if safe:
            docs.append((_h(safe), _h(safe), safe[:60], time.time(), (lambda t=safe: [t])))
    return docs


def memory_docs(memory_file: str) -> list:
    facts = _load_json(memory_file, [])
    docs = []
    for fact in facts:
        if not isinstance(fact, str) or not fact.strip():
            continue
        safe = _safe_kb_text(fact).strip()
        if safe:
            docs.append((_h(safe), _h(safe), safe[:60], time.time(), (lambda t=safe: [t])))
    return docs


def history_docs(history_file: str) -> list:
    """Пары «вопрос — ответ» из истории окна с очисткой до индексации."""
    hist = _load_json(history_file, [])
    docs = []
    for i, message in enumerate(hist):
        if not isinstance(message, dict) or message.get("role") != "user" or i + 1 >= len(hist):
            continue
        answer = hist[i + 1]
        if not isinstance(answer, dict) or answer.get("role") != "mike":
            continue
        q = str(message.get("text", "")).strip()
        a = str(answer.get("text", "")).strip()
        if not q or not a or answer.get("model") in ("лимит", "напоминание", "без ИИ"):
            continue
        q_safe, a_safe = _safe_kb_text(q).strip(), _safe_kb_text(a).strip()
        if not q_safe or not a_safe:
            continue
        ts = _msg_time(message)
        when = dt.datetime.fromtimestamp(ts).strftime("%d.%m.%Y") if ts else ""
        body = f"Вопрос: {q_safe}\nОтвет: {a_safe}"
        docs.append((f"{message.get('time', '')}|{_h(q_safe)}", _h(body),
                     (when + " " + q_safe)[:80].strip(), ts,
                     (lambda b=body: chunk_text(b, 1200, 0)[:3])))
    return docs




def _msg_time(m: dict) -> float:
    """Время сообщения: поле ts (новые записи) или «ДД.ММ ЧЧ:ММ» без года (старые) — год подбираем."""
    if isinstance(m.get("ts"), (int, float)):
        return float(m["ts"])
    try:
        now = dt.datetime.now()
        t = dt.datetime.strptime(f"{m.get('time', '')} {now.year}", "%d.%m %H:%M %Y")
        if t > now + dt.timedelta(days=1):
            t = t.replace(year=now.year - 1)
        return t.timestamp()
    except ValueError:
        return 0.0


def _file_fingerprint(path: str) -> str:
    """Content-based fingerprint: same-size edits with preserved timestamps must reindex."""
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_docs(paths: list, source: str = "files") -> list:
    """Файлы ваших папок: переиндексация только при изменении содержимого."""
    docs = []
    for root_dir in paths:
        if _is_link_or_junction(root_dir):
            continue
        if os.path.isfile(root_dir):
            candidates = [root_dir] if root_dir.lower().endswith(FILE_TYPES) and _safe_kb_file(root_dir) else []
        else:
            candidates = []
            for root, dirs, files in os.walk(root_dir, followlinks=False):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".") and
                           not _is_link_or_junction(os.path.join(root, d))]
                candidates += [os.path.join(root, f) for f in files if f.lower().endswith(FILE_TYPES) and
                               not _is_link_or_junction(os.path.join(root, f)) and
                               _safe_kb_file(os.path.join(root, f))]
        for p in candidates:
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_size > MAX_FILE_MB * 1024 * 1024:
                continue
            try:
                fingerprint = _file_fingerprint(p)
            except OSError:
                continue
            docs.append((os.path.normcase(os.path.abspath(p)), f"redacted-v3:{fingerprint}",
                         os.path.basename(p), st.st_mtime, (lambda path=p: chunk_text(read_file(path)))))
    return docs


# ---------- служба: фоновая индексация + ответы Mike ----------
_ACTIVE_KB = None


class Service:
    def __init__(self, memory_file: str, notes_file: str, history_file: str, project_dirs=lambda: [],
                 diary_file: str = "", handnotes_dir: str = ""):
        self.memory_file, self.notes_file, self.history_file = memory_file, notes_file, history_file
        self.diary_file, self.handnotes_dir = diary_file, handnotes_dir
        self.project_dirs = project_dirs
        self.kb = None
        self.ready = threading.Event()
        self._wake = threading.Event()
        self._full = True
        self.error = ""
        self.last_sync = 0.0
        self.last_full = 0.0
        self._lifecycle_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._stop_event.set()
        self._thread = None

    def start(self, delay: float = 20, every: float = 120, full_every: float = 600):
        """Запустить один цикл индексации; повторный вызов не создаёт второй поток."""
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return not self._stop_event.is_set()
            stop_event, wake_event = threading.Event(), threading.Event()
            self._stop_event, self._wake = stop_event, wake_event
            thread = threading.Thread(
                target=self._loop,
                args=(max(0.0, float(delay)), max(0.1, float(every)),
                      max(0.1, float(full_every)), stop_event, wake_event),
                name="Mike-KB-index", daemon=True)
            self._thread = thread
            try:
                thread.start()
            except Exception:
                stop_event.set()
                self._thread = None
                raise
            return True

    def stop(self, timeout=5.0):
        """Остановить индексатор; SQLite закрывается только после завершения его потока."""
        with self._lifecycle_lock:
            stop_event, wake_event, thread = self._stop_event, self._wake, self._thread
            stop_event.set()
            wake_event.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, float(timeout)))
        stopped = thread is None or not thread.is_alive()
        if not stopped:
            return False
        with self._lifecycle_lock:
            if self._thread is thread:
                self._thread = None
            kb, self.kb = self.kb, None
            self.ready.clear()
        if kb is not None:
            kb.close()
        return True

    def warm(self):
        """Заранее загрузить модель смысла (вы начали говорить — скоро может понадобиться поиск)."""
        kb = self.kb
        if kb is not None and hasattr(kb.embed, "warm"):
            kb.embed.warm()

    def sync_soon(self, full: bool = False, force: bool = False):
        global _ACTIVE_KB
        _ACTIVE_KB = self
        """Обновить индекс с debounce (по умолчанию не чаще раза в KB_SYNC_DEBOUNCE_SEC секунд при обычных ответах)."""
        now = time.monotonic()
        debounce = max(0.0, float(getattr(config, "KB_SYNC_DEBOUNCE_SEC", 90) or 0))
        with self._lifecycle_lock:
            last_req = getattr(self, "_last_sync_soon_ts", 0.0)
            if not full and not force and debounce > 0 and last_req > 0 and (now - last_req) < debounce:
                return False
            self._last_sync_soon_ts = now
            self._full = self._full or full
            wake_event = self._wake
        wake_event.set()
        return True

    def _loop(self, delay, every, full_every, stop_event, wake_event):
        if stop_event.wait(delay):   # не мешаем запуску Mike
            return
        while not stop_event.is_set():
            wake_event.clear()
            if stop_event.is_set():
                break
            try:
                if self.kb is None:
                    self.kb = KB()
                with self._lifecycle_lock:
                    full = self._full or time.time() - self.last_full > full_every
                    self._full = False
                self.sync(full=full)
                self.ready.set()
                self.error = ""
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                print("база знаний:", self.error)
            if stop_event.wait(0):
                break
            wake_event.wait(every)

    def sync(self, full: bool = True) -> int:
        t0 = time.time()
        kb = self.kb
        n = kb.sync_source("memory", memory_docs(self.memory_file))
        n += kb.sync_source("notes", _lines_docs(self.notes_file))
        n += kb.sync_source("kb", _lines_docs(KB_NOTES_FILE))
        if self.diary_file:
            n += kb.sync_source("diary", _lines_docs(self.diary_file))
        if self.handnotes_dir and os.path.isdir(self.handnotes_dir):   # распознанные конспекты (несколько .md)
            n += kb.sync_source("handnotes", file_docs([self.handnotes_dir], "handnotes"))
        _base = os.path.dirname(os.path.abspath(__file__))
        conspect_dirs = [d for d in (getattr(self, "recordings_vault_dir", None), os.path.join(_base, "conspects"), os.path.join(_base, "recordings_vault")) if d and os.path.isdir(d)]
        if conspect_dirs:
            n += kb.sync_source("conspects", file_docs(conspect_dirs, "conspects"))
        n += kb.sync_source("history", history_docs(self.history_file))
        if full:
            lessons = [os.path.join(p, "LESSONS.md") for p in self.project_dirs()
                       if os.path.exists(os.path.join(p, "LESSONS.md"))]
            n += kb.sync_source("project", file_docs(lessons, "project"))
            configured_folders = load_folders_config()
            if configured_folders is None:
                print("база знаний: синхронизация файлов пропущена — конфигурация папок недоступна или некорректна")
            else:
                n += kb.sync_source("files", file_docs(configured_folders))
            self.last_full = time.time()
        self.last_sync = time.time()
        if n:
            print(f"[база знаний] обновлено документов: {n} за {time.time() - t0:.1f} с · всего кусков: {kb.stats()['items']}")
        return n

    # --- для Mike ---
    def search(self, query: str, k: int = 5, sources=None, min_score: float = 0.0) -> list:
        if not self.ready.is_set() or self.kb is None:
            return []
        return self.kb.search(query, k=k, sources=sources, min_score=min_score)

    def context_for(self, question: str, limit_chars: int = 1400, min_score: float = 0.55,
                    skip_recent_sec: float = 2 * 3600) -> str:
        """Найденное в базе — подсказка к вопросу для локальной модели. Память не берём: она и так в системном промпте;
        свежий разговор тоже: он уже в контексте сессии."""
        hits = self.search(question, k=6, sources=("notes", "kb", "history", "files", "project", "diary", "handnotes", "conspects"),
                           min_score=min_score)
        now = time.time()
        lines, used = [], 0
        for h in hits:
            if h["source"] == "history" and h["ts"] and now - h["ts"] < skip_recent_sec:
                continue
            label = SOURCE_RU.get(h["source"], h["source"])
            if h["source"] in ("files", "project", "handnotes"):
                label += f" {h['title']}"
            elif h["source"] == "history" and h["ts"]:
                label += f" {dt.datetime.fromtimestamp(h['ts']):%d.%m.%Y}"
            text = " ".join(h["text"].split())
            room = limit_chars - used
            if room < 120:
                break
            text = text[:room - len(label) - 6]
            lines.append(f"- [{label}] {text}")
            used += len(lines[-1])
        if not lines:
            return ""
        return ("Из личной базы знаний пользователя (используй, только если относится к вопросу; не упоминай базу без повода):\n"
                + "\n".join(lines))

    def describe(self, hits: list) -> str:
        """Ответ на «найди в базе …»: коротко, для голоса."""
        if not hits:
            return "В базе знаний ничего похожего не нашёл."
        h = hits[0]
        what = SOURCE_RU.get(h["source"], h["source"])
        src = f"{what} «{h['title']}»" if h["source"] in ("files", "project", "handnotes") else what
        text = " ".join(h["text"].split())
        text = text[:260] + ("…" if len(text) > 260 else "")
        more = f" Ещё совпадений: {len(hits) - 1}, они в окне." if len(hits) > 1 else ""
        return f"Нашёл ({src}): {text}{more}"

    def stats(self) -> dict:
        if self.kb is None:
            return {"items": 0, "by_source": {}, "docs": {}, "ready": False, "error": self.error, "folders": folders()}
        return dict(self.kb.stats(), ready=self.ready.is_set(), error=self.error, folders=folders(),
                    last_sync=self.last_sync)
