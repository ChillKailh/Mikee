"""Локальный кодовый агент Mike: Ollama, инструменты проекта и MCP."""
import json
import os
import threading
import time

import config
import checkpoints
import local_code
import local_llm
import router

MODES = {
    "default": "спрашивать",
    "plan": "Plan Mode (только анализ и план)",
    "autonomous": "Autonomous Mode (реализация, тесты и исправления)",
    "review": "Review Mode (проверка качества и безопасности)",
    "acceptEdits": "правки без вопросов",
}
EFFORTS = {"auto": "авто", "low": "низкое", "medium": "среднее", "high": "высокое",
           "xhigh": "очень высокое", "max": "максимум"}
MODEL_OPTIONS = {
    value: {"fast": "Qwen3.5 2B · быстро", "default": "Qwen3.5 4B · обычно",
            "deep": "Qwen3.5 9B · глубокий анализ"}[level]
    for level, value in config.OLLAMA_MODELS.items()
}


def load_projects() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code_projects.json")
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            return {"recent": [], "last": "", "sessions": {}}
        recent = data.get("recent", [])
        sessions = data.get("sessions", {})
        last = data.get("last", "")
        return {
            "recent": [path for path in recent if isinstance(path, str)][:10]
                if isinstance(recent, list) else [],
            "sessions": sessions if isinstance(sessions, dict) else {},
            "last": last if isinstance(last, str) else "",
        }
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"recent": [], "last": "", "sessions": {}}


def save_projects(data: dict):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code_projects.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def lessons_path(project: str) -> str:
    return os.path.join(project, "LESSONS.md") if project else ""


def is_lessons_file(path: str, project: str) -> bool:
    if not path or not project:
        return False
    full = os.path.normcase(os.path.abspath(path if os.path.isabs(path) else os.path.join(project, path)))
    expected = os.path.normcase(os.path.abspath(lessons_path(project)))
    return full == expected


def add_project_rule(project: str, rule: str) -> bool:
    return local_code.add_project_rule(project, rule)


def project_rules(project: str) -> list:
    return local_code.project_rules(project)


def describe_tool(name: str, inp: dict) -> tuple:
    """Понятное имя действия в карточке подтверждения локального инструмента/MCP."""
    raw = str(name or "Инструмент")
    if raw == "LocalCommand":
        argv = inp.get("command_argv")
        command = json.dumps(argv, ensure_ascii=False, indent=2) if isinstance(argv, list) else "[аргументы недоступны]"
        detail = (
            "Команда (каждый элемент списка — отдельный аргумент; shell не используется):\n"
            f"{command}\n\n"
            f"Рабочая папка: {str(inp.get('working_dir') or '')}\n\n"
            f"{str(inp.get('description') or '')}"
        )
        return "Запуск локальной команды", detail
    parts = raw.split("__")
    if len(parts) >= 3 and parts[0] == "mcp":
        service = parts[1].replace("_", " ").strip()
        action = parts[-1].replace("_", " ")
        title = f"{service}: {action}" if service else action
    else:
        title = raw.replace("_", " ")
    detail = json.dumps(inp or {}, ensure_ascii=False, indent=2)[:3000]
    return title, detail


def approval_detail_for_telegram(name: str, detail: str):
    """Не отправлять в Telegram карточку LocalCommand, если точные аргументы не помещаются целиком."""
    text = str(detail or "")
    if name == "LocalCommand":
        return text if len(text) <= 3500 else None
    return text[:1200]


class CodeSession:
    def __init__(self, _unused=None, emit=None, approve=None):
        """Создать локальную сессию проекта; внешний CLI не используется."""
        self.approve = approve
        self.local_history = {}
        self.cancel_event = threading.Event()
        self.emit = emit or (lambda _event: None)
        self.proc = None
        self.projects = load_projects()
        self.project = self.projects["last"] if os.path.isdir(self.projects.get("last", "")) else ""
        self.mode = "default"
        self.model = config.CODE_MODEL
        self.effort = config.CODE_EFFORT if config.CODE_EFFORT in EFFORTS else "auto"
        self.busy = False
        self.edited = set()
        self._state_lock = threading.RLock()
        self._run_token = 0
        self._worker = None
        self._worker_token = None

    def set_project(self, path: str) -> bool:
        if not path or not os.path.isdir(path):
            return False
        with self._state_lock:
            if self.busy:
                return False
            self.project = os.path.normpath(path)
            recent = [p for p in self.projects["recent"]
                      if os.path.normcase(p) != os.path.normcase(self.project)]
            self.projects["recent"] = [self.project] + recent[:9]
            self.projects["last"] = self.project
            save_projects(self.projects)
        return True

    def set_options(self, *, mode=None, model=None, effort=None):
        """Обновить настройки режима одним синхронизированным снимком."""
        with self._state_lock:
            if mode is not None:
                self.mode = mode
            if model is not None:
                self.model = model
            if effort is not None:
                self.effort = effort

    def effort_for(self, prompt: str) -> tuple:
        with self._state_lock:
            effort = self.effort
        return (effort, "вручную") if effort != "auto" else router.route_effort(prompt)

    def session_id(self):
        return None

    def reserve_run(self):
        """Атомарно занять CodeSession до запуска фонового потока."""
        with self._state_lock:
            if self.busy or not self.project:
                return None
            # Предыдущая задача уже сняла busy, но её поток ещё может выходить из target.
            # Не даём двум worker пересечься; завершённую ссылку можно безопасно убрать.
            if self._worker is not None:
                if self._worker.is_alive():
                    return None
                self._worker = None
                self._worker_token = None
            self.busy = True
            self.edited = set()
            self.cancel_event = threading.Event()
            self._run_token += 1
            return self._run_token

    def start_worker(self, token, worker):
        """Зарегистрировать и запустить фоновый поток, не оставляя гонки с закрытием Mike."""
        with self._state_lock:
            if (not self.busy or token != self._run_token or self.cancel_event.is_set()):
                return False
            if self._worker is not None:
                if self._worker.is_alive():
                    return False
                self._worker = None
                self._worker_token = None
            self._worker = worker
            self._worker_token = token
            try:
                worker.start()
            except Exception:
                self._worker = None
                self._worker_token = None
                raise
            return True

    def clear_worker(self, token):
        """Убрать ссылку только на завершившийся поток соответствующего запуска."""
        with self._state_lock:
            if self._worker_token != token:
                return False
            if self._worker is not None and self._worker.is_alive():
                return False
            self._worker = None
            self._worker_token = None
            return True

    def wait_for_worker(self, token, timeout=10.0):
        """Подождать завершения конкретного запуска; не блокировать сам рабочий поток."""
        with self._state_lock:
            if self._worker_token != token:
                return True
            worker = self._worker
        if worker is None:
            self.clear_worker(token)
            return True
        if worker is threading.current_thread():
            return False
        worker.join(timeout=max(0.0, float(timeout)))
        stopped = not worker.is_alive()
        if stopped:
            self.clear_worker(token)
        return stopped

    def release_reservation(self, token):
        """Освободить слот задачи; ссылку на worker хранить до фактического завершения потока."""
        with self._state_lock:
            if self.busy and token == self._run_token:
                self.busy = False
                return True
        return False

    def cancel_reservation(self, token):
        """Отменить и освободить резервирование, если поток не смог запуститься."""
        with self._state_lock:
            if self.busy and token == self._run_token:
                self.cancel_event.set()
                self.busy = False
                if self._worker_token == token and (
                        self._worker is None or not self._worker.is_alive()):
                    self._worker = None
                    self._worker_token = None
                return True
        return False

    def new_session(self):
        with self._state_lock:
            if self.busy or not self.project:
                return False
            self.local_history.pop(self.project, None)
            self.projects.setdefault("sessions", {}).pop(self.project, None)
            save_projects(self.projects)
            return True

    def has_session(self):
        with self._state_lock:
            return bool(self.local_history.get(self.project))

    def info(self) -> dict:
        # Сначала берём согласованный снимок состояния, затем читаем файлы без блокировки UI.
        with self._state_lock:
            project = self.project
            recent = list(self.projects["recent"])
            mode = self.mode
            model = self.model
            effort = self.effort
            busy = self.busy
            has_session = bool(self.local_history.get(project)) if project else False
        rules = local_code.project_rules(project) if project else []
        return {
            "project": project,
            "recent": [p for p in recent if os.path.isdir(p)],
            "mode": mode,
            "modes": MODES,
            "model": model,
            "model_options": MODEL_OPTIONS,
            "busy": busy,
            "effort": effort,
            "efforts": EFFORTS,
            "has_session": has_session,
            "has_lessons": bool(project) and os.path.exists(lessons_path(project)),
            "rules": rules,
        }

    def run(self, prompt: str, _mcp_config: str = "", *, _reservation=None) -> dict:
        """Выполнить локальную задачу; внешний поток может передать заранее занятое место."""
        owns_reservation = _reservation is None
        token = self.reserve_run() if owns_reservation else _reservation
        if token is None:
            with self._state_lock:
                missing_project = not bool(self.project)
            return self._fail("Сначала выберите папку проекта." if missing_project
                              else "Кодовый агент уже выполняет задачу.")

        with self._state_lock:
            if not self.busy or token != self._run_token:
                return self._fail("Резервирование задачи устарело; запрос не запускался.")
            project = self.project
            mode = self.mode
            model = self.model
            effort_setting = self.effort
            cancel_event = self.cancel_event
            history = self.local_history.setdefault(project, [])
            edited = self.edited

        started = time.time()
        level = effort_setting
        why = "вручную" if effort_setting != "auto" else "автоматически"
        final = {"text": "Задача не выполнена.", "ok": False, "edited": []}
        try:
            if cancel_event.is_set():
                raise local_llm.LocalCancelled()
            self.emit({"t": "start", "prompt": prompt, "project": project})
            if effort_setting == "auto":
                level, why = router.route_effort(prompt)
            self.emit({"t": "effort", "level": level, "why": why})
            def approve_for_run(payload):
                if not self.approve:
                    return None
                tagged = dict(payload or {})
                tagged["_code_run_token"] = token
                return self.approve(tagged)

            checkpoint_id = ""
            if mode in ("autonomous", "acceptEdits") and os.path.isdir(project):
                try:
                    cp = checkpoints.create_checkpoint(project, f"Перед задачей: {prompt[:60]}")
                    checkpoint_id = cp.get("id", "")
                except Exception:
                    checkpoint_id = ""
            result = local_code.run(
                prompt, project, mode, history,
                approve=approve_for_run if self.approve else None,
                emit=self.emit, cancel=cancel_event.is_set,
                effort=level, model=model,
            )
            edited.update(result.get("edited", []))
            final = {"text": result.get("text", ""), "ok": bool(result.get("ok")),
                     "edited": sorted(edited), "checkpoint_id": checkpoint_id}
        except local_llm.LocalCancelled:
            final = {"text": "Остановлено.", "ok": False, "edited": sorted(edited)}
        except Exception as exc:
            final = self._fail(f"{type(exc).__name__}: {exc}", emit=False)
            final["edited"] = sorted(edited)
        finally:
            if owns_reservation:
                self.release_reservation(token)

        final["seconds"] = round(time.time() - started)
        final["effort"] = level
        final["model"] = model
        self.emit({"t": "result", **final})
        return final

    def stop(self):
        with self._state_lock:
            if self.busy:
                self.cancel_event.set()
                return self._run_token
            # Задача уже сняла busy, но worker ещё может завершать свою функцию.
            return self._worker_token


    def _fail(self, message: str, emit: bool = True) -> dict:
        if emit:
            self.emit({"t": "error", "text": message})
        return {"text": message, "ok": False, "edited": []}
