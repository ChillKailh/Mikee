"""Режим «Код»: Mike — окно и голос для Claude Code.

Каждое сообщение запускает `claude -p` в папке проекта с потоковым выводом (stream-json).
Сессия продолжается через --resume. Разрешения на правки и команды Claude Code спрашивает
через MCP-инструмент mike.approve (mike_mcp.py) → локальный мост → карточка в окне Mike.
"""
import atexit
import glob
import http.server
import json
import os
import re
import socket
import secrets
import subprocess
import sys
import threading
import time

import config
import local_llm
import router

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECTS_FILE = os.path.join(HERE, "code_projects.json")
MCP_CONFIG = os.path.join(HERE, "cache", "mike_mcp.json")
MODES = {"default": "спрашивать", "acceptEdits": "правки без вопросов", "plan": "только план"}
EFFORTS = {"auto": "авто", "low": "низкое", "medium": "среднее", "high": "высокое", "xhigh": "очень высокое",
           "max": "максимум"}
MODEL_OPTIONS = {config.OLLAMA_MODEL: "Qwen3.5 4B · локально",
                 "sonnet": "Claude Sonnet · облако", "opus": "Claude Opus · облако",
                 "haiku": "Claude Haiku · облако"}


# ---------- мост разрешений: mike_mcp.py → HTTP 127.0.0.1 → окно Mike ----------
class Bridge:
    def __init__(self, on_request):
        """on_request(payload) -> {"allow": bool, "message": str}; может ждать ответа пользователя."""
        self.token = secrets.token_hex(16)
        bridge = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                if self.path != "/approve" or not secrets.compare_digest(
                        str(self.headers.get("X-Mike-Token", "")), bridge.token):
                    self.send_response(403); self.end_headers(); return
                try:
                    payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
                    decision = on_request(payload)
                except Exception as e:
                    decision = {"allow": False, "message": f"Ошибка Mike: {e}"}
                body = json.dumps(decision, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):  # без шума в журнале
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def write_mcp_config(self, extras: dict = None, tag: str = "") -> str:
        """Файл для --mcp-config. Свой для каждого запуска (порт в имени): параллельный запуск
        (тест, перезапуск) не перепишет порт и ключ работающего Mike. Старые файлы удаляем."""
        os.makedirs(os.path.dirname(MCP_CONFIG), exist_ok=True)
        for old in glob.glob(MCP_CONFIG.replace(".json", "_*.json")):
            m = re.search(r"_(\d+)(?:_\w+)?\.json$", old)
            try:
                if m and int(m.group(1)) != self.port and not _port_alive(int(m.group(1))):
                    os.remove(old)     # Mike с этим портом уже не работает — ключ связи больше не нужен
            except OSError:
                pass
        path = MCP_CONFIG.replace(".json", f"_{self.port}{tag}.json")
        atexit.register(lambda p=path: os.path.exists(p) and os.remove(p))
        pyexe = sys.executable.replace("pythonw.exe", "python.exe")
        cfg = {"mcpServers": {"mike": {"command": pyexe, "args": [os.path.join(HERE, "mike_mcp.py")],
                                       "env": {"MIKE_BRIDGE_PORT": str(self.port), "MIKE_BRIDGE_TOKEN": self.token,
                                               "PYTHONIOENCODING": "utf-8"}}}}
        cfg["mcpServers"].update(extras or {})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        return path



def _port_alive(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return True
    except OSError:
        return False


# ---------- субагенты режима «Код» ----------
def subagents() -> dict:
    """reviewer — только читает (Read/Grep/Glob) и ищет ошибки; tester — запускает тесты, файлы не правит.
    Их команды и правки проходят те же подтверждения Mike, что и у основного Claude Code."""
    m = config.CODE_SUBAGENT_MODELS
    return {
        "reviewer": {
            "description": "Ревьюер: читает изменённые файлы и ищет реальные ошибки. Ничего не меняет.",
            "prompt": ("Ты опытный ревьюер кода. Прочитай указанные изменения и найди РЕАЛЬНЫЕ проблемы: ошибки логики, "
                       "необработанные крайние случаи, гонки, утечки, дыры в безопасности, сломанные вызовы. Для каждой: "
                       "файл:строка, что не так, к чему приведёт, как исправить (кратко). Стиль и вкусовщину не "
                       "перечисляй. Если всё в порядке — так и скажи. Пиши по-русски."),
            "tools": ["Read", "Grep", "Glob"], "model": m.get("reviewer", "sonnet")},
        "tester": {
            "description": "Тестировщик: находит и запускает тесты проекта, докладывает результат. Файлы не правит.",
            "prompt": ("Найди, как в проекте запускаются тесты (README, package.json, pyproject, папка tests). Запусти их. "
                       "Доложи: сколько прошло/упало, по каждому падению — тест, ошибка, вероятная причина. Ничего не "
                       "исправляй и не устанавливай без необходимости. Если тестов нет — так и скажи и предложи 2–3 "
                       "самых важных проверки. Пиши по-русски."),
            "tools": ["Bash", "PowerShell", "Read", "Grep", "Glob"], "model": m.get("tester", "haiku")},
    }


# ---------- проекты и сессии ----------
def load_projects() -> dict:
    try:
        with open(PROJECTS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return {"recent": d.get("recent", []), "sessions": d.get("sessions", {}), "last": d.get("last", "")}
    except (OSError, json.JSONDecodeError):
        return {"recent": [], "sessions": {}, "last": ""}


def save_projects(d: dict):
    with open(PROJECTS_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


# ---------- понятные подписи действий ----------
def _short(path: str) -> str:
    return os.path.basename(str(path).rstrip("\\/")) or str(path)


def describe_tool(name: str, inp: dict) -> tuple:
    """(короткая подпись, подробности) для карточки действия."""
    inp = inp or {}
    if name == "ScreenAgent":
        return str(inp.get("title", "Агент")), str(inp.get("detail", ""))
    if name == "Read":
        return f"Читаю {_short(inp.get('file_path', ''))}", inp.get("file_path", "")
    if name == "Write":
        content = str(inp.get("content", ""))
        lines = content.splitlines()
        preview = "\n".join(lines[:60]) + (f"\n… ещё {len(lines) - 60} строк" if len(lines) > 60 else "")
        return f"Создаю {_short(inp.get('file_path', ''))}", f"{inp.get('file_path', '')}\n\n{preview}"
    if name in ("Edit", "MultiEdit"):
        edits = inp.get("edits") or [{"old_string": inp.get("old_string", ""), "new_string": inp.get("new_string", "")}]
        diff = []
        for e in edits[:6]:
            diff += ["- " + line for line in str(e.get("old_string", "")).splitlines()[:30]]
            diff += ["+ " + line for line in str(e.get("new_string", "")).splitlines()[:30]]
            diff.append("")
        return f"Правлю {_short(inp.get('file_path', ''))}", f"{inp.get('file_path', '')}\n\n" + "\n".join(diff)
    if name == "LocalCommand":
        cmd = str(inp.get("command", ""))
        cwd = str(inp.get("working_dir", ""))
        detail = (str(inp.get("description", "")) + f"\nПапка: {cwd}\n\n" + cmd).strip()
        return f"Команда: {cmd.splitlines()[0][:90] if cmd else ''}", detail
    if name == "SelfBuildTest":
        code = str(inp.get("code", ""))
        risks = inp.get("risks") or []
        risk_text = "\nРиски: " + "; ".join(str(r) for r in risks) if risks else "\nСтатическая проверка не нашла отмеченных рисков."
        detail = str(inp.get("description", "")) + risk_text + "\n\n```python\n" + code + "```"
        return "Запустить тесты нового плагина?", detail
    if name == "Bash" or name == "PowerShell":
        cmd = str(inp.get("command", ""))
        return f"Команда: {cmd.splitlines()[0][:90] if cmd else ''}", (inp.get("description", "") + "\n\n" + cmd).strip()
    if name in ("Glob", "Grep"):
        return f"Ищу «{inp.get('pattern', '')}»", json.dumps(inp, ensure_ascii=False)
    if name == "WebSearch":
        return f"Ищу в интернете: {inp.get('query', '')}", ""
    if name == "WebFetch":
        return f"Открываю {inp.get('url', '')}", inp.get("prompt", "")
    if name in ("Task", "Agent"):
        return f"Подзадача: {inp.get('description', '')}", inp.get("prompt", "")[:1500]
    if name == "TodoWrite":
        todos = inp.get("todos") or []
        mark = {"completed": "✓", "in_progress": "▸", "pending": "·"}
        return "План задач", "\n".join(f"{mark.get(t.get('status'), '·')} {t.get('content', '')}" for t in todos)
    if name.startswith("mcp__"):   # инструмент коннектора: mcp__claude_ai_Vercel__list_projects
        parts = name.split("__")
        service = parts[1].replace("claude_ai_", "").replace("_", " ") if len(parts) > 2 else name
        return f"{service}: {parts[-1].replace('_', ' ')}", json.dumps(inp, ensure_ascii=False, indent=1)[:1500]
    return name, json.dumps(inp, ensure_ascii=False)[:1500]


def _result_text(content) -> str:
    if isinstance(content, list):
        content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    text = str(content or "")
    return text if len(text) <= 3000 else text[:3000] + f"\n… (ещё {len(text) - 3000} символов)"


# ---------- память проекта ----------
# Пожелания пользователя — в CLAUDE.md (Claude Code читает его в каждой сессии этого проекта).
# Дневник ошибок и решений — в LESSONS.md (Claude Code заглядывает туда по необходимости, см. CODE_SYSTEM_PROMPT).
RULES_HEADER = "## Пожелания пользователя (записано через Mike)"


def lessons_path(project: str) -> str:
    return os.path.join(project, "LESSONS.md")


def is_lessons_file(path: str, project: str) -> bool:
    """Правка дневника проекта — её Mike разрешает без вопроса."""
    if not path or not project:
        return False
    full = os.path.normcase(os.path.abspath(path if os.path.isabs(path) else os.path.join(project, path)))
    return full == os.path.normcase(os.path.abspath(lessons_path(project)))


def add_project_rule(project: str, rule: str) -> bool:
    """«Запомни для проекта: …» — строка в разделе пожеланий CLAUDE.md (раздел создаётся при первой записи)."""
    rule = " ".join(rule.split()).strip(" .")
    if not project or not os.path.isdir(project) or not rule:
        return False
    path = os.path.join(project, "CLAUDE.md")
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    item = f"- {rule[0].upper()}{rule[1:]}."
    if RULES_HEADER in lines:
        i = lines.index(RULES_HEADER) + 1
        while i < len(lines) and not lines[i].startswith("#"):
            i += 1
        while i > 0 and not lines[i - 1].strip():   # вставляем сразу после последнего пункта раздела
            i -= 1
        lines.insert(i, item)
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [RULES_HEADER, item]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return True


def project_rules(project: str) -> list:
    try:
        with open(os.path.join(project, "CLAUDE.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    if RULES_HEADER not in lines:
        return []
    out = []
    for line in lines[lines.index(RULES_HEADER) + 1:]:
        if line.startswith("#"):
            break
        if line.startswith("- "):
            out.append(line[2:].strip())
    return out


# ---------- сессия ----------
class CodeSession:
    def __init__(self, find_claude, emit, approve=None):
        """emit(event: dict) — событие для окна; approve — мост одобрения правок."""
        self.find_claude = find_claude
        self.approve = approve
        self.local_history = {}
        self.cancel_event = threading.Event()
        self.emit = emit
        self.proc = None
        self.projects = load_projects()
        self.project = self.projects["last"] if os.path.isdir(self.projects.get("last", "")) else ""
        self.mode = "default"
        self.model = config.CODE_MODEL
        self.effort = config.CODE_EFFORT if config.CODE_EFFORT in EFFORTS else "auto"
        self.busy = False
        self.edited = set()

    # проект и сессия
    def set_project(self, path: str) -> bool:
        if not path or not os.path.isdir(path):
            return False
        self.project = os.path.normpath(path)
        rec = [p for p in self.projects["recent"] if os.path.normcase(p) != os.path.normcase(self.project)]
        self.projects["recent"] = [self.project] + rec[:9]
        self.projects["last"] = self.project
        save_projects(self.projects)
        return True

    def effort_for(self, prompt: str) -> tuple:
        """(уровень усилия, причина): ручной выбор или автоматический по сложности задачи."""
        if self.effort != "auto":
            return self.effort, "вручную"
        return router.route_effort(prompt)

    def session_id(self):
        return self.projects["sessions"].get(self.project)

    def new_session(self):
        self.projects["sessions"].pop(self.project, None)
        self.local_history.pop(self.project, None)
        save_projects(self.projects)

    def has_session(self):
        if self.model == config.OLLAMA_MODEL:
            return bool(self.local_history.get(self.project))
        return bool(self.session_id())

    def info(self) -> dict:
        if self.project and self.model == config.OLLAMA_MODEL:
            import local_code
            rules = local_code.project_rules(self.project)
        else:
            rules = project_rules(self.project) if self.project else []
        return {"project": self.project, "recent": [p for p in self.projects["recent"] if os.path.isdir(p)],
                "mode": self.mode, "modes": MODES, "model": self.model, "model_options": MODEL_OPTIONS,
                "busy": self.busy, "effort": self.effort, "efforts": EFFORTS, "has_session": self.has_session(),
                "has_lessons": bool(self.project) and os.path.exists(lessons_path(self.project)), "rules": rules}

    # запуск задачи
    def run(self, prompt: str, mcp_config: str) -> dict:
        """Выполнить запрос (блокирует до конца). Возвращает итог {text, ok, edited}."""
        if not self.project:
            return self._fail("Сначала выберите папку проекта.")
        if self.model == config.OLLAMA_MODEL:
            return self._run_local(prompt)
        exe = self.find_claude()
        if not exe:
            return self._fail("Claude Code не найден.")
        cmd = [exe, "-p", prompt, "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--model", self.model, "--permission-mode", self.mode,
               "--mcp-config", mcp_config, "--permission-prompt-tool", "mcp__mike__approve",
               "--append-system-prompt", config.CODE_SYSTEM_PROMPT]
        # экономия токенов: только нужные для кода инструменты, без ваших MCP-серверов и навыков (настраивается)
        if not config.CODE_ALL_TOOLS:
            tools = config.CODE_TOOLS
            if config.CODE_USER_MCP:
                # без ToolSearch описания всех инструментов ваших коннекторов грузились бы в каждый запрос
                # (замер: 650 тыс. токенов на вопрос вместо ~14 тыс. за шаг)
                tools += ",ToolSearch"
            cmd += ["--tools", tools]
        if config.CODE_CONTEXT7:
            cmd += ["--allowedTools", "mcp__context7"]   # чтение документации — без вопросов
        if config.CODE_SUBAGENTS:
            cmd += ["--agents", json.dumps(subagents(), ensure_ascii=False)]
        level, why = self.effort_for(prompt)
        cmd += ["--effort", level]
        self.emit({"t": "effort", "level": level, "why": why})
        if not config.CODE_USER_MCP:
            cmd += ["--strict-mcp-config"]          # остаётся только mike (подтверждения)
        if not config.CODE_SKILLS:
            cmd += ["--disable-slash-commands"]
        if self.session_id():
            cmd += ["--resume", self.session_id()]
        self.busy, self.edited = True, set()
        self.emit({"t": "start", "prompt": prompt, "project": self.project})
        final = {"text": "", "ok": False, "edited": []}
        t0 = time.time()
        err_path = os.path.join(HERE, "cache", "code_stderr.txt")
        err_file = open(err_path, "w+b")  # поток ошибок — в файл: непрочитанный PIPE мог бы «подвесить» процесс
        try:
            self.proc = subprocess.Popen(cmd, cwd=self.project, stdout=subprocess.PIPE, stderr=err_file,
                                         stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            streamed = False
            for raw in self.proc.stdout:
                try:
                    ev = json.loads(raw.decode("utf-8", "replace"))
                except json.JSONDecodeError:
                    continue
                typ = ev.get("type")
                if typ == "system" and ev.get("subtype") == "init" and ev.get("session_id"):
                    self.projects["sessions"][self.project] = ev["session_id"]
                    save_projects(self.projects)
                elif typ == "stream_event":
                    se = ev.get("event", {})
                    if se.get("type") == "content_block_delta" and se.get("delta", {}).get("type") == "text_delta":
                        streamed = True
                        self.emit({"t": "text_delta", "text": se["delta"]["text"]})
                    elif se.get("type") == "message_start":
                        streamed = False
                elif typ == "assistant":
                    for block in ev.get("message", {}).get("content", []):
                        if block.get("type") == "text" and block.get("text", "").strip():
                            self.emit({"t": "text", "text": block["text"], "streamed": streamed})
                        elif block.get("type") == "tool_use":
                            name, inp = block.get("name", ""), block.get("input", {})
                            title, detail = describe_tool(name, inp)
                            if name in ("Write", "Edit", "MultiEdit") and inp.get("file_path"):
                                self.edited.add(inp["file_path"])
                            self.emit({"t": "tool", "id": block.get("id"), "name": name, "title": title, "detail": detail})
                elif typ == "user":
                    for block in ev.get("message", {}).get("content", []) if isinstance(ev.get("message", {}).get("content"), list) else []:
                        if block.get("type") == "tool_result":
                            self.emit({"t": "tool_result", "id": block.get("tool_use_id"),
                                       "ok": not block.get("is_error"), "output": _result_text(block.get("content"))})
                elif typ == "result":
                    u = ev.get("usage", {}) or {}
                    ctx = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                    final = {"text": ev.get("result", "") or "", "ok": not ev.get("is_error"),
                             "edited": sorted(self.edited), "context": int(ctx), "turns": ev.get("num_turns", 0)}
                    if ev.get("session_id"):
                        self.projects["sessions"][self.project] = ev["session_id"]
                        save_projects(self.projects)
            self.proc.wait(timeout=10)
            if self.proc.returncode not in (0, None) and not final["text"]:
                err_file.seek(0)
                err = err_file.read().decode("utf-8", "replace")[:500]
                final = self._fail(err or "Остановлено." if self.proc.returncode == 1 else err or "Claude Code завершился с ошибкой.", emit=False)
        except Exception as e:
            final = self._fail(f"{type(e).__name__}: {e}", emit=False)
        finally:
            err_file.close()
            self.busy, self.proc = False, None
        final["seconds"] = round(time.time() - t0)
        final["effort"] = level
        self.emit({"t": "result", **final})
        return final

    def _run_local(self, prompt: str) -> dict:
        import local_code
        self.busy, self.edited = True, set()
        self.cancel_event = threading.Event()
        self.emit({"t": "start", "prompt": prompt, "project": self.project})
        level, why = self.effort_for(prompt)
        self.emit({"t": "effort", "level": level, "why": why})
        t0 = time.time()
        final = {"text": "", "ok": False, "edited": []}
        try:
            result = local_code.run(prompt, self.project, self.mode,
                                    self.local_history.setdefault(self.project, []),
                                    approve=self.approve, emit=self.emit,
                                    cancel=self.cancel_event.is_set, effort=level)
            self.edited.update(result.get("edited", []))
            final = {"text": result.get("text", ""), "ok": True, "edited": sorted(self.edited)}
        except local_llm.LocalCancelled:
            final = {"text": "Остановлено.", "ok": False, "edited": sorted(self.edited)}
        except Exception as exc:
            final = self._fail(str(exc), emit=False)
        finally:
            self.busy = False
        final["seconds"] = round(time.time() - t0)
        final["effort"] = level
        self.emit({"t": "result", **final})
        return final

    def stop(self):
        self.cancel_event.set()
        p = self.proc
        if p and p.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)

    def _fail(self, text: str, emit: bool = True) -> dict:
        if emit:
            self.emit({"t": "error", "text": text})
        return {"text": text, "ok": False, "edited": []}
