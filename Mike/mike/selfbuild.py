"""Mike создаёт себе новую возможность: «Майк, создай себе возможность …».

Как это устроено (ничего не ставится без вашего «да»):
1. Выбранная модель пишет плагин на Python (TRIGGERS, run(text), TESTS).
2. Проверка кода: разрешённые модули, запрет eval/exec/удаления файлов и т. п.; опасное помечается в отчёте.
3. До запуска TESTS Mike показывает полный код и риски и отдельно спрашивает разрешение на выполнение.
4. После разрешения тесты идут в отдельном процессе Python (-I, временная папка, таймаут), но с правами пользователя Windows.
5. Mike показывает код, найденные риски и результат тестов и отдельно спрашивает «установить?».
6. «да» — файл копируется в mike/plugins/, прежняя версия — в mike/plugins/_архив/; «откати возможность …» — вернуть
   прежнюю, «удали возможность …» — убрать (тоже в архив). Журнал — mike/plugins/_журнал.md.
"""
import ast
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import plugins

ARCHIVE = "_архив"
LOG = "_журнал.md"
TEST_TIMEOUT = 20
MAX_PLUGIN_CHARS = 16_000
FIX_ATTEMPTS = 2     # сколько раз отдать модели ошибки проверки и тестов на исправление

# модули, которые плагину можно импортировать без предупреждения
SAFE_MODULES = {"datetime", "time", "math", "random", "re", "json", "statistics", "calendar", "string",
                "textwrap", "collections", "itertools", "functools", "decimal", "fractions", "uuid",
                "webbrowser", "urllib.parse", "html", "unicodedata", "locale"}
# можно, но с пометкой в отчёте: доступ к ПК, сети или программам
RISKY_MODULES = {"os", "os.path", "subprocess", "shutil", "pathlib", "requests", "urllib", "urllib.request",
                 "socket", "ctypes", "winreg", "keyboard", "psutil", "pyperclip", "glob", "http", "http.client"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "globals", "locals", "vars", "breakpoint", "input"}
# опасные вызовы модулей: удаление, системные команды, завершение процессов
FORBIDDEN_ATTRS = {"remove", "unlink", "rmdir", "rmtree", "removedirs", "system", "kill", "_exit", "startfile",
                   "terminate", "popen", "chmod", "chown", "rename", "replace", "move"}
GUARDED_OWNERS = {"os", "shutil", "subprocess", "psutil", "pathlib", "Path", "sys"}
# команды оболочки и запуск процессов «строкой» — всегда ошибка, не риск
SHELL_CALLS = {"system", "popen", "getoutput", "getstatusoutput", "startfile", "execv", "execve", "execl", "execlp",
               "execvp", "spawnl", "spawnv", "spawnve"}
SUBPROCESS_CALLS = {"run", "call", "check_call", "check_output", "Popen"}
# программы, которые нельзя запускать даже списком аргументов: оболочки и системные утилиты
SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "wsl", "wscript", "cscript", "mshta", "rundll32", "reg",
          "regedit", "schtasks", "del", "rd", "rmdir", "format", "shutdown", "taskkill", "bcdedit", "diskpart",
          "vssadmin", "icacls", "takeown", "cipher", "sc", "net", "netsh"}
# что сказать вслух перед «установить?»: модуль → к чему плагин получит доступ
RISK_WORDS = {"os": "файлы", "os.path": "файлы", "shutil": "файлы", "pathlib": "файлы", "glob": "файлы",
              "subprocess": "запуск программ", "requests": "интернет", "urllib": "интернет",
              "urllib.request": "интернет", "socket": "интернет", "http": "интернет", "http.client": "интернет",
              "ctypes": "система Windows", "winreg": "реестр Windows", "keyboard": "клавиатура",
              "psutil": "процессы", "pyperclip": "буфер обмена"}

SYSTEM = (
    "Ты пишешь плагин для голосового ассистента Mike (Windows, Python 3.11+). Отвечай ТОЛЬКО кодом Python в одном "
    "блоке ```python ... ```, без пояснений вокруг.\n"
    "Перед проектированием выбери минимальный тип расширения: обычный повторяемый сценарий — skill, "
    "новая команда с логикой — плагин TRIGGERS/run/TESTS, подключение сервиса — существующий MCP-коннектор. "
    "Не дублируй уже имеющиеся команды и коннекторы. Не создавай новый API-клиент и не проси хранить секреты в коде; "
    "если нужен доступ или ключ, объясни это в отчёте и жди явного решения пользователя.\n"
    "Требования к файлу:\n"
    "- первая строка — докстринг: что делает плагин, по-русски, одним предложением;\n"
    "- TRIGGERS = [...] — 2–6 фраз по-русски, как их скажет человек (без слова «Майк»); для фраз с переменной частью — "
    "строка «re:<регулярное выражение>» по нормализованному тексту: строчные буквы, ё→е, без знаков препинания;\n"
    "- def run(text: str) -> str — text — исходная фраза; вернуть короткий ответ для озвучки по-русски "
    "(1–2 предложения); исключения ловить и отвечать понятным текстом;\n"
    "- TESTS = [(\"фраза\", \"подстрока, которая должна быть в ответе\" или None)] — 2–5 проверок, которые проходят "
    "без интернета и не меняют ничего на компьютере;\n"
    "- тесты должны проверять только чистую логику. Никогда не открывай сайты, не читай и не записывай файлы, "
    "не запускай программы и не отправляй данные в TESTS;\n"
    "- только стандартная библиотека; сеть, файлы и запуск программ — только если без них задачу не решить, "
    "и тогда с таймаутами; никогда не удаляй файлы, не выключай ПК, не трогай реестр, не отправляй данные наружу "
    "без явной просьбы в задаче;\n"
    "- не используй eval, exec, __import__, os.system, input().")

_TEST_RUNNER = r'''
import contextlib, importlib.util, io, json, sys

class LimitedBuffer(io.StringIO):
    LIMIT = 16384
    def write(self, value):
        value = str(value)
        remaining = max(0, self.LIMIT - self.tell())
        if remaining:
            super().write(value[:remaining])
        return len(value)

path = sys.argv[1]
spec = importlib.util.spec_from_file_location("candidate", path)
mod = importlib.util.module_from_spec(spec)
out = {"ok": False, "tests": [], "error": ""}
stdout_buffer, stderr_buffer = LimitedBuffer(), LimitedBuffer()
try:
    with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
        spec.loader.exec_module(mod)
        trig, run, tests = getattr(mod, "TRIGGERS", None), getattr(mod, "run", None), getattr(mod, "TESTS", [])
        if (not isinstance(trig, (list, tuple)) or not trig or len(trig) > 50
                or any(not isinstance(t, str) or not t.strip() for t in trig) or not callable(run)):
            raise ValueError("нужны TRIGGERS = [...] и функция run(text)")
        if not isinstance(tests, (list, tuple)):
            raise ValueError("TESTS должен быть списком пар (фраза, ожидаемый ответ)")
        out["triggers"] = list(trig)
        for pair in list(tests)[:8]:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError("каждый тест должен содержать фразу и ожидаемый ответ")
            phrase, want = pair
            if not isinstance(phrase, str) or not phrase.strip() or (want is not None and not isinstance(want, str)):
                raise ValueError("неверный формат фразы или ожидаемого ответа")
            try:
                result = run(phrase)
                ok = isinstance(result, str) and (want is None or want.lower() in result.lower())
                out["tests"].append({"phrase": phrase[:100], "reply": str(result)[:200], "ok": ok})
            except Exception as exc:
                out["tests"].append({"phrase": phrase[:100], "reply": f"{type(exc).__name__}: {exc}"[:200], "ok": False})
        out["ok"] = bool(out["tests"]) and all(item["ok"] for item in out["tests"])
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:300]
print("@@RESULT@@" + json.dumps(out, ensure_ascii=False))
'''


def plugins_dir() -> str:
    return plugins.PLUGINS_DIR


def slug(name: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", name.lower().replace("ё", "е")).strip()
    s = re.sub(r"\s+", "_", s)[:40].strip("_")
    return s or "возможность"


def extract_code(raw: str) -> str:
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw or "", re.S)
    return (m.group(1) if m else (raw or "")).strip() + "\n"


def review(code: str) -> dict:
    """Статическая проверка кода. {"errors": [...] — нельзя ставить, "risks": [...] — показать человеку}."""
    errors, risks = [], []
    if len(code) > MAX_PLUGIN_CHARS:
        return {"errors": [f"код плагина длиннее лимита проверки ({MAX_PLUGIN_CHARS} символов)"], "risks": []}
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {"errors": [f"синтаксическая ошибка в строке {e.lineno}: {e.msg}"], "risks": []}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    # псевдонимы: «import shutil as s» → s = shutil; «from os import remove as r» → r = os.remove
    mod_alias, func_alias = {}, {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                mod_alias[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                func_alias[a.asname or a.name] = (node.module, a.name)
                if node.module.split(".")[0] == "os" and a.name == "path":
                    mod_alias[a.asname or a.name] = "os.path"

    def owner(value):
        """Какому модулю принадлежит x в x.attr (с учётом псевдонимов): «os», «shutil»… или None."""
        if isinstance(value, ast.Name):
            if value.id in mod_alias:
                return mod_alias[value.id].split(".")[0]
            if value.id in func_alias:                 # from pathlib import Path → Path
                return func_alias[value.id][1]
            return value.id if value.id in GUARDED_OWNERS else None
        if isinstance(value, ast.Attribute):           # os.path.x → os
            return owner(value.value)
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):   # Path("a").unlink() → Path
            return owner(value.func)
        return None

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                root = m.split(".")[0]
                if m in SAFE_MODULES or root in SAFE_MODULES:
                    continue
                if m in RISKY_MODULES or root in RISKY_MODULES:
                    risks.append(f"использует модуль {m} (доступ к компьютеру, файлам или сети)")
                else:
                    errors.append(f"модуль {m} не из стандартного набора — не ставлю")
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in GUARDED_OWNERS:
                for a in node.names:
                    if a.name in FORBIDDEN_ATTRS or a.name in SHELL_CALLS or a.name == "*":
                        errors.append(f"импорт {node.module}.{a.name} запрещён (удаление, системные команды)")
        elif isinstance(node, ast.Call):
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else ""
            if fname in FORBIDDEN_CALLS:
                errors.append(f"вызов {fname}() запрещён")
            if fname in ("setattr", "delattr"):
                errors.append(f"вызов {fname}() запрещён")
            if fname == "getattr":
                attr = node.args[1] if len(node.args) > 1 else None
                if not (isinstance(attr, ast.Constant) and isinstance(attr.value, str)):
                    errors.append("getattr() с вычисляемым именем запрещён")
                elif attr.value in FORBIDDEN_ATTRS or attr.value in SHELL_CALLS or attr.value.startswith("__"):
                    errors.append(f"getattr(…, «{attr.value}») запрещён")
            # запуск команд: subprocess.run(...), from subprocess import run → run(...)
            call_mod, call_name = None, None
            if isinstance(f, ast.Attribute):
                call_mod, call_name = owner(f.value), f.attr
            elif fname in func_alias:
                call_mod, call_name = func_alias[fname][0].split(".")[0], func_alias[fname][1]
            if call_mod == "subprocess" and call_name in SUBPROCESS_CALLS:
                if any(k.arg == "shell" and not (isinstance(k.value, ast.Constant) and k.value.value is False)
                       for k in node.keywords):
                    errors.append(f"subprocess.{call_name}(shell=True) запрещён (команды оболочки)")
                cmd = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "args"), None)
                if isinstance(cmd, (ast.Constant, ast.JoinedStr, ast.BinOp)):
                    errors.append(f"subprocess.{call_name}() со строкой-командой запрещён — только список аргументов")
                elif isinstance(cmd, (ast.List, ast.Tuple)) and cmd.elts and isinstance(cmd.elts[0], ast.Constant) \
                        and os.path.basename(str(cmd.elts[0].value)).lower().removesuffix(".exe") in SHELLS:
                    errors.append(f"запуск командной оболочки {cmd.elts[0].value} запрещён")
            if isinstance(f, ast.Name) and f.id == "open":
                mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
                if isinstance(mode, ast.Constant) and any(c in str(mode.value) for c in "wax+"):
                    risks.append("пишет в файл")
        elif isinstance(node, ast.Name) and node.id in func_alias:
            mod, attr = func_alias[node.id]
            if mod.split(".")[0] in GUARDED_OWNERS and (attr in FORBIDDEN_ATTRS or attr in SHELL_CALLS):
                errors.append(f"{mod}.{attr} запрещён (удаление, завершение процессов, системные команды)")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr not in ("__name__", "__doc__"):
                errors.append(f"обращение к служебному атрибуту {node.attr} запрещено")
            if node.attr in ("unlink", "rmdir", "rmtree"):
                errors.append(f"вызов .{node.attr}() запрещён (удаление файлов)")
            own = owner(node.value)
            if own in GUARDED_OWNERS and (node.attr in FORBIDDEN_ATTRS or node.attr in SHELL_CALLS):
                errors.append(f"{own}.{node.attr} запрещён (удаление, завершение процессов, системные команды)")
    for need in ("TRIGGERS", "run"):
        if need not in names and not any(isinstance(n, ast.FunctionDef) and n.name == need for n in tree.body):
            errors.append(f"нет {need}")
    return {"errors": sorted(set(errors)), "risks": sorted(set(risks))}


_SECRET_ENV_NAMES = re.compile(
    r"(?:^|_)(?:API_KEY|ACCESS_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|"
    r"CREDENTIALS?|AUTHORIZATION|COOKIE|SESSION|DATABASE_URL|DB_URL|REDIS_URL|"
    r"MONGO_URL|BROKER_URL)(?:_|$)",
    re.I,
)
_SENSITIVE_ENV_PREFIX = re.compile(r"^(?:ANTHROPIC|CLAUDE|TELEGRAM|FISH|OPENAI)(?:_|$)", re.I)
_SENSITIVE_ENV_EXACT = {
    "SSH_AUTH_SOCK", "SSH_AGENT_PID", "GIT_ASKPASS", "GIT_CREDENTIAL_HELPER",
    "GOOGLE_APPLICATION_CREDENTIALS", "AWS_SHARED_CREDENTIALS_FILE",
    "AWS_CONFIG_FILE", "AZURE_CONFIG_DIR", "DOCKER_CONFIG", "KUBECONFIG",
}


def _sandbox_environment(environ=None) -> dict:
    """Передавать в тестовый подпроцесс только несекретные переменные окружения."""
    source = os.environ if environ is None else environ
    safe = {}
    for key, value in source.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        if (_SENSITIVE_ENV_PREFIX.search(key) or _SECRET_ENV_NAMES.search(key)
                or key.upper() in _SENSITIVE_ENV_EXACT):
            continue
        safe[key] = value
    return safe


def sandbox_test(code: str) -> dict:
    """Запустить плагин и TESTS в отдельном процессе с временной папкой и таймаутом (без изоляции прав Windows)."""
    if not isinstance(code, str) or len(code) > MAX_PLUGIN_CHARS:
        return {"ok": False, "tests": [], "error": "код плагина пустой или превышает допустимый размер"}
    work = tempfile.mkdtemp(prefix="mike-plugin-")
    path = os.path.join(work, "candidate.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    runner = os.path.join(work, "runner.py")
    with open(runner, "w", encoding="utf-8") as f:
        f.write(_TEST_RUNNER)
    env = _sandbox_environment()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        # -X utf8: при -I переменная PYTHONIOENCODING не действует, без него русский текст приходит кракозябрами
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", runner, path], cwd=work, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        line = next((x for x in (r.stdout or "").splitlines() if x.startswith("@@RESULT@@")), "")
        if not line:
            return {"ok": False, "tests": [], "error": ((r.stderr or r.stdout or "нет вывода").strip())[-300:]}
        try:
            result = json.loads(line[len("@@RESULT@@"):])
        except (json.JSONDecodeError, TypeError):
            return {"ok": False, "tests": [], "error": "worker вернул некорректный JSON"}
        if (not isinstance(result, dict) or not isinstance(result.get("ok"), bool)
                or not isinstance(result.get("tests"), list)
                or any(not isinstance(item, dict) or not isinstance(item.get("ok"), bool)
                       or not isinstance(item.get("phrase"), str)
                       or not isinstance(item.get("reply"), str)
                       for item in result["tests"])):
            return {"ok": False, "tests": [], "error": "worker вернул результат неверной структуры"}
        triggers = result.get("triggers", [])
        if (not isinstance(triggers, list)
                or any(not isinstance(item, str) or not item.strip() for item in triggers)):
            return {"ok": False, "tests": [], "error": "worker вернул некорректные триггеры"}
        result["triggers"] = triggers[:50]
        result["tests"] = [
            {"phrase": item["phrase"][:100], "reply": item["reply"][:200], "ok": item["ok"]}
            for item in result["tests"][:8]
        ]
        if not isinstance(result.get("error", ""), str):
            result["error"] = "worker сообщил некорректную ошибку"
        result["ok"] = bool(result["ok"] and result["tests"] and all(item["ok"] for item in result["tests"]))
        return result
    except subprocess.TimeoutExpired:
        return {"ok": False, "tests": [], "error": f"плагин не уложился в {TEST_TIMEOUT} с (завис?)"}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def conflicts(triggers: list, is_taken, own: str = "") -> list:
    """Фразы-триггеры, которые уже заняты другими командами Mike (is_taken(phrase, own) -> название или None).
    Прежняя версия этого же плагина (own) конфликтом не считается: её и заменяем."""
    out = []
    for t in triggers:
        if str(t).startswith("re:"):
            continue
        who = is_taken(str(t), own)
        if who:
            out.append(f"«{t}» — уже {who}")
    return out


def spoken_risks(rev: dict) -> str:
    """Короткая фраза о рисках — Mike произносит её перед «установить?»."""
    words = []
    for r in rev.get("risks", []):
        m = re.match(r"использует модуль (\S+)", r)
        w = RISK_WORDS.get(m.group(1), RISK_WORDS.get(m.group(1).split(".")[0], "компьютер")) if m else \
            ("запись в файлы" if r == "пишет в файл" else "")
        if w and w not in words:
            words.append(w)
    return ("Внимание: плагину нужен доступ — " + ", ".join(words) + ".") if words else ""


def _attempt(request: str, generate, extra: str = "", test_approval=None) -> tuple:
    raw = generate(SYSTEM, f"Задача: {request}\nИмя плагина (для файла): {slug(request)}" + extra)
    code = extract_code(raw)
    rev = review(code)
    if rev["errors"]:
        test = {"ok": False, "tests": [], "error": "не запускал: код не прошёл проверку"}
    elif not test_approval or not test_approval(code, rev):
        test = {"ok": False, "tests": [], "error": "не запускал: нет разрешения на выполнение",
                "approval_denied": True}
    else:
        test = sandbox_test(code)
    return code, rev, test


def _problems(rev: dict, test: dict) -> str:
    lines = [f"- проверка кода: {e}" for e in rev["errors"]]
    if test.get("error") and not rev["errors"]:
        lines.append(f"- запуск: {test['error']}")
    lines += [f"- тест «{t['phrase']}» → {t['reply']}" for t in test.get("tests", []) if not t["ok"]]
    return "\n".join(lines)


def build(request: str, generate, is_taken=lambda t, own="": None, *, test_approval=None) -> dict:
    """Полный цикл до установки: сгенерировать код и запускать его тесты только после разрешения.
    Не прошло проверку или тесты — ошибки возвращаются модели для исправления до FIX_ATTEMPTS раз.
    Возвращает {"name", "code", "review", "test", "conflicts", "ready", "attempts"}."""
    code, rev, test = _attempt(request, generate, test_approval=test_approval)
    attempts = 1
    while not test.get("approval_denied") and (rev["errors"] or not test.get("ok", False)) and attempts <= FIX_ATTEMPTS:
        attempts += 1
        code, rev, test = _attempt(request, generate, "\n\nПрошлая версия не прошла проверку:\n"
                                   + _problems(rev, test) + "\n\nПрошлый код:\n```python\n" + code + "```\n"
                                   "Исправь и верни весь файл заново.", test_approval=test_approval)
        if test.get("approval_denied"):
            break
    clash = conflicts(test.get("triggers", []), is_taken, slug(request)) if test.get("triggers") else []
    return {"name": slug(request), "request": request, "code": code, "review": rev, "test": test,
            "conflicts": clash, "ready": not rev["errors"] and test.get("ok", False), "attempts": attempts}


def describe(res: dict) -> str:
    """Отчёт для окна: код, риски, тесты, что дальше."""
    lines = [f"**Новая возможность «{res['name']}»** — {res['request']}", "", "```python", res["code"].rstrip(), "```", ""]
    rev, test = res["review"], res["test"]
    if rev["errors"]:
        lines.append("**Не прошла проверку кода:** " + "; ".join(rev["errors"]))
    if rev["risks"]:
        lines.append("**Обратите внимание:** " + "; ".join(rev["risks"]))
    if test.get("error"):
        lines.append(f"**Тестовый запуск:** {test['error']}")
    for t in test.get("tests", []):
        lines.append(f"{'✓' if t['ok'] else '✗'} «{t['phrase']}» → {t['reply']}")
    if res["conflicts"]:
        lines.append("**Фразы уже заняты (сработают старые команды):** " + "; ".join(res["conflicts"]))
    if res.get("attempts", 1) > 1:
        lines.append(f"Модель исправляла код по ошибкам проверки и тестов: попыток — {res['attempts']}.")
    lines.append("")
    lines.append("Установить? Скажите «да» или «нет»." if res["ready"] else
                 ("Тест не запускал и устанавливать не буду без отдельного разрешения на проверку." if test.get("approval_denied")
                  else "Ставить не предлагаю. Скажите «создай себе возможность …» ещё раз, уточнив задачу."))
    return "\n".join(lines)


def _log(text: str):
    with open(os.path.join(plugins_dir(), LOG), "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%d.%m.%Y %H:%M} — {text}\n")


def install(res: dict) -> str:
    """Поставить проверенный плагин. Прежняя версия (если была) уходит в архив — «откати» её вернёт."""
    d = plugins_dir()
    os.makedirs(os.path.join(d, ARCHIVE), exist_ok=True)
    path = os.path.join(d, res["name"] + ".py")
    if os.path.exists(path):
        shutil.copy2(path, os.path.join(d, ARCHIVE, f"{res['name']}.{dt.datetime.now():%Y%m%d-%H%M%S}.py"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(res["code"])
    _log(f"установлена «{res['name']}»: {res['request']}")
    plugins.reload()
    return path


def _archived(name: str) -> list:
    a = os.path.join(plugins_dir(), ARCHIVE)
    if not os.path.isdir(a):
        return []
    return sorted(f for f in os.listdir(a) if f.startswith(name + ".") and f.endswith(".py"))


def find_installed(name: str) -> str:
    """Имя установленного плагина по произнесённому («погода в токио» → «погода_в_токио»)."""
    import difflib
    s = slug(name)
    names = [os.path.splitext(f)[0] for f in os.listdir(plugins_dir())
             if f.endswith(".py") and not f.startswith(("_", "."))] if os.path.isdir(plugins_dir()) else []
    if s in names:
        return s
    hit = difflib.get_close_matches(s, names, n=1, cutoff=0.6)
    if hit:
        return hit[0]
    part = [n for n in names if s in n.split("_")]      # «кубик» → «бросать_кубик», если такой один
    return part[0] if len(part) == 1 else ""


def rollback(name: str) -> str:
    """Вернуть предыдущую версию плагина (текущая тоже уходит в архив)."""
    name = find_installed(name) or slug(name)
    old = _archived(name)
    if not old:
        return f"У «{name}» нет прежней версии."
    d = plugins_dir()
    cur = os.path.join(d, name + ".py")
    if os.path.exists(cur):
        shutil.move(cur, os.path.join(d, ARCHIVE, f"{name}.{dt.datetime.now():%Y%m%d-%H%M%S}.откат.py"))
    shutil.copy2(os.path.join(d, ARCHIVE, old[-1]), cur)
    os.remove(os.path.join(d, ARCHIVE, old[-1]))   # из архива — ровно ту копию, что вернули на место
    _log(f"откат «{name}» к версии {old[-1]}")
    plugins.reload()
    return f"Вернул прежнюю версию «{name}»."


def remove(name: str) -> str:
    found = find_installed(name)
    if not found:
        return f"Не нашёл возможность «{name}»."
    d = plugins_dir()
    os.makedirs(os.path.join(d, ARCHIVE), exist_ok=True)
    shutil.move(os.path.join(d, found + ".py"), os.path.join(d, ARCHIVE, f"{found}.{dt.datetime.now():%Y%m%d-%H%M%S}.удалён.py"))
    _log(f"удалена «{found}»")
    plugins.reload()
    return f"Убрал возможность «{found}». Копия — в mike\\plugins\\{ARCHIVE}."
