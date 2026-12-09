"""Умный запуск команд проекта и разбор крашей (Traceback / Node / PowerShell) для 1-клик фикса."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time

_LOCK = threading.Lock()
_LAST_CRASH: dict[str, dict] = {}

_DANGEROUS_PATTERNS = (
    r"\brm\s+-rf\s+/",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+/[fsq]",
    r"\bshutdown\b",
    r"\breg\s+delete\b",
    r"\bremove-item\b.*-recurse.*-force.*(\\|/)$",
)


def is_safe_command(command: str) -> tuple[bool, str]:
    cmd = str(command or "").strip()
    if not cmd:
        return False, "Пустая команда."
    low = cmd.lower()
    for pat in _DANGEROUS_PATTERNS:
        if re.search(pat, low):
            return False, "Команда заблокирована политикой безопасности Mike."
    return True, ""


def parse_traceback(stderr_text: str, project_root: str = "") -> dict:
    """Извлечь тип ошибки, сообщение, файл и номер строки из вывода Python / JS / PowerShell."""
    raw = str(stderr_text or "")
    lines = raw.splitlines()
    tail = "\n".join(lines[-45:])
    root_abs = os.path.abspath(project_root) if project_root else ""

    frames: list[dict] = []
    # Python: File "path/to/file.py", line 42, in func
    for m in re.finditer(r'File\s+"([^"]+)",\s+line\s+(\d+)(?:,\s+in\s+([^\r\n]+))?', raw):
        fpath, lineno, func = m.group(1), int(m.group(2)), (m.group(3) or "").strip()
        frames.append({"file": fpath, "line": lineno, "func": func, "lang": "python"})

    # Node/JS: at func (path/to/file.js:42:10) or at path/to/file.js:42:10
    if not frames:
        for m in re.finditer(r"at\s+(?:([^\s(]+)\s+\()?([^\s():]+?\.(?:js|ts|jsx|tsx|mjs)):(\d+):\d+\)?", raw):
            frames.append({"file": m.group(2), "line": int(m.group(3)), "func": m.group(1) or "", "lang": "js"})

    # PowerShell: At C:\...\script.ps1:12 char:5
    if not frames:
        for m in re.finditer(r"At\s+([^\r\n:]+?\.ps1):(\d+)\s+char:\d+", raw):
            frames.append({"file": m.group(1).strip(), "line": int(m.group(2)), "func": "", "lang": "powershell"})

    # Предпочитаем последний кадр, лежащий внутри project_root
    primary = None
    if frames:
        if root_abs:
            in_proj = [
                fr for fr in frames
                if os.path.abspath(fr["file"]).lower().startswith(root_abs.lower())
                or (not os.path.isabs(fr["file"]) and os.path.isfile(os.path.join(root_abs, fr["file"])))
            ]
            primary = in_proj[-1] if in_proj else frames[-1]
        else:
            primary = frames[-1]

    # Ищем финальную строку ошибки (например, ValueError: bad arg)
    err_type, err_msg = "", ""
    for line in reversed(lines):
        s = line.strip()
        if not s:
            continue
        m_err = re.match(r"^([A-Za-z_][\w.]*(?:Error|Exception|Warning|Exit))\s*:\s*(.*)$", s)
        if m_err:
            err_type, err_msg = m_err.group(1), m_err.group(2).strip()
            break
    if not err_msg and lines:
        for line in reversed(lines):
            if line.strip():
                err_msg = line.strip()[:240]
                break

    return {
        "error_type": err_type,
        "error_message": err_msg,
        "primary_frame": primary,
        "frames_count": len(frames),
        "tail": tail,
    }


def _read_snippet(file_path: str, line_no: int, radius: int = 15) -> str:
    if not file_path or not os.path.isfile(file_path):
        return ""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            all_lines = f.readlines()
    except OSError:
        return ""
    start = max(1, line_no - radius)
    end = min(len(all_lines), line_no + radius)
    out = []
    for idx in range(start, end + 1):
        mark = ">>>" if idx == line_no else "   "
        out.append(f"{mark} {idx:4d} | {all_lines[idx - 1].rstrip()}")
    return "\n".join(out)


def run_project_command(project_root: str, command: str, *, timeout: int = 60) -> dict:
    """Выполнить команду в папке проекта и при падении сохранить структурированный краш."""
    ok, err = is_safe_command(command)
    if not ok:
        return {"ok": False, "error": err, "exit_code": -1}
    root = os.path.abspath(project_root or ".")
    if not os.path.isdir(root):
        return {"ok": False, "error": "Папка проекта не найдена.", "exit_code": -1}

    t0 = time.time()
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(5, min(int(timeout), 300)), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        duration = round(time.time() - t0, 2)
        combined_err = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        result = {
            "ok": proc.returncode == 0,
            "exit_code": int(proc.returncode),
            "command": command,
            "duration_sec": duration,
            "stdout": (proc.stdout or "")[-6000:],
            "stderr": (proc.stderr or "")[-6000:],
            "crash": None,
        }
        if proc.returncode != 0:
            crash = parse_traceback(combined_err, root)
            crash["command"] = command
            crash["exit_code"] = int(proc.returncode)
            crash["timestamp"] = time.time()
            result["crash"] = crash
            with _LOCK:
                _LAST_CRASH[root] = crash
        return result
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": 124, "error": f"Таймаут команды ({timeout} с).", "command": command}
    except Exception as exc:
        return {"ok": False, "exit_code": -1, "error": str(exc), "command": command}


def get_last_crash(project_root: str) -> dict | None:
    root = os.path.abspath(project_root or ".")
    with _LOCK:
        c = _LAST_CRASH.get(root)
        return dict(c) if c else None


def build_fix_prompt(project_root: str, crash: dict = None) -> str:
    """Собрать точечный промпт для агента Mike с фрагментом кода вокруг ошибки."""
    root = os.path.abspath(project_root or ".")
    info = crash or get_last_crash(root)
    if not info:
        return ""
    parts = [
        f"Исправь ошибку после запуска команды `{info.get('command', '')}` (exit_code={info.get('exit_code', 1)}).",
    ]
    if info.get("error_type") or info.get("error_message"):
        parts.append(f"Ошибка: {info.get('error_type', '')}: {info.get('error_message', '')}".strip(": "))

    frame = info.get("primary_frame")
    if isinstance(frame, dict) and frame.get("file"):
        fpath = frame["file"]
        full = fpath if os.path.isabs(fpath) else os.path.join(root, fpath)
        parts.append(f"Точка падения: {fpath}, строка {frame.get('line', '?')}")
        snippet = _read_snippet(full, int(frame.get("line") or 1))
        if snippet:
            parts.append("Фрагмент кода вокруг ошибки:\n```text\n" + snippet + "\n```")

    if info.get("tail"):
        parts.append("Последние строки вывода:\n```text\n" + info["tail"] + "\n```")

    parts.append("Сделай минимальное исправление через patch_file и проверь синтаксис.")
    return "\n\n".join(parts)
