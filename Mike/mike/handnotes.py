"""Конспекты с планшета: рукописные тетради (PDF) из папки резервных копий в OneDrive → текст → база знаний.

Как работает:
- приложение на планшете (Noteshelf и т. п.) само сохраняет тетради в PDF в OneDrive, OneDrive переносит их на ПК;
- Mike раз в несколько минут смотрит в папку; изменился файл — перерисовывает страницы в картинки (локально,
  pypdfium2) и сравнивает «отпечатки»: распознаются ТОЛЬКО новые и изменённые страницы;
- страницу распознаёт подключённая модель Vision Ollama (почерк → Markdown, формулы — LaTeX, схемы — описанием), не больше N страниц в день;
- текст тетради — в mike\\конспекты\\<тетрадь>.md (можно читать и править), оттуда — в базу знаний.
Распознанные тексты страниц хранятся в cache\\handnotes — при сбое или лимите Mike продолжит с того же места.
"""
import datetime as dt
import hashlib
import json
import math
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "конспекты")
CACHE_DIR = os.path.join(HERE, "cache", "handnotes")
STATE_FILE = os.path.join(CACHE_DIR, "state.json")
SETTINGS_FILE = os.path.join(HERE, "handnotes.json")
FILE_TYPES = (".pdf", ".png", ".jpg", ".jpeg")
OCR_WIDTH = 1100        # ширина картинки для локальной Vision-модели: почерк читается, контекст ограничен
EMPTY = "ПУСТО"

PROMPT = ("Это страница рукописного конспекта пользователя.\n"
          "Перепиши ВЕСЬ рукописный текст дословно в Markdown: заголовки, списки, нумерацию, подчёркнутое — "
          "**жирным**; формулы — в LaTeX ($...$ или $$...$$); таблицы — таблицами Markdown; рисунки, схемы и графики — "
          "кратким описанием в [квадратных скобках]. Ничего не добавляй от себя и не исправляй смысл; неразборчивое "
          "слово — [неразборчиво]. Без вступлений и пояснений — только текст страницы. "
          f"Если на странице нет текста и рисунков — ответь одним словом {EMPTY}.")
SYSTEM = "Ты точно переписываешь рукописные конспекты в текст. Отвечай только текстом страницы."


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default
    if type(data) is not type(default):
        return default
    if "files" in default:
        files = data.get("files")
        count = data.get("count", 0)
        day = data.get("day", "")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            count = 0
        if not isinstance(day, str):
            day = ""
        clean_files = {}
        if isinstance(files, dict):
            for key, record in files.items():
                if not isinstance(key, str) or not isinstance(record, dict):
                    continue
                sig = record.get("sig", "")
                pages = record.get("pages", {})
                if not isinstance(sig, str) or not isinstance(pages, dict):
                    continue
                clean_pages = {str(k): v for k, v in pages.items()
                               if isinstance(k, str) and isinstance(v, str)}

                clean_record = {"sig": sig, "pages": clean_pages,
                                "incomplete": bool(record.get("incomplete", False))}
                book = record.get("book")
                page_count = record.get("n", 0)
                updated = record.get("updated", 0)
                if isinstance(book, str) and book.strip():
                    clean_record["book"] = book[:160]
                if type(page_count) is int and page_count >= 0:
                    clean_record["n"] = page_count
                if (isinstance(updated, (int, float)) and not isinstance(updated, bool)
                        and math.isfinite(updated) and updated >= 0):
                    clean_record["updated"] = updated
                clean_files[key] = clean_record
        return {"files": clean_files, "day": day, "count": count}
    if "folder" in default:
        folder = data.get("folder", "")
        return {"folder": folder if isinstance(folder, str) else ""}
    return data


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .") or "конспект"


# ---------- папка ----------
def folder() -> str:
    return _load(SETTINGS_FILE, {}).get("folder", "")


def set_folder(path: str):
    data = _load(SETTINGS_FILE, {})
    data["folder"] = os.path.normpath(path) if path else ""
    _save(SETTINGS_FILE, data)


def find_candidates() -> list:
    """Папки резервных копий приложений для заметок в OneDrive (Noteshelf, Goodnotes, «Конспекты»…)."""
    root = os.environ.get("OneDrive") or os.path.join(os.path.expanduser("~"), "OneDrive")
    found = []
    if not os.path.isdir(root):
        return found
    for base, dirs, _ in os.walk(root):
        depth = base[len(root):].count(os.sep)
        if depth >= 3:
            dirs[:] = []
            continue
        for d in dirs:
            if re.search(r"noteshelf|goodnotes|flexcil|squid|notein|конспект", d, re.I):
                found.append(os.path.join(base, d))
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("mike", "node_modules")]
    return found


# ---------- страницы ----------
def _pages(path: str):
    """Картинки страниц: (номер, PIL.Image). PDF — через pypdfium2, картинка — одна страница."""
    from PIL import Image
    if path.lower().endswith(".pdf"):
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        try:
            for i in range(len(pdf)):
                page = pdf[i]
                width = page.get_width() or 595
                img = page.render(scale=OCR_WIDTH / width).to_pil()
                yield i + 1, img.convert("RGB")
        finally:
            pdf.close()
    else:
        with Image.open(path) as img:
            im = img.convert("RGB")
            if im.width > OCR_WIDTH:
                im = im.resize((OCR_WIDTH, round(im.height * OCR_WIDTH / im.width)))
            yield 1, im


def fingerprint(img) -> str:
    """Отпечаток страницы: уменьшенная серая копия — мелкий шум рендера не считается изменением."""
    small = img.convert("L").resize((96, round(96 * img.height / max(img.width, 1))))
    return hashlib.md5(small.tobytes()).hexdigest()


# ---------- служба ----------
class Service:
    def __init__(self, ocr, notify=None, log=print, max_per_day=40):
        """ocr(путь_к_картинке, папка) -> текст; notify(текст) — сообщить о новых страницах."""
        self.ocr, self.notify, self.log = ocr, notify, log
        self.max_per_day = max_per_day
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._lifecycle_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._stop_event.set()
        self._thread = None
        self.last_scan, self.error, self.pending = 0.0, "", 0
        self.paused_until = 0.0

    def start(self, every: float = 180, delay: float = 40):
        """Запустить один цикл сканирования; повторный вызов не создаёт второй поток."""
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return not self._stop_event.is_set()
            stop_event, wake_event = threading.Event(), threading.Event()
            self._stop_event, self._wake = stop_event, wake_event
            thread = threading.Thread(
                target=self._loop,
                args=(max(0.1, float(every)), max(0.0, float(delay)), stop_event, wake_event),
                name="Mike-handnotes-scan", daemon=True)
            self._thread = thread
            try:
                thread.start()
            except Exception:
                stop_event.set()
                self._thread = None
                raise
            return True

    def stop(self, timeout=5.0):
        """Остановить сканирование и дождаться текущей страницы в пределах тайм-аута."""
        with self._lifecycle_lock:
            stop_event, wake_event, thread = self._stop_event, self._wake, self._thread
            stop_event.set()
            wake_event.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, float(timeout)))
        stopped = thread is None or not thread.is_alive()
        if stopped:
            with self._lifecycle_lock:
                if self._thread is thread:
                    self._thread = None
        return stopped

    def scan_soon(self):
        self.paused_until = 0
        with self._lifecycle_lock:
            wake_event = self._wake
        wake_event.set()

    def _loop(self, every, delay, stop_event, wake_event):
        if stop_event.wait(delay):
            return
        while not stop_event.is_set():
            wake_event.clear()
            if stop_event.is_set():
                break
            try:
                if not folder():   # папка не выбрана — пробуем найти сами (одна подходящая — берём)
                    cands = find_candidates()
                    if len(cands) == 1:
                        set_folder(cands[0])
                        self.log(f"конспекты: нашёл папку {cands[0]}")
                if folder() and time.time() >= self.paused_until:
                    self.scan()
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"[:200]
                self.log("конспекты:", self.error)
            if stop_event.wait(0):
                break
            wake_event.wait(every)

    # --- основное: найти изменённые страницы и распознать ---
    def scan(self) -> dict:
        with self._lock:
            return self._scan()

    def _scan(self) -> dict:
        root = folder()
        if not root or not os.path.isdir(root):
            self.error = "папка конспектов не найдена" if root else ""
            return {"done": 0}
        state = _load(STATE_FILE, {"files": {}, "day": "", "count": 0})
        today = dt.date.today().isoformat()
        if state.get("day") != today:
            state["day"], state["count"] = today, 0
        done, pending, changed_books = 0, 0, []
        files = []
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            files += [os.path.join(base, n) for n in names if n.lower().endswith(FILE_TYPES)]
        for path in sorted(files):
            key = os.path.relpath(path, root)
            st = os.stat(path)
            rec = state["files"].get(key, {})
            sig = f"{int(st.st_mtime)}:{st.st_size}"
            if rec.get("sig") == sig and not rec.get("incomplete"):
                continue
            book = os.path.splitext(os.path.basename(path))[0]
            page_dir = os.path.join(CACHE_DIR, hashlib.md5(key.encode("utf-8")).hexdigest()[:12])
            os.makedirs(page_dir, exist_ok=True)
            hashes = dict(rec.get("pages", {}))
            n_pages, incomplete, book_done, stopped = 0, False, 0, False
            for num, img in _pages(path):
                n_pages = num
                fp = fingerprint(img)
                txt_path = os.path.join(page_dir, f"p{num:03d}.md")
                if hashes.get(str(num)) == fp and os.path.exists(txt_path):
                    continue
                if state["count"] >= self.max_per_day:
                    incomplete = True
                    pending += 1
                    continue
                img_name = f"p{num:03d}.jpg"
                img.save(os.path.join(page_dir, img_name), quality=88)
                try:
                    text = self.ocr(os.path.join(page_dir, img_name), page_dir).strip()
                except Exception as e:     # модель недоступна или произошёл сбой — повторим позже с этой же страницы
                    self.error = str(e)[:200]
                    self.paused_until = time.time() + 1800
                    incomplete, stopped = True, True
                    pending += 1
                    break
                finally:
                    try:
                        os.remove(os.path.join(page_dir, img_name))
                    except OSError:
                        pass
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write("" if text.strip().upper() == EMPTY else text)
                hashes[str(num)] = fp
                state["count"] += 1
                done += 1
                book_done += 1
            if stopped:     # остановились посреди тетради — остальные страницы не трогаем
                n_pages = max(n_pages, rec.get("n", 0))
            else:           # страниц стало меньше — лишние убираем
                for k in [k for k in hashes if int(k) > n_pages]:
                    hashes.pop(k, None)
            state["files"][key] = {"sig": sig, "pages": hashes, "book": book, "dir": page_dir, "n": n_pages,
                                   "incomplete": incomplete, "updated": time.time() if book_done else rec.get("updated", 0)}
            _save(STATE_FILE, state)
            self._write_book(book, page_dir, n_pages)
            if book_done:
                changed_books.append((book, book_done))
            if self.paused_until > time.time():
                break
        self.last_scan, self.pending = time.time(), pending
        if done:
            self.error = ""
        if changed_books and self.notify:
            parts = ", ".join(f"«{b}» — {n} стр." for b, n in changed_books)
            self.notify(f"Распознал конспекты: {parts}" + (f" Ещё {pending} стр. — завтра (лимит в день)." if pending else ""))
        return {"done": done, "pending": pending, "books": changed_books}

    @staticmethod
    def _write_book(book: str, page_dir: str, n_pages: int):
        parts = [f"# {book}\n"]
        for num in range(1, n_pages + 1):
            p = os.path.join(page_dir, f"p{num:03d}.md")
            try:
                with open(p, encoding="utf-8") as f:
                    text = f.read().strip()
            except OSError:
                text = "_(ещё не распознана)_"
            if text:
                parts.append(f"## Страница {num}\n\n{text}\n")
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, safe_name(book) + ".md"), "w", encoding="utf-8") as f:
            f.write("\n".join(parts))

    # --- для окна и команд ---
    def books(self) -> list:
        state = _load(STATE_FILE, {"files": {}})
        out = []
        for key, rec in state.get("files", {}).items():
            out.append({"name": rec.get("book", key), "pages": rec.get("n", 0), "incomplete": rec.get("incomplete", False),
                        "updated": rec.get("updated", 0),
                        "file": os.path.join(OUT_DIR, safe_name(rec.get("book", key)) + ".md")})
        return sorted(out, key=lambda b: -b["updated"])

    def status(self) -> dict:
        state = _load(STATE_FILE, {"day": "", "count": 0})
        today = state.get("count", 0) if state.get("day") == dt.date.today().isoformat() else 0
        return {"folder": folder(), "books": self.books()[:20], "today": today, "cap": self.max_per_day,
                "pending": self.pending, "error": self.error, "last_scan": self.last_scan,
                "candidates": [] if folder() else find_candidates()}

    def book_text(self, name: str) -> tuple:
        """(название, текст) тетради по названию (неточное — тоже)."""
        import difflib
        books = self.books()
        names = [b["name"] for b in books]
        n = (name or "").strip().lower()
        pick = next((x for x in names if x.lower() == n), None) or \
            next((x for x in names if n and (n in x.lower() or x.lower()[:5] == n[:5])), None)
        if not pick:
            close = difflib.get_close_matches(n, [x.lower() for x in names], n=1, cutoff=0.5)
            pick = next((x for x in names if close and x.lower() == close[0]), None)
        if not pick:
            return "", ""
        b = next(b for b in books if b["name"] == pick)
        try:
            with open(b["file"], encoding="utf-8") as f:
                return pick, f.read()
        except OSError:
            return pick, ""
