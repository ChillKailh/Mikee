"""Плагины Mike: свои команды управления ПК без правки кода Mike.

Положите файл в папку mike/plugins/ и скажите «Майк, обнови плагины» (или перезапустите Mike).

• Python (`*.py`):
      TRIGGERS = ["подбрось монетку", "кинь монетку"]
      def run(text):          # text — исходная фраза
          return "Орёл."      # что сказать (пустая строка — молча)
  • «re:» поддерживает ограниченное подмножество regex: без +, *, {…}, |, вложенных групп,
    lookaround и backreferences; допустимы простые литералы и один необязательный ?-элемент/группа.
• PowerShell (`*.ps1`): имя файла — фраза-команда («почисти_temp.ps1» → «почисти temp»).
  Первая строка вывода скрипта — ответ Mike.

Файлы, имя которых начинается с «_», не загружаются (так можно выключить плагин).
Плагин выполняется с правами Mike — кладите только то, чему доверяете. Каждый прямой запуск просит разовое подтверждение; запуск из навыка разрешён только после просмотра и сохранения конкретного плана. При обновлении Python-плагинов TRIGGERS проверяется статически; код плагина выполняется в отдельном worker только при вызове. Верхнеуровневые побочные действия всё равно лучше не использовать.
"""
import difflib
import ast
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading

import config
import tool_registry

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGINS_DIR = getattr(config, "PLUGINS_DIR", os.path.join(HERE, "plugins"))
MATCH_THRESHOLD = 0.88
MAX_PLUGIN_BYTES = 100_000

_plugins = None   # {имя: {"triggers": [...], "ps1": путь | None, "path": путь | None}}
_errors = []

_STATE_LOCK = threading.RLock()
_RELOAD_LOCK = threading.Lock()
_REAL_SUBPROCESS_RUN = subprocess.run


def norm(s: str) -> str:
    s = re.sub(r"[^\w\s]", " ", s.lower().replace("ё", "е"))
    return re.sub(r"\s+", " ", s).strip()


def _is_link_or_junction(path):
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _has_link_component(path):
    """Reject plugin folders reached through symlinks/junctions."""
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


def _regex_trigger_is_safe(pattern: str) -> bool:
    """Allow a deliberately small regex subset to avoid backtracking blowups."""
    if re.search(r"\\[1-9]|\(\?[=!<]|\||[+*{}]", pattern) or pattern.count("?") > 1:
        return False
    depth = 0
    escaped = False
    for char in pattern:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "(":
            if depth:
                return False
            depth = 1
        elif char == ")":
            if not depth:
                return False
            depth = 0
        elif char == "?" and depth:
            # Optional quantifier inside a group is excluded; a trailing ? on
            # the closed group remains allowed (e.g. "( phrase)?").
            return False
    return depth == 0 and not escaped


def _load_py(path: str):
    """Read plugin metadata statically; do not execute plugin top-level code in Mike."""
    if os.path.getsize(path) > MAX_PLUGIN_BYTES:
        raise ValueError(f"плагин превышает {MAX_PLUGIN_BYTES} байт")
    with open(path, encoding="utf-8-sig") as f:
        source = f.read(MAX_PLUGIN_BYTES + 1)
    if len(source.encode("utf-8")) > MAX_PLUGIN_BYTES:
        raise ValueError(f"плагин превышает {MAX_PLUGIN_BYTES} байт")
    tree = ast.parse(source, filename=path)
    triggers_value = None
    has_run = False
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == "TRIGGERS" for target in targets):
                try:
                    triggers_value = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    triggers_value = None
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "run":
            has_run = True
    if not isinstance(triggers_value, (list, tuple)) or not triggers_value or len(triggers_value) > 50 or not has_run:
        raise ValueError("нужны статические TRIGGERS = [...] и функция run(text)")
    if any(not isinstance(trigger, str) or not trigger.strip() or len(trigger) > 200 for trigger in triggers_value):
        raise ValueError("триггеры должны быть строками до 200 символов")
    triggers = list(triggers_value)
    for trigger in triggers:
        if trigger.startswith("re:"):
            try:
                re.compile(trigger[3:])
            except re.error as exc:
                raise ValueError("некорректное регулярное выражение в trigger") from exc
            if not _regex_trigger_is_safe(trigger[3:]):
                raise ValueError("небезопасное регулярное выражение в trigger")
    return {"triggers": triggers, "ps1": None, "path": path}

def _safe_plugin_path(path):
    """Проверить путь плагина повторно непосредственно перед запуском."""
    root = os.path.realpath(PLUGINS_DIR)
    candidate = os.path.abspath(path)
    if _has_link_component(candidate) or not os.path.isfile(candidate):
        raise ValueError("путь плагина недоступен или содержит ссылку")
    real = os.path.realpath(candidate)
    try:
        if os.path.commonpath([root, real]) != root:
            raise ValueError("плагин находится вне каталога")
    except ValueError as exc:
        raise ValueError("плагин находится вне каталога") from exc
    if os.path.getsize(real) > MAX_PLUGIN_BYTES:
        raise ValueError(f"плагин превышает {MAX_PLUGIN_BYTES} байт")
    return real


def reload() -> tuple:
    """Загрузить папку заново. Возвращает (загруженные, с ошибкой).

    Сборка выполняется отдельно от опубликованного registry: readers не видят
    частично загруженный набор во время обновления.
    """
    global _plugins, _errors
    with _RELOAD_LOCK:
        loaded_plugins, errors = {}, []
        if _has_link_component(PLUGINS_DIR):
            errors.append("plugins_dir")
        else:
            try:
                os.makedirs(PLUGINS_DIR, exist_ok=True)
                filenames = sorted(os.listdir(PLUGINS_DIR))
            except OSError as exc:
                errors.append("plugins_dir")
                print(f"каталог плагинов недоступен: {type(exc).__name__}")
                filenames = []
            if not errors:
                for fn in filenames:
                    path = os.path.join(PLUGINS_DIR, fn)
                    name, ext = os.path.splitext(fn)
                    if fn.startswith(("_", ".")) or _is_link_or_junction(path) or not os.path.isfile(path):
                        continue
                    try:
                        if ext in (".py", ".ps1") and os.path.getsize(path) > MAX_PLUGIN_BYTES:
                            raise ValueError(f"плагин превышает {MAX_PLUGIN_BYTES} байт")
                        if ext == ".py":
                            loaded_plugins[name] = _load_py(path)
                        elif ext == ".ps1":
                            loaded_plugins[name] = {"triggers": [name.replace("_", " ")], "run": None, "ps1": path}
                    except Exception as exc:
                        print(f"плагин {fn}: {type(exc).__name__}: {exc}")
                        errors.append(name)
        with _STATE_LOCK:
            _plugins, _errors = loaded_plugins, errors
            return list(_plugins), list(_errors)

def all_plugins() -> dict:
    global _plugins
    with _STATE_LOCK:
        if _plugins is not None:
            return _plugins
    reload()
    with _STATE_LOCK:
        return _plugins or {}


def errors() -> list:
    """Список имён плагинов, не прошедших последнюю загрузку."""
    all_plugins()
    with _STATE_LOCK:
        return list(_errors)


def _validate_plugin_name(name: str) -> str:
    if (not isinstance(name, str) or not name.strip() or len(name) > 120
            or name.startswith(("_", ".")) or "/" in name or "\\" in name or ".." in name
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise ValueError("некорректное имя плагина")
    return name.strip()


def list_all() -> list:
    """Метаданные всех включённых и выключенных плагинов без исполнения кода."""
    enabled_map = all_plugins()
    if _has_link_component(PLUGINS_DIR):
        return []
    try:
        filenames = sorted(os.listdir(PLUGINS_DIR))
    except OSError:
        return []
    items = []
    for fn in filenames:
        path = os.path.join(PLUGINS_DIR, fn)
        base, ext = os.path.splitext(fn)
        if ext not in (".py", ".ps1") or fn.startswith(".") or _is_link_or_junction(path) or not os.path.isfile(path):
            continue
        enabled = not fn.startswith("_")
        clean_name = base if enabled else base.lstrip("_")
        if not clean_name:
            continue
        info = enabled_map.get(clean_name) if enabled else None
        items.append({
            "name": clean_name,
            "kind": "ps1" if ext == ".ps1" else "py",
            "enabled": enabled and info is not None,
            "triggers": list(info["triggers"]) if info else [],
            "fingerprint": execution_fingerprint(clean_name) if (enabled and info is not None) else None,
        })
    return items


def set_enabled(name: str, enabled: bool) -> bool:
    """Включить или отключить плагин безопасным переименованием с префиксом «_»."""
    clean = _validate_plugin_name(name)
    if _has_link_component(PLUGINS_DIR):
        raise ValueError("каталог плагинов недоступен или содержит ссылку")
    root = os.path.realpath(PLUGINS_DIR)
    for ext in (".py", ".ps1"):
        active_path = os.path.join(PLUGINS_DIR, clean + ext)
        disabled_path = os.path.join(PLUGINS_DIR, "_" + clean + ext)
        src_path = disabled_path if enabled else active_path
        dst_path = active_path if enabled else disabled_path
        if not os.path.lexists(src_path):
            continue
        if _is_link_or_junction(src_path) or not os.path.isfile(src_path):
            raise ValueError("файл плагина недоступен или является ссылкой")
        if os.path.lexists(dst_path):
            raise ValueError("целевой файл плагина уже существует")
        if os.path.commonpath([root, os.path.realpath(src_path)]) != root:
            raise ValueError("плагин находится вне каталога")
        os.replace(src_path, dst_path)
        reload()
        return True
    return False


def remove(name: str, explicit_consent: bool = False) -> bool:
    """Удалить файл плагина после проверки общего ToolRegistry (fail-closed)."""
    clean = _validate_plugin_name(name)
    descriptor = tool_registry.ToolDescriptor(
        "plugin.delete", "plugin", "destructive", title="Удаление плагина",
        description=f"Удалить файл плагина «{clean[:80]}».",
    )
    decision = tool_registry.PERMISSIONS.evaluate_descriptor(
        descriptor, explicit_consent=explicit_consent,
    )
    if not decision.authorized:
        return False
    if _has_link_component(PLUGINS_DIR):
        raise ValueError("каталог плагинов недоступен или содержит ссылку")
    root = os.path.realpath(PLUGINS_DIR)
    for prefix in ("", "_"):
        for ext in (".py", ".ps1"):
            candidate = os.path.join(PLUGINS_DIR, prefix + clean + ext)
            if not os.path.lexists(candidate):
                continue
            if _is_link_or_junction(candidate) or not os.path.isfile(candidate):
                raise ValueError("файл плагина недоступен или является ссылкой")
            if os.path.commonpath([root, os.path.realpath(candidate)]) != root:
                raise ValueError("плагин находится вне каталога")
            os.remove(candidate)
            reload()
            return True
    return False


def _terminate_process_tree(proc):
    """Завершить дерево дочерних процессов плагина при таймауте."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=2)
    except Exception:
        pass


def _run_subprocess_bounded(cmd, *, input_text=None, timeout=30, env=None, cwd=None):
    """Запустить внешний процесс с завершением дерева процессов при таймауте."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if subprocess.run is not _REAL_SUBPROCESS_RUN:
        kwargs = {
            "capture_output": True, "text": True, "encoding": "utf-8",
            "errors": "replace", "timeout": timeout, "creationflags": creationflags,
        }
        if input_text is not None:
            kwargs["input"] = input_text
        if env is not None:
            kwargs["env"] = env
        if cwd is not None:
            kwargs["cwd"] = cwd
        return subprocess.run(cmd, **kwargs)
    popen_kwargs = {
        "stdin": subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": env,
        "cwd": cwd,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = creationflags | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True
    with subprocess.Popen(cmd, **popen_kwargs) as proc:
        try:
            stdout, stderr = proc.communicate(input=input_text, timeout=timeout)
        except subprocess.TimeoutExpired:
            _terminate_process_tree(proc)
            raise
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def match(t: str, exclude=()):
    """Имя плагина для фразы или None. exclude — имена, которые не учитывать."""
    # Bound regex matching cost on free-form messages; long texts are not
    # treated as plugin commands.
    if not isinstance(t, str) or len(t) > 512:
        return None
    t = norm(t)
    if not t:
        return None
    best, best_r = None, 0.0
    for name, p in all_plugins().items():
        if name in exclude:
            continue
        for trig in p["triggers"]:
            if trig.startswith("re:"):
                try:
                    if re.fullmatch(trig[3:], t):
                        return name
                except re.error:
                    pass
                continue
            nt = norm(trig)
            r = 1.0 if t == nt else difflib.SequenceMatcher(None, t, nt).ratio()
            if r > best_r:
                best, best_r = name, r
    return best if best_r >= MATCH_THRESHOLD else None


def execution_fingerprint(name: str):
    """Текущий отпечаток файла плагина для привязки разрешения навыка к коду."""
    p = all_plugins().get(name)
    if not p:
        return None
    path = p.get("ps1") or p.get("path")
    if not path:
        return None
    try:
        path = _safe_plugin_path(path)
        digest = hashlib.sha256()
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except (OSError, ValueError):
        return None


def run(name: str, text: str = "", explicit_consent=False, expected_fingerprint=None) -> str:
    p = all_plugins().get(name)
    if not p:
        return f"Нет плагина «{name}»."
    descriptor = tool_registry.ToolDescriptor(
        "plugin.execute", "plugin", "system", title="Запуск плагина",
        description=f"Выполнить плагин «{str(name)[:80]}» с правами Mike.",
    )
    decision = tool_registry.PERMISSIONS.evaluate_descriptor(
        descriptor, explicit_consent=explicit_consent,
    )
    if not decision.authorized:
        return f"Плагин «{name}» не запущен: требуется подтверждение."
    if expected_fingerprint is not None and execution_fingerprint(name) != expected_fingerprint:
        return f"Плагин «{name}» изменился после подтверждения — запросите запуск ещё раз."
    try:
        if p["ps1"]:
            script_path = _safe_plugin_path(p["ps1"])
            r = _run_subprocess_bounded(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path],
                timeout=120,
            )
            out = (r.stdout or "").strip().splitlines()
            if r.returncode != 0:
                return f"Скрипт «{name}» завершился с ошибкой."
            return out[0][:300] if out else "Готово."
        # Python-плагин запускается в отдельном процессе: таймаут завершает worker,
        # а не оставляет зависший поток внутри Mike.
        plugin_path = _safe_plugin_path(p["path"])
        payload = json.dumps({"path": plugin_path, "root": os.path.realpath(PLUGINS_DIR), "text": text}, ensure_ascii=False)
        try:
            # The worker protocol is UTF-8: Russian command text must survive
            # both stdin encoding in the parent and stdout decoding in the worker.
            worker_env = os.environ.copy()
            worker_env["PYTHONIOENCODING"] = "utf-8"
            worker_env["PYTHONUTF8"] = "1"
            proc = _run_subprocess_bounded(
                [sys.executable, os.path.join(HERE, "plugin_runner.py")],
                input_text=payload,
                timeout=getattr(config, "PLUGIN_TIMEOUT", 30),
                env=worker_env,
                cwd=HERE,
            )
        except subprocess.TimeoutExpired:
            print(f"плагин {name}: таймаут {getattr(config, 'PLUGIN_TIMEOUT', 30)} с")
            return f"Плагин «{name}» не ответил вовремя."
        if proc.returncode != 0:
            print(f"плагин {name}: worker завершился с кодом {proc.returncode}")
            return f"Плагин «{name}» завершился с ошибкой."
        try:
            result = json.loads(proc.stdout)
        except (json.JSONDecodeError, TypeError):
            return f"Плагин «{name}» вернул некорректный результат."
        if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
            return f"Плагин «{name}» вернул некорректный результат."
        if not result.get("ok"):
            print(f"плагин {name}: {result.get('error', 'ошибка выполнения')}")
            return f"Плагин «{name}» не сработал."
        reply = result.get("result")
        return "" if reply is None else str(reply)[:4000]
    except Exception as e:
        print(f"плагин {name}: {type(e).__name__}: {e}")
        return f"Плагин «{name}» не сработал."
