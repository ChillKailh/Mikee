"""Автоматическая карта репозитория (Repo Map) и поддержка MIKE.md для локальных LLM (9B / 4B).

Строит компактный (1–2.4 КБ) структурный индекс файлов, классов и сигнатур
функций проекта + подтягивает инструкции из MIKE.md (или CLAUDE.md), чтобы
агент в режиме «Код» сразу ориентировался в проекте без лишних шагов поиска.
"""

from __future__ import annotations

import ast
import os
import re
import threading

_IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "cache",
    "recordings_vault",
    ".idea",
    ".vscode",
}

_CODE_EXTS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".ps1",
    ".go",
    ".rs",
    ".java",
    ".cs",
    ".cpp",
    ".c",
    ".h",
    ".html",
    ".css",
    ".sql",
}

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[str, dict]] = {}


def _extract_python_symbols(file_path: str, max_symbols: int = 12) -> list[str]:
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            src = f.read(120_000)
        tree = ast.parse(src)
    except Exception:
        return []
    out: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [
                n.name for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__")
            ][:5]
            m_str = f"({', '.join(methods)})" if methods else ""
            out.append(f"class {node.name}{m_str}:{node.lineno}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                continue
            args = [a.arg for a in node.args.args[:4]]
            out.append(f"def {node.name}({', '.join(args)}):{node.lineno}")
        if len(out) >= max_symbols:
            break
    return out


def _extract_generic_symbols(file_path: str, max_symbols: int = 8) -> list[str]:
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            src = f.read(80_000)
    except Exception:
        return []
    pats = [
        re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\(", re.M),
        re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_]\w*)", re.M),
        re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(", re.M),
        re.compile(r"^\s*(?:pub\s+)?fn\s+([A-Za-z_]\w*)\s*\(", re.M),
    ]
    found: list[str] = []
    seen: set[str] = set()
    for pat in pats:
        for m in pat.finditer(src):
            name = m.group(1)
            if name not in seen:
                seen.add(name)
                found.append(name)
                if len(found) >= max_symbols:
                    return found
    return found


def read_project_instructions(project_root: str, max_chars: int = 1200) -> dict:
    """Прочитать MIKE.md (приоритет) или CLAUDE.md из корня проекта."""
    root = os.path.abspath(project_root or ".")
    for fname in ("MIKE.md", "CLAUDE.md", ".mike.md"):
        full = os.path.join(root, fname)
        if os.path.isfile(full):
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read(max_chars).strip()
                return {"found": True, "file": fname, "path": full, "content": text}
            except OSError:
                pass
    return {"found": False, "file": "", "path": "", "content": ""}


def create_default_mike_md(project_root: str) -> dict:
    """Создать шаблонный MIKE.md в корне проекта, если его ещё нет."""
    root = os.path.abspath(project_root or ".")
    if not os.path.isdir(root):
        return {"ok": False, "error": "Папка проекта не найдена."}
    target = os.path.join(root, "MIKE.md")
    if os.path.isfile(target):
        return {"ok": True, "created": False, "path": target, "message": "MIKE.md уже существует."}
    proj_name = os.path.basename(root)
    template = (
        f"# MIKE.md — правила проекта {proj_name}\n\n"
        "## Стек и команды\n"
        "- Язык / фреймворк: (укажите стек, например Python 3.13 / FastAPI / React)\n"
        "- Запуск тестов: `pytest`\n"
        "- Запуск проекта: `python main.py`\n\n"
        "## Правила для агента Mike\n"
        "- Делай точечные правки через patch_file, не переписывай файлы целиком без причины.\n"
        "- После правок проверяй синтаксис и запускай тесты.\n"
        "- Не добавляй новые зависимости без подтверждения.\n"
    )
    try:
        with open(target, "w", encoding="utf-8") as f:
            f.write(template)
        return {"ok": True, "created": True, "path": target, "message": "Создан MIKE.md в корне проекта."}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def build_repo_map(project_root: str, *, max_files: int = 45, max_chars: int = 2400) -> dict:
    """Построить компактную карту файлов и ключевых символов репозитория."""
    root = os.path.abspath(project_root or ".")
    if not os.path.isdir(root):
        return {"ok": False, "error": "Папка проекта не найдена.", "map_text": "", "files_indexed": 0}

    collected: list[tuple[int, str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORE_DIRS and not d.startswith("."))
        rel_dir = os.path.relpath(dirpath, root)
        depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1
        if depth > 4:
            dirnames[:] = []
            continue
        for fname in sorted(filenames):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in _CODE_EXTS:
                continue
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, root).replace("\\", "/")
            # Приоритет: Python и файлы ближе к корню
            prio = (0 if ext == ".py" else 1, depth, rel)
            collected.append((prio, rel, full))

    collected.sort(key=lambda x: x[0])
    chosen = collected[:max_files]

    # Лёгкая сигнатура кэша по mtime выбранных файлов
    sig_parts = []
    for _, rel, full in chosen:
        try:
            sig_parts.append(f"{rel}:{int(os.path.getmtime(full))}")
        except OSError:
            pass
    instr = read_project_instructions(root)
    sig_parts.append(f"instr:{instr.get('file')}:{len(instr.get('content', ''))}")
    cache_sig = "|".join(sig_parts)

    with _CACHE_LOCK:
        cached = _CACHE.get(root)
        if cached and cached[0] == cache_sig:
            return dict(cached[1])

    lines: list[str] = []
    for _, rel, full in chosen:
        ext = os.path.splitext(full)[1].lower()
        syms = _extract_python_symbols(full) if ext == ".py" else _extract_generic_symbols(full)
        if syms:
            lines.append(f"- {rel}: " + ", ".join(syms))
        else:
            lines.append(f"- {rel}")
        if sum(len(x) + 1 for x in lines) >= max_chars:
            break

    map_text = "\n".join(lines)[:max_chars]
    res = {
        "ok": True,
        "root": root,
        "files_indexed": len(lines),
        "total_code_files": len(collected),
        "map_text": map_text,
        "instructions": instr,
    }
    with _CACHE_LOCK:
        _CACHE[root] = (cache_sig, dict(res))
    return res


def build_agent_context_block(project_root: str, *, max_chars: int = 2400) -> str:
    """Сформировать готовый системный блок (MIKE.md + Repo Map) для промпта агента."""
    info = build_repo_map(project_root, max_chars=max_chars)
    if not info.get("ok"):
        return ""
    parts: list[str] = []
    instr = info.get("instructions") or {}
    if instr.get("found") and instr.get("content"):
        parts.append(f"[Инструкции проекта из {instr['file']}]\n{instr['content']}")
    if info.get("map_text"):
        parts.append(
            f"[Карта репозитория ({info['files_indexed']} из {info['total_code_files']} файлов)]\n"
            + info["map_text"]
        )
    return "\n\n".join(parts)
