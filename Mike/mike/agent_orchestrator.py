"""Единый ReAct / Native Tool-Calling оркестратор Mike (Ollama /api/chat tools + Repo Map AST + Context Compaction + MIKE.md)."""
import ast
import difflib
import json
import os
import re
import shlex
import subprocess
import sys

import checkpoints
import chrome_control
import computer_control
import local_llm
import performance
from tool_registry import ToolDescriptor, ToolRegistry

SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
    ".ruff_cache", ".pytest_cache", ".mypy_cache", "dist", "build", "cache",
})
PROJECT_INSTRUCTION_FILES = ("MIKE.md", "CLAUDE.md", ".mike/instructions.md")

_REGISTRY = ToolRegistry()


# ---------------------------------------------------------------------------
# 1. Инструкции проекта (MIKE.md / CLAUDE.md) и AST Repo Map
# ---------------------------------------------------------------------------

def load_project_instructions(project_root: str, *, max_chars: int = 4000) -> dict:
    """Найти и прочитать файл инструкций проекта (MIKE.md или CLAUDE.md)."""
    root = os.path.abspath(str(project_root or ""))
    if not root or not os.path.isdir(root):
        return {"found": False, "file": "", "content": ""}
    for rel in PROJECT_INSTRUCTION_FILES:
        full = os.path.join(root, rel)
        if os.path.isfile(full):
            try:
                with open(full, "r", encoding="utf-8", errors="replace") as f:
                    body = f.read(max_chars).strip()
                return {"found": True, "file": rel, "content": body}
            except OSError:
                continue
    return {"found": False, "file": "", "content": ""}


def _summarize_python_file(full_path: str) -> list:
    """Извлечь классы и сигнатуры функций Python-файла через AST без загрузки тела."""
    try:
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            tree = ast.parse(f.read(), filename=full_path)
    except Exception:
        return []
    symbols = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [
                n.name for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__")
            ][:8]
            m_str = f" ({', '.join(methods)})" if methods else ""
            symbols.append(f"class {node.name}{m_str}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.args][:5]
            symbols.append(f"def {node.name}({', '.join(args)})")
    return symbols[:16]


def build_repo_map(project_root: str, *, max_chars: int = 5500, max_files: int = 120) -> str:
    """Построить компактную AST-карту проекта для экономии контекста локальной модели (6 ГБ VRAM)."""
    root = os.path.abspath(str(project_root or ""))
    if not root or not os.path.isdir(root):
        return ""
    lines = [f"Карта проекта ({os.path.basename(root)}):"]
    total = len(lines[0])
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            if count >= max_files:
                break
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace("\\", "/")
            ext = os.path.splitext(fn)[1].lower()
            if ext == ".py":
                syms = _summarize_python_file(full)
                entry = f"- {rel}: " + "; ".join(syms) if syms else f"- {rel}"
            elif ext in (".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".json", ".toml", ".yaml", ".yml", ".md", ".ps1"):
                entry = f"- {rel}"
            else:
                continue
            if total + len(entry) + 1 > max_chars:
                lines.append("… (карта обрезана по лимиту контекста)")
                return "\n".join(lines)
            lines.append(entry)
            total += len(entry) + 1
            count += 1
        if count >= max_files:
            break
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. Авто-сжатие контекста (Context Compaction под 6 ГБ VRAM)
# ---------------------------------------------------------------------------

def compact_messages(messages: list, *, max_chars: int = 14000, keep_recent: int = 6) -> list:
    """Сжать старые ходы диалога, сохранив system-инструкции и последние сообщения."""
    if not messages:
        return []
    total_chars = sum(len(str(m.get("content") or "")) for m in messages)
    if total_chars <= max_chars or len(messages) <= keep_recent + 2:
        return list(messages)

    system_msgs = [m for m in messages if m.get("role") == "system"]
    non_system = [m for m in messages if m.get("role") != "system"]
    if len(non_system) <= keep_recent:
        return list(messages)

    old = non_system[:-keep_recent]
    recent = non_system[-keep_recent:]

    summary_lines = []
    for m in old:
        role = m.get("role", "user")
        txt = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
        if not txt:
            continue
        summary_lines.append(f"[{role}] {txt[:180]}")
    compact_text = "Краткая выжимка предыдущих шагов:\n" + "\n".join(summary_lines[-14:])
    compacted_msg = {"role": "system", "content": compact_text[:2800]}
    return system_msgs + [compacted_msg] + recent


# ---------------------------------------------------------------------------
# 3. Безопасные файловые операции проекта
# ---------------------------------------------------------------------------

def _safe_project_path(project_root: str, rel_or_abs: str) -> str:
    root_real = os.path.realpath(os.path.abspath(project_root))
    raw = str(rel_or_abs or "").strip()
    if not raw:
        raise ValueError("Пустой путь к файлу.")
    cand = raw if os.path.isabs(raw) else os.path.join(root_real, raw)
    target_real = os.path.realpath(os.path.abspath(cand))
    if os.path.commonpath([root_real, target_real]) != root_real:
        raise ValueError(f"Путь выходит за пределы проекта: {rel_or_abs}")
    return target_real


def _check_py_syntax(full_path: str) -> str:
    if not str(full_path).lower().endswith(".py") or not os.path.isfile(full_path):
        return ""
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            ast.parse(f.read(), filename=full_path)
        return ""
    except SyntaxError as exc:
        return f"SyntaxError {os.path.basename(full_path)}:{exc.lineno}: {exc.msg}"
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# 4. Каталог инструментов для Ollama Native Tool-Calling
# ---------------------------------------------------------------------------

ORCHESTRATOR_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_project_file",
            "description": "Прочитать фрагмент файла проекта по относительному пути.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Относительный путь файла в проекте"},
                    "start_line": {"type": "integer", "description": "Начальная строка (1-based)"},
                    "end_line": {"type": "integer", "description": "Конечная строка (1-based)"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_project",
            "description": "Найти текст или имя символа в файлах проекта.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Искомая подстрока"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_project_file",
            "description": "Изменить файл проекта (создаёт контрольную точку, проверяет синтаксис Python и возвращает diff).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Относительный путь файла"},
                    "old_text": {"type": "string", "description": "Точный заменяемый фрагмент (если пусто — перезапись content)"},
                    "new_text": {"type": "string", "description": "Новый текст фрагмента или всего файла"},
                },
                "required": ["path", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_project_tests",
            "description": "Запустить тесты проекта и вернуть код возврата и вывод ошибок.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Команда запуска тестов (опционально)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chrome_list_tabs",
            "description": "Получить список открытых вкладок Google Chrome через локальный CDP.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chrome_extract_text",
            "description": "Извлечь заголовок, URL и текст активной или указанной вкладки Chrome через CDP.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tab_id": {"type": "string", "description": "ID вкладки (опционально)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "uia_find_controls",
            "description": "Найти UI-элементы активного или указанного окна Windows через UI Automation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "window_title": {"type": "string", "description": "Заголовок окна"},
                    "control_name": {"type": "string", "description": "Фильтр по имени элемента"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "uia_click_control",
            "description": "Нажать кнопку или элемент окна Windows через UI Automation (требует разрешения).",
            "parameters": {
                "type": "object",
                "properties": {
                    "control_name": {"type": "string", "description": "Имя элемента UI"},
                    "window_title": {"type": "string", "description": "Заголовок окна"},
                },
                "required": ["control_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_playbooks",
            "description": "Найти проверенные локальные рецепты (playbooks) и уроки по программам и темам.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Название программы или темы"},
                },
                "required": ["query"],
            },
        },
    },
]

_MUTATING_TOOLS = frozenset({"edit_project_file", "run_project_tests", "uia_click_control"})


def _parse_fallback_tool_calls(content: str) -> list:
    """Если модель вернула вызов инструмента в тексте JSON (fallback для слабых квантизаций)."""
    text = str(content or "").strip()
    if not text or '"tool"' not in text:
        return []
    blocks = [text]
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE):
        blocks.append(m.group(1).strip())
    for chunk in blocks:
        try:
            obj = json.loads(chunk)
        except Exception:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            return [{"function": {"name": obj["tool"], "arguments": obj.get("arguments") or {}}}]
    return []


class AgentOrchestrator:
    """Единый ReAct-оркестратор Mike с нативным tool-calling, Repo Map, Context Compaction и циклом самоисправления."""

    def __init__(
        self,
        *,
        project_root: str = "",
        chat_fn=None,
        on_event=None,
        approval_fn=None,
        playbook_store=None,
        checkpoint_store_dir: str = None,
    ):
        self.project_root = os.path.abspath(project_root) if project_root else ""
        self.chat_fn = chat_fn or local_llm.chat
        self.on_event = on_event
        self.approval_fn = approval_fn
        self.playbook_store = playbook_store
        self.checkpoint_store_dir = checkpoint_store_dir

    def _emit(self, payload: dict):
        if self.on_event:
            try:
                self.on_event(payload)
            except Exception:
                pass

    def _authorize(self, tool_name: str, args: dict, *, allow_mutations: bool) -> tuple[bool, str]:
        if tool_name not in _MUTATING_TOOLS:
            return True, ""
        if self.approval_fn:
            try:
                ok = bool(self.approval_fn(tool_name, args))
                return (True, "") if ok else (False, f"Пользователь отклонил инструмент {tool_name}.")
            except Exception as exc:
                return False, f"Ошибка подтверждения: {exc}"
        desc = ToolDescriptor(
            name=f"orch.{tool_name}",
            origin="desktop" if tool_name.startswith("uia_") else "code_agent",
            effect="write",
            title=tool_name,
            auto_approve=False,
        )
        decision = _REGISTRY.evaluate_descriptor(desc, explicit_consent=bool(allow_mutations))
        return decision.authorized, decision.reason

    def _dispatch_tool(
        self,
        name: str,
        args: dict,
        *,
        allow_mutations: bool,
        diffs_out: list,
        checkpoints_out: list,
        test_command_default: str = "",
    ) -> dict:
        args = args if isinstance(args, dict) else {}
        ok_auth, reason = self._authorize(name, args, allow_mutations=allow_mutations)
        if not ok_auth:
            return {"ok": False, "requires_confirmation": True, "error": reason or "Требуется разрешение пользователя."}

        if name == "read_project_file":
            if not self.project_root:
                return {"ok": False, "error": "Папка проекта не выбрана."}
            try:
                full = _safe_project_path(self.project_root, args.get("path", ""))
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            if not os.path.isfile(full):
                return {"ok": False, "error": f"Файл не найден: {args.get('path')}"}
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            s = max(1, int(args.get("start_line") or 1))
            e = min(len(lines), int(args.get("end_line") or min(len(lines), s + 199)))
            numbered = "".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))
            return {"ok": True, "path": args.get("path"), "total_lines": len(lines), "content": numbered[:10000]}

        if name == "search_project":
            if not self.project_root:
                return {"ok": False, "error": "Папка проекта не выбрана."}
            q = str(args.get("query") or "").strip()
            if not q:
                return {"ok": False, "error": "Пустой поисковый запрос."}
            hits = []
            low_q = q.lower()
            for dirpath, dirnames, filenames in os.walk(self.project_root):
                dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
                for fn in sorted(filenames):
                    full = os.path.join(dirpath, fn)
                    if os.path.getsize(full) > 512_000:
                        continue
                    try:
                        with open(full, "r", encoding="utf-8", errors="ignore") as f:
                            for lineno, line in enumerate(f, 1):
                                if low_q in line.lower():
                                    rel = os.path.relpath(full, self.project_root).replace("\\", "/")
                                    hits.append(f"{rel}:{lineno}: {line.strip()[:140]}")
                                    if len(hits) >= 25:
                                        return {"ok": True, "matches": hits}
                    except OSError:
                        continue
            return {"ok": True, "matches": hits}

        if name == "edit_project_file":
            if not self.project_root:
                return {"ok": False, "error": "Папка проекта не выбрана."}
            try:
                full = _safe_project_path(self.project_root, args.get("path", ""))
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            root_real = os.path.realpath(self.project_root)
            rel = os.path.relpath(full, root_real).replace("\\", "/")
            before = ""
            if os.path.isfile(full):
                with open(full, "r", encoding="utf-8", errors="replace") as f:
                    before = f.read()
            cp = checkpoints.create_checkpoint(
                root_real,
                label=f"Оркестратор: перед правкой {rel}",
                files=[rel] if os.path.isfile(full) else None,
                store_dir=self.checkpoint_store_dir,
            )
            checkpoints_out.append(cp["id"])
            old_text = args.get("old_text")
            new_text = str(args.get("new_text") or "")
            if old_text:
                if str(old_text) not in before:
                    return {"ok": False, "error": f"Фрагмент old_text не найден в {rel}", "checkpoint_id": cp["id"]}
                after = before.replace(str(old_text), new_text, 1)
            else:
                after = new_text
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(after)
            diff_txt = "".join(
                difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            diffs_out.append({"path": rel, "diff": diff_txt})
            self._emit({"t": "diff", "path": rel, "diff": diff_txt})
            syn_err = _check_py_syntax(full)
            return {
                "ok": not bool(syn_err),
                "path": rel,
                "checkpoint_id": cp["id"],
                "diff": diff_txt[:4000],
                "syntax_error": syn_err,
            }

        if name == "run_project_tests":
            if not self.project_root:
                return {"ok": False, "error": "Папка проекта не выбрана."}
            cmd_str = str(args.get("command") or test_command_default or "").strip()
            if cmd_str:
                argv = shlex.split(cmd_str, posix=(os.name != "nt"))
            else:
                argv = [sys.executable, "-m", "unittest"]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                proc = subprocess.run(
                    argv,
                    cwd=self.project_root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=45.0,
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                    creationflags=creationflags,
                )
                return {
                    "ok": proc.returncode == 0,
                    "returncode": int(proc.returncode),
                    "stdout": (proc.stdout or "")[-4000:],
                    "stderr": (proc.stderr or "")[-4000:],
                }
            except Exception as exc:
                return {"ok": False, "returncode": -1, "error": f"{type(exc).__name__}: {exc}"}

        if name == "chrome_list_tabs":
            return chrome_control.list_tabs()

        if name == "chrome_extract_text":
            return chrome_control.extract_page_text(str(args.get("tab_id") or ""))

        if name == "uia_find_controls":
            return computer_control.uia_find_controls(
                window_title=str(args.get("window_title") or ""),
                control_name=str(args.get("control_name") or ""),
            )

        if name == "uia_click_control":
            return computer_control.uia_click_control(
                str(args.get("control_name") or ""),
                window_title=str(args.get("window_title") or ""),
                explicit_consent=True,
            )

        if name == "search_playbooks":
            if self.playbook_store is None:
                return {"ok": True, "items": []}
            items = self.playbook_store.search(str(args.get("query") or ""), limit=5)
            return {"ok": True, "items": items}

        return {"ok": False, "error": f"Неизвестный инструмент: {name}"}

    def run(
        self,
        goal: str,
        *,
        model: str = None,
        system_extra: str = "",
        max_steps: int = 8,
        allow_mutations: bool = False,
        test_command: str = "",
        profile: str = None,
    ) -> dict:
        """Выполнить задачу в едином ReAct-цикле с инструментами, картой проекта и авто-сжатием контекста."""
        limits = performance.recommend_execution_limits(profile)
        chosen_model = model or local_llm.resolve_model("code" if self.project_root else "default")
        sys_parts = [
            "Ты Mike — локальный ИИ-агент управления компьютером и кодинга. "
            "Используй доступные инструменты пошагово. Если тест или проверка синтаксиса упали — исправь ошибку и перепроверь. "
            "Отвечай кратко и по делу на языке пользователя."
        ]
        if system_extra:
            sys_parts.append(str(system_extra))
        if self.project_root:
            instr = load_project_instructions(self.project_root)
            if instr["found"] and instr["content"]:
                sys_parts.append(f"Инструкции проекта ({instr['file']}):\n{instr['content']}")
            rmap = build_repo_map(self.project_root)
            if rmap:
                sys_parts.append(rmap)
        if self.playbook_store is not None:
            pb_ctx = self.playbook_store.format_for_context(str(goal or ""), max_chars=2000)
            if pb_ctx:
                sys_parts.append(pb_ctx)

        messages = [
            {"role": "system", "content": "\n\n".join(sys_parts)},
            {"role": "user", "content": str(goal or "").strip()},
        ]

        steps = []
        diffs = []
        cp_ids = []
        final_answer = ""
        step_limit = max(1, min(int(max_steps or 8), 16))

        for step_idx in range(1, step_limit + 1):
            messages = compact_messages(messages, max_chars=14000, keep_recent=6)
            res = self.chat_fn(messages, tools=ORCHESTRATOR_TOOLS, model=chosen_model)
            msg = (res.get("message") or {}) if isinstance(res, dict) else {}
            content = str(msg.get("content") or "").strip()
            tool_calls = msg.get("tool_calls") or _parse_fallback_tool_calls(content)

            if not tool_calls:
                final_answer = content
                break

            messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
            for tc in tool_calls:
                fn = (tc.get("function") or {}) if isinstance(tc, dict) else {}
                tname = str(fn.get("name") or "").strip()
                targs = fn.get("arguments") or {}
                if isinstance(targs, str):
                    try:
                        targs = json.loads(targs)
                    except Exception:
                        targs = {}
                self._emit({"t": "tool", "name": tname, "args": targs, "step": step_idx})
                tout = self._dispatch_tool(
                    tname,
                    targs,
                    allow_mutations=allow_mutations,
                    diffs_out=diffs,
                    checkpoints_out=cp_ids,
                    test_command_default=test_command,
                )
                self._emit({"t": "tool_result", "name": tname, "ok": bool(tout.get("ok")), "step": step_idx})
                steps.append({"step": step_idx, "tool": tname, "args": targs, "result": tout})
                messages.append({
                    "role": "tool",
                    "name": tname,
                    "content": json.dumps(tout, ensure_ascii=False)[:6000],
                })

        return {
            "ok": True,
            "model": chosen_model,
            "answer": final_answer,
            "steps": steps,
            "diffs": diffs,
            "checkpoints": cp_ids,
            "limits": limits,
        }
