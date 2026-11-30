"""Мозг Mike — локальная Qwen и вспомогательные вызовы Claude Code (текст, картинка, код),
лёгкий режим (своя инструкция, без MCP и навыков), выбор модели, понятные тексты ошибок, сохранение разговора.

Перенесено из mike.py без изменений логики. Сам вопрос в разговоре (ask_claude) остаётся в mike.py:
он зависит от базы знаний, лимитов и коннекторов, которые создаёт mike.py.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

import config
import features
import paths
import router
from core import _cancel_flag, state, ui

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = paths.log_path()


# ---------- запуски Claude, которые можно прервать (кнопка «Прервать», F10 во время «думаю») ----------
_fg_procs = set()          # запросы, которых вы ждёте сейчас; фоновые (исследование, задачи) сюда не входят


_fg_lock = threading.Lock()


class Cancelled(Exception):
    pass


def _kill_tree(pid: int):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def run_claude(cmd: list, timeout: float, cwd: str = None, stdin_text: str = None, foreground: bool = True,
               register=None) -> subprocess.CompletedProcess:
    """Как subprocess.run, но процесс можно прервать: cancel_thinking() убивает его вместе с дочерними.
    register(p) — для фоновых задач со своей кнопкой остановки."""
    if stdin_text is None:
        cmd, stdin_text = fit_command_line(cmd)
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         cwd=cwd or config.WORKDIR, creationflags=subprocess.CREATE_NO_WINDOW)
    if foreground:
        with _fg_lock:
            _fg_procs.add(p)
    if register:
        register(p)
    try:
        out, err = p.communicate(stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(p.pid)
        p.communicate()
        raise
    finally:
        with _fg_lock:
            _fg_procs.discard(p)
    if foreground and _cancel_flag.is_set():
        raise Cancelled()
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


CMDLINE_MAX = 24000   # у Windows предел командной строки ~32 тыс. символов — длинное отдаём через stdin и файл


def fit_command_line(cmd: list) -> tuple:
    """(cmd, stdin_text): длинный вопрос после «-p» — через stdin, длинная системная инструкция — файлом."""
    if sum(len(str(a)) + 3 for a in cmd) <= CMDLINE_MAX or "-p" not in cmd:
        return cmd, None
    cmd, stdin_text = list(cmd), None
    i = cmd.index("-p")
    if i + 1 < len(cmd) and not str(cmd[i + 1]).startswith("--"):
        stdin_text = cmd.pop(i + 1)
    if sum(len(str(a)) + 3 for a in cmd) > CMDLINE_MAX and "--system-prompt" in cmd:
        j = cmd.index("--system-prompt")
        path = os.path.join(features.CACHE, f"system_prompt_{os.getpid()}_{threading.get_ident()}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(cmd[j + 1])
        cmd[j:j + 2] = ["--system-prompt-file", path]
    return cmd, stdin_text


def run_claude_stream(cmd: list, timeout: float, on_text) -> subprocess.CompletedProcess:
    """Как run_claude, но с --output-format stream-json: on_text(кусок) — для каждого кусочка ответа по мере
    генерации. stdout результата — итоговая строка {"type": "result", …} (как у --output-format json)."""
    cmd, stdin_text = fit_command_line(cmd)
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", cwd=config.WORKDIR, creationflags=subprocess.CREATE_NO_WINDOW)
    with _fg_lock:
        _fg_procs.add(p)
    err_lines, timed_out = [], threading.Event()
    threading.Thread(target=lambda: err_lines.extend(p.stderr), daemon=True).start()

    def kill():
        timed_out.set()
        _kill_tree(p.pid)
    timer = threading.Timer(timeout, kill)
    timer.start()
    final = ""
    try:
        if stdin_text is not None:
            p.stdin.write(stdin_text)
            p.stdin.close()
        for line in p.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "result":
                final = line
            elif ev.get("type") == "stream_event":
                e = ev.get("event") or {}
                d = e.get("delta") or {}
                if e.get("type") == "content_block_delta" and d.get("type") == "text_delta" and d.get("text"):
                    try:
                        on_text(d["text"])
                    except Exception as ex:   # озвучка не должна ронять сам запрос
                        print("потоковый ответ:", type(ex).__name__, ex)
        p.wait()
    finally:
        timer.cancel()
        with _fg_lock:
            _fg_procs.discard(p)
    if timed_out.is_set():
        raise subprocess.TimeoutExpired(cmd, timeout)
    if _cancel_flag.is_set():
        raise Cancelled()
    return subprocess.CompletedProcess(cmd, p.returncode, final, "".join(err_lines))


class SentenceSplitter:
    """Кусочки потокового ответа → целые предложения (блоки кода не режем и не озвучиваем)."""
    END = re.compile(r"[.!?…](?=\s)|\n")

    def __init__(self, emit, min_len: int = 25):
        self.emit, self.min_len, self.buf = emit, min_len, ""

    def feed(self, text: str):
        self.buf += text
        while True:
            if self.buf.count("```") % 2:          # внутри блока кода — ждём, пока закроется
                return
            cut = None
            for m in self.END.finditer(self.buf):
                if m.end() >= self.min_len:
                    cut = m.end()
                    break
            if cut is None:
                return
            piece, self.buf = self.buf[:cut], self.buf[cut:]
            if piece.strip():
                self.emit(piece)

    def flush(self):
        if self.buf.strip():
            self.emit(self.buf)
        self.buf = ""



def ollama_chat(messages, *, tools=None, options=None, on_text=None, cancel=None, timeout=None, model=None):
    """Запрос к локальной модели Ollama."""
    import local_llm
    return local_llm.chat(messages, tools=tools, options=options, on_text=on_text, cancel=cancel,
                          timeout=timeout, model=model)


def claude_oneshot(prompt: str, system: str, model: str, tools: str = "", cwd: str = None,
                   effort: str = "", status: bool = True, timeout: int = 0, foreground: bool = True) -> str:
    """Один запрос к Claude без памяти разговора. tools — разрешённые инструменты (пусто — никаких)."""
    exe = find_claude()
    if not exe:
        raise RuntimeError("Claude Code не найден")
    if status:
        ui.status("thinking")
    cmd = [exe, "-p", prompt, "--model", model, "--output-format", "json", *lean_args(system, tools),
           "--no-session-persistence"]
    if effort:
        cmd += ["--effort", effort]
    r = run_claude(cmd, timeout or config.CLAUDE_TIMEOUT, cwd=cwd or config.WORKDIR, foreground=foreground)
    if r.returncode != 0:
        raise RuntimeError(claude_error_text(r.stdout) if r.stdout else (r.stderr or "")[:300])
    return json.loads(r.stdout).get("result", "")


def claude_vision(prompt: str, system: str, model: str, image_path: str, effort: str = "low",
                  status: bool = False, timeout: int = 180, foreground: bool = True) -> str:
    """Запрос к Claude с картинкой прямо в сообщении (stream-json), без инструментов вообще.
    Вдвое дешевле и быстрее, чем через инструмент Read (замер: ~3,2 тыс. токенов и 5 с на страницу против ~6,9 тыс.
    и 10 с), и безопаснее: у Claude нет ни одного инструмента — только ответить текстом."""
    import base64
    exe = find_claude()
    if not exe:
        raise RuntimeError("Claude Code не найден")
    if status:
        ui.status("thinking")
    with open(image_path, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    media = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"
    msg = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}},
        {"type": "text", "text": prompt}]}}
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--model", model, *lean_args(system, ""), "--no-session-persistence"]
    if effort:
        cmd += ["--effort", effort]
    r = run_claude(cmd, timeout, stdin_text=json.dumps(msg, ensure_ascii=False) + "\n", foreground=foreground)
    result = None
    for line in (r.stdout or "").splitlines():
        if line.startswith("{") and '"result"' in line:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "result":
                result = ev
    if not result or result.get("is_error"):
        raise RuntimeError(claude_error_text(json.dumps(result)) if result else (r.stderr or "нет ответа")[:300])
    return result.get("result", "")


# ---------- Claude Code CLI ----------
# Разговор с Claude переживает перезапуск Mike; после долгой паузы начинается заново
CONVERSATION_FILE = os.path.join(HERE, "conversation.json")


def load_conversation():
    try:
        with open(CONVERSATION_FILE, encoding="utf-8") as f:
            c = json.load(f)
        if time.time() - c.get("time", 0) < config.CONVERSATION_IDLE_HOURS * 3600:
            state["session_id"] = c.get("session_id")
            state["last_ask"] = c.get("time", time.time())
    except (OSError, json.JSONDecodeError):
        pass


def save_conversation():
    try:
        with open(CONVERSATION_FILE, "w", encoding="utf-8") as f:
            json.dump({"session_id": state["session_id"], "time": time.time()}, f)
    except OSError:
        pass


load_conversation()


def pick_model(prompt: str, text_mode: bool = False) -> str:
    level, reason = router.route(prompt, text_mode=text_mode, manual=state["level"],
                                 last_level=state.get("last_level"))
    state["last_level"] = level
    state["last_reason"] = reason
    return config.MODELS[level]


def lost_session(r) -> bool:
    """Claude Code не нашёл разговор для --resume."""
    text = f"{r.stdout or ''} {r.stderr or ''}".lower()
    return ("--resume requires a valid session" in text or "no conversation found" in text
            or ("session" in text and "not found" in text))


def claude_error_text(stdout: str) -> str:
    """Понятный ответ вместо «Claude вернул ошибку»: исчерпан лимит, перегрузка или вход в аккаунт."""
    try:
        data = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        data = {}
    err = str(data.get("api_error") or data.get("api_error_type") or "")
    result = str(data.get("result") or "")
    if "limit" in err or "limit" in result.lower():
        m = re.search(r"resets\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", result, re.I)
        when = ""
        if m:
            h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
            h = h % 12 + (12 if ap == "pm" else 0) if ap else h
            when = f" Сброс в {h:02d}:{mi:02d}."
        return "Лимит подписки Claude исчерпан, сэр." + when + " Команды без ИИ, диктовка и поиск в базе работают."
    if "overloaded" in err or "529" in str(data.get("api_error_status", "")):
        return "Серверы Claude перегружены. Попробуйте через минуту."
    low = result.lower()
    if "on hold" in low or "claude.ai/restricted" in low:
        return ("Аккаунт Claude приостановлен, и Claude Code им пользоваться не может. Подробности и обжалование — "
                "на claude.ai/restricted. Команды без ИИ, диктовка и поиск в базе работают.")
    if "receive replies" in low or "verif" in low:
        return ("Аккаунт Claude сейчас не может получать ответы: Anthropic просит пройти проверку аккаунта "
                "(ссылка — в ответе Claude Code, обычно portal.anthropic.com/verify). После проверки всё заработает.")
    if "auth" in err or "login" in result.lower():
        return "Claude Code просит войти в аккаунт: выполните «claude» в терминале и войдите."
    # неизвестная ошибка — сам ответ Claude Code в журнал, иначе «подробности в mike.log» негде искать
    print("[Claude Code: ошибка]", (stdout or "")[-1500:])
    return f"Claude вернул ошибку. Подробности — в журнале {LOG_PATH}."


def find_claude() -> str:
    path = shutil.which("claude")
    if path:
        return path
    for p in (
        os.path.expandvars(r"%USERPROFILE%\.local\bin\claude.exe"),
        os.path.expandvars(r"%APPDATA%\npm\claude.cmd"),
    ):
        if os.path.exists(p):
            return p
    return ""


# ---------- экономия токенов ----------
# Mike не нужен полный Claude Code для ответа на вопрос: своя короткая инструкция вместо огромной
# системной, без навыков/плагинов и MCP-серверов, инструменты — только когда нужны.
# Замер: простой вопрос — 45 700 токенов контекста «как было» против ~1 300 так.
EMPTY_MCP = os.path.join(features.CACHE, "empty_mcp.json")


with open(EMPTY_MCP, "w", encoding="utf-8") as _f:
    json.dump({"mcpServers": {}}, _f)


def lean_args(system: str, tools: str = "") -> list:
    args = ["--system-prompt", system, "--tools", tools, "--strict-mcp-config", "--mcp-config", EMPTY_MCP,
            "--disable-slash-commands"]
    if tools:
        args += ["--allowedTools", tools]
    return args


def needs_web(text: str) -> bool:
    """Веб-поиск только для свежих данных: новости, курсы, цены, события. Иначе — без инструментов."""
    t = text.lower()
    return any(w in t for w in config.WEB_HINTS)


def needs_integration(text: str) -> bool:
    """Вопрос про ваши сервисы — подключать коннекторы claude.ai только к таким вопросам."""
    return bool(re.search(config.INTEGRATION_PATTERN, text.lower()))


def context_tokens(data: dict) -> int:
    u = data.get("usage", {}) or {}
    return int(u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0))
