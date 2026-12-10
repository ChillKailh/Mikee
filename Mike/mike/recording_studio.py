"""Студия длинных записей Mike: «Пары / Лекции» и «Мысли вслух».

- Хранит записи в отдельной папке recordings_vault/ максимум 3 дня (RECORDING_KEEP_DAYS = 3).
- Поддерживает Вариант Б: непрерывная запись (микрофон или микрофон + звук ПК) + быстрые метки «Новая пара».
- Очищает тишину и шум, расшифровывает локально, делает качественный разбор через deep-модель (qwen3.5:9b-q4_K_M).
- Предлагает найденные события в календарь (pending_events) без автоматического засорения.
- После подтверждённого сохранения извлечённого конспекта/заметки удаляет исходный WAV для экономии места.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import threading
import time
import uuid

import numpy as np

import calendar_store
import config
import local_llm

_HERE = os.path.dirname(os.path.abspath(__file__))
RECORDINGS_DIR = os.path.join(_HERE, "recordings_vault")
CONSPECTS_DIR = os.path.join(_HERE, "conspects")
DEFAULT_KEEP_DAYS = 3


def cleanup_expired_recordings(keep_days: int = DEFAULT_KEEP_DAYS, *, vault_dir: str = None) -> dict:
    """Удалить старые аудиозаписи старше keep_days (по умолчанию 3 дня) из отдельной папки."""
    folder = vault_dir or RECORDINGS_DIR
    if not os.path.isdir(folder):
        return {"ok": True, "removed": 0, "folder": folder}
    cutoff = time.time() - max(1, int(keep_days)) * 86400
    removed = 0
    for name in os.listdir(folder):
        full = os.path.join(folder, name)
        if not os.path.isfile(full):
            continue
        if not name.lower().endswith((".wav", ".json")):
            continue
        try:
            if os.path.getmtime(full) < cutoff:
                os.remove(full)
                removed += 1
        except Exception:
            pass
    return {"ok": True, "removed": removed, "folder": folder, "keep_days": int(keep_days)}


def trim_silence_chunks(audio: np.ndarray, sr: int = 16000, *, threshold: float = 0.012, min_keep_sec: float = 0.35) -> np.ndarray:
    """Вырезать длинную тишину и фоновый шум из моно-аудио перед расшифровкой."""
    if audio is None or len(audio) == 0:
        return np.zeros(0, dtype=np.float32)
    frame = max(1, int(sr * 0.25))
    kept = []
    pad = max(1, int(min_keep_sec / 0.25))
    active = []
    for i in range(0, len(audio), frame):
        seg = audio[i : i + frame]
        rms = float(np.sqrt(np.mean(seg.astype(np.float32) ** 2))) if len(seg) else 0.0
        active.append(rms >= threshold)
    # Небольшое сглаживание, чтобы не резать окончания слов
    n = len(active)
    for idx in range(n):
        if any(active[max(0, idx - pad) : min(n, idx + pad + 1)]):
            kept.append(audio[idx * frame : (idx + 1) * frame])
    if not kept:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(kept)


def _pick_quality_model(model_override: str = None) -> str:
    """Приоритет качеству: предпочитаем deep-модель (qwen3.5:9b-q4_K_M), если не задан override."""
    if model_override and str(model_override).strip():
        return str(model_override).strip()
    deep = str((getattr(config, "OLLAMA_MODELS", {}) or {}).get("deep") or "").strip()
    return deep or str(getattr(config, "OLLAMA_MODEL", "") or "qwen3.5:4b-q4km")


def _extract_json_block(text: str) -> dict | None:
    m = re.search(r"\{[\s\S]*\}", str(text or ""))
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def analyze_transcript(
    transcript: str,
    *,
    mode: str = "lecture",
    markers: list = None,
    model: str = None,
    chat_fn=None,
) -> dict:
    """Извлечь чистую суть, конспект/мысли и потенциальные события для календаря через локальную LLM."""
    raw = str(transcript or "").strip()
    if not raw:
        return {"ok": False, "error": "Расшифровка пуста — нечего анализировать."}

    norm_mode = "thoughts" if str(mode or "").strip().lower() in ("thoughts", "мысли", "diary") else "lecture"
    chosen_model = _pick_quality_model(model)
    today_iso = datetime.date.today().isoformat()
    marker_txt = ""
    if markers:
        marker_txt = "Отметки пользователя во время записи:\n" + "\n".join(
            f"- {m.get('offset_sec', 0)}с: {m.get('label', 'Новая пара')}" for m in markers
        ) + "\n\n"

    if norm_mode == "lecture":
        sys_prompt = (
            "Ты Mike — умный ассистент студента. Убирай слова-паразиты, оговорки и шум. "
            "Верни строго JSON без markdown-обёртки со следующими полями:\n"
            '{"title": "Короткое название дня/пары", '
            '"summary_md": "Структурированный Markdown-конспект (Темы, Главные тезисы, Определения, Домашка/вопросы)", '
            '"calendar_candidates": [{"title": "Название события/экзамена/дедлайна", "event_date": "YYYY-MM-DD", "start_time": "HH:MM или пусто", "description": "Контекст"}], '
            '"memory_facts": ["важный факт если есть"]}'
        )
    else:
        sys_prompt = (
            "Ты Mike — личный ассистент. Пользователь наговорил свои мысли вслух. "
            "Очисти речь от шума и верни строго JSON без markdown-обёртки:\n"
            '{"title": "Короткая тема мыслей", '
            '"summary_md": "Структурированный Markdown: ## Главные идеи, ## Задачи и дела, ## Выводы", '
            '"calendar_candidates": [{"title": "Напоминание/встреча если упоминалось", "event_date": "YYYY-MM-DD", "start_time": "HH:MM или пусто", "description": "Контекст"}], '
            '"memory_facts": ["долгосрочный факт о пользователе если есть"]}'
        )

    user_prompt = (
        f"Сегодняшняя дата: {today_iso}.\n"
        f"{marker_txt}"
        f"Текст расшифровки:\n{raw[:14000]}"
    )

    caller = chat_fn or (lambda msgs, mdl: local_llm.chat(msgs, model=mdl, think=True))
    resp = caller(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        chosen_model,
    )
    content = str(((resp or {}).get("message") or {}).get("content") or resp or "").strip()
    parsed = _extract_json_block(content)
    if not parsed:
        # Фолбэк, если модель вернула чистый Markdown без JSON
        parsed = {
            "title": "Конспект записи" if norm_mode == "lecture" else "Мысли вслух",
            "summary_md": content or raw,
            "calendar_candidates": [],
            "memory_facts": [],
        }

    return {
        "ok": True,
        "mode": norm_mode,
        "model": chosen_model,
        "title": str(parsed.get("title") or ("Конспект" if norm_mode == "lecture" else "Мысли вслух")).strip()[:140],
        "summary_md": str(parsed.get("summary_md") or content or raw).strip(),
        "calendar_candidates": [
            c for c in (parsed.get("calendar_candidates") or [])
            if isinstance(c, dict) and str(c.get("title") or "").strip()
        ][:15],
        "memory_facts": [
            str(x).strip() for x in (parsed.get("memory_facts") or [])
            if str(x).strip()
        ][:10],
    }


def save_conspect_and_cleanup(
    analysis: dict,
    *,
    source_audio_path: str = "",
    delete_source_after_extract: bool = True,
    conspects_dir: str = None,
    cal_store: calendar_store.CalendarStore = None,
) -> dict:
    """Сохранить готовый конспект/заметку на диск, сложить найденные события в pending_events и удалить WAV."""
    if not analysis or not analysis.get("ok"):
        return {"ok": False, "error": (analysis or {}).get("error") or "Некорректный результат анализа."}

    out_dir = conspects_dir or CONSPECTS_DIR
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
    slug = re.sub(r"[^\wа-яА-ЯёЁ-]+", "_", analysis.get("title") or "note").strip("_")[:48] or "note"
    md_path = os.path.join(out_dir, f"{stamp}_{slug}.md")
    md_body = (
        f"# {analysis['title']}\n\n"
        f"- Дата: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"- Режим: {'Пары / Лекция' if analysis['mode'] == 'lecture' else 'Мысли вслух'}\n"
        f"- Модель разбора: {analysis.get('model', '')}\n\n"
        f"{analysis['summary_md']}\n"
    )
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_body)

    # Проверяем, что конспект реально сохранён и не пуст — ТОЛЬКО после этого удаляем исходный WAV!
    deleted_audio = False
    if (
        delete_source_after_extract
        and source_audio_path
        and os.path.isfile(source_audio_path)
        and os.path.isfile(md_path)
        and os.path.getsize(md_path) > 20
    ):
        try:
            os.remove(source_audio_path)
            meta_json = os.path.splitext(source_audio_path)[0] + ".json"
            if os.path.isfile(meta_json):
                os.remove(meta_json)
            deleted_audio = True
        except Exception:
            deleted_audio = False

    # Найденные события складываем в pending_events (предлагаем пользователю, не засоряя календарь!)
    store = cal_store or calendar_store.get_calendar_store()
    pending_added = []
    for cand in analysis.get("calendar_candidates", []):
        res = store.add_pending_event(
            cand.get("title", ""),
            cand.get("event_date", ""),
            start_time=cand.get("start_time", ""),
            description=cand.get("description", ""),
            source_recording=os.path.basename(md_path),
        )
        if res.get("ok"):
            pending_added.append(res["pending"])

    return {
        "ok": True,
        "conspect_path": md_path,
        "title": analysis["title"],
        "mode": analysis["mode"],
        "summary_md": analysis["summary_md"],
        "deleted_audio": deleted_audio,
        "pending_events": pending_added,
        "memory_facts": analysis.get("memory_facts", []),
    }




def list_conspects(vault_dir: str = None, limit: int = 30) -> list:
    """Список сохранённых конспектов (.md) в recordings_vault/ (от новых к старым)."""
    vdir = vault_dir or CONSPECTS_DIR
    if not os.path.isdir(vdir):
        return []
    items = []
    for name in os.listdir(vdir):
        if not name.lower().endswith(".md"):
            continue
        full = os.path.join(vdir, name)
        if not os.path.isfile(full):
            continue
        try:
            st = os.stat(full)
            title = os.path.splitext(name)[0]
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                first_line = f.readline().strip()
                if first_line.startswith("#"):
                    title = first_line.lstrip("#").strip()[:90] or title
            items.append({
                "name": name,
                "title": title,
                "path": full,
                "size_kb": round(st.st_size / 1024, 1),
                "mtime": st.st_mtime,
            })
        except OSError:
            continue
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[: int(limit)]


class RecordingStudio:
    """Управление длинными записями (Вариант Б: микрофон + опционально звук ПК + метки пар)."""

    def __init__(self, vault_dir: str = None, conspects_dir: str = None):
        self.vault_dir = vault_dir or RECORDINGS_DIR
        self.conspects_dir = conspects_dir or CONSPECTS_DIR
        self._lock = threading.Lock()
        self._recorder = None
        self._active = False
        self._mode = "lecture"
        self._include_system = False
        self._started_at = 0.0
        self._markers = []
        self._session_id = ""
        cleanup_expired_recordings(DEFAULT_KEEP_DAYS, vault_dir=self.vault_dir)

    def status(self) -> dict:
        with self._lock:
            elapsed = int(time.time() - self._started_at) if self._active and self._started_at else 0
            return {
                "recording": self._active,
                "mode": self._mode,
                "include_system_audio": self._include_system,
                "elapsed_sec": elapsed,
                "markers": list(self._markers),
                "vault_dir": self.vault_dir,
                "keep_days": DEFAULT_KEEP_DAYS,
                "recordings": self.list_recordings(),
            "conspects": list_conspects(self.conspects_dir if hasattr(self, "conspects_dir") else CONSPECTS_DIR),
            }

    def list_recordings(self) -> list:
        if not os.path.isdir(self.vault_dir):
            return []
        items = []
        for name in sorted(os.listdir(self.vault_dir), reverse=True):
            if not name.lower().endswith(".wav"):
                continue
            full = os.path.join(self.vault_dir, name)
            meta = {}
            mp = os.path.splitext(full)[0] + ".json"
            if os.path.isfile(mp):
                try:
                    with open(mp, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                except Exception:
                    meta = {}
            items.append({
                "name": name,
                "path": full,
                "size_mb": round(os.path.getsize(full) / (1024 * 1024), 2),
                "mode": meta.get("mode", "lecture"),
                "markers": meta.get("markers", []),
                "created_at": os.path.getmtime(full),
            })
        return items

    def start(self, *, mode: str = "lecture", include_system_audio: bool = False) -> dict:
        os.makedirs(self.vault_dir, exist_ok=True)
        with self._lock:
            if self._active:
                return {"ok": False, "error": "Запись уже идёт."}
            self._mode = "thoughts" if str(mode).lower() in ("thoughts", "мысли") else "lecture"
            self._include_system = bool(include_system_audio)
            self._started_at = time.time()
            self._markers = [{"offset_sec": 0, "label": "Начало записи"}]
            self._session_id = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + "_" + uuid.uuid4().hex[:6]

            try:
                import lecture
                rec = lecture.Recorder(
                    out_dir=self.vault_dir,
                    include_system=self._include_system,
                )
                rec.start(title=self._session_id, use_mic=True, use_system=self._include_system)
                self._recorder = rec
            except Exception as exc:
                self._recorder = None
                self._active = False
                return {"ok": False, "error": f"Не удалось запустить запись аудио: {type(exc).__name__}: {exc}"}
            self._active = True
        return {
            "ok": True,
            "recording": True,
            "mode": self._mode,
            "include_system_audio": self._include_system,
            "message": f"Запись запущена ({'Пары / Лекция' if self._mode == 'lecture' else 'Мысли вслух'}). Хранится в отдельной папке до {DEFAULT_KEEP_DAYS} дней.",
        }

    def add_marker(self, label: str = "") -> dict:
        with self._lock:
            if not self._active:
                return {"ok": False, "error": "Сейчас запись не идёт."}
            offset = int(time.time() - self._started_at)
            lbl = str(label or "").strip()[:80] or f"Новая пара #{len(self._markers)}"
            mk = {"offset_sec": offset, "label": lbl}
            self._markers.append(mk)
        return {"ok": True, "marker": mk, "total_markers": len(self._markers)}

    def stop(self) -> dict:
        with self._lock:
            if not self._active:
                return {"ok": False, "error": "Запись не была запущена."}
            rec = self._recorder
            self._recorder = None
            self._active = False
            mode = self._mode
            markers = list(self._markers)
        wav_path = ""
        if rec is not None:
            try:
                paths = rec.stop()
                if isinstance(paths, list) and len(paths) > 1:
                    import lecture
                    wav_path = lecture.mix(paths)
                elif isinstance(paths, list) and paths:
                    wav_path = paths[0]
                elif isinstance(paths, str):
                    wav_path = paths
            except Exception as exc:
                return {"ok": False, "error": f"Ошибка остановки записи: {type(exc).__name__}: {exc}"}
        if wav_path and os.path.isfile(wav_path):
            meta_path = os.path.splitext(wav_path)[0] + ".json"
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({"mode": mode, "markers": markers, "saved_at": time.time()}, f, ensure_ascii=False, indent=2)
        return {
            "ok": True,
            "recording": False,
            "audio_path": wav_path,
            "mode": mode,
            "markers": markers,
            "message": "Запись сохранена. Когда будешь дома, нажми «Разобрать запись» или скажи Mike.",
        }


_STUDIO = None


def get_recording_studio() -> RecordingStudio:
    global _STUDIO
    if _STUDIO is None:
        _STUDIO = RecordingStudio()
    return _STUDIO
