"""Единый мост UI для чатов, проектов, IDE, 3-уровневой памяти, расширений, активности и резервных копий."""
import os
import subprocess

import activity
import attachments
import checkpoints
import config
import hooks
import local_llm
import performance
import plugins
import skills
import tts
import vision
from workspace_store import WorkspaceStore

_STORE = None
_ACTIVITY = None


def get_store() -> WorkspaceStore:
    global _STORE
    if _STORE is None:
        _STORE = WorkspaceStore()
    return _STORE


def get_activity() -> activity.ActivityCenter:
    global _ACTIVITY
    if _ACTIVITY is None:
        _ACTIVITY = activity.ActivityCenter()
    return _ACTIVITY


def ollama_status() -> dict:
    return local_llm.check_ollama_status(timeout=2.0)


def extensions_overview() -> dict:
    plug_list = []
    try:
        plug_list = plugins.list_all()
    except Exception:
        pass
    skill_list = []
    try:
        skill_list = skills.load_all()
    except Exception:
        pass
    return {
        "plugins": plug_list,
        "skills": [
            {
                "name": s.get("name", ""),
                "triggers": s.get("triggers", []),
                "enabled": s.get("enabled", True),
                "has_grant": bool(s.get("grant")),
            }
            for s in skill_list
        ],
        "hooks": hooks.get_manager().list_hooks(),
        "hook_logs": hooks.get_manager().list_logs(30),
        "mcp_servers": (getattr(config, "MCP_SERVERS", {}) or {}).get("servers", []),
    }


def read_project_file(project_root: str, rel_path: str) -> dict:
    root = os.path.abspath(str(project_root or ""))
    target = os.path.abspath(os.path.join(root, str(rel_path or "")))
    if not os.path.isdir(root) or os.path.commonpath([root, target]) != root or not os.path.isfile(target):
        return {"ok": False, "error": "Файл проекта не найден или выходит за пределы папки проекта."}
    try:
        with open(target, encoding="utf-8", errors="replace") as f:
            content = f.read(200_000)
        return {"ok": True, "path": rel_path, "content": content}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def save_project_file(project_root: str, rel_path: str, content: str, *, explicit_consent: bool = False) -> dict:
    if not explicit_consent:
        return {"ok": False, "error": "Сохранение файла требует подтверждения пользователя."}
    root = os.path.abspath(str(project_root or ""))
    target = os.path.abspath(os.path.join(root, str(rel_path or "")))
    if not os.path.isdir(root) or os.path.commonpath([root, target]) != root:
        return {"ok": False, "error": "Путь выходит за пределы папки проекта."}
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(str(content or ""))
        hooks.get_manager().emit("on_file_edit", {"project": root, "path": rel_path}, explicit_consent=True)
        return {"ok": True, "path": rel_path}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_terminal_command(project_root: str, command: str, *, explicit_consent: bool = False) -> dict:
    if not explicit_consent:
        return {"ok": False, "error": "Запуск команды в терминале требует подтверждения пользователя."}
    root = os.path.abspath(str(project_root or os.getcwd()))
    if not os.path.isdir(root):
        return {"ok": False, "error": "Рабочая папка не найдена."}
    cmd = str(command or "").strip()
    if not cmd:
        return {"ok": False, "error": "Пустая команда."}
    try:
        res = subprocess.run(
            cmd,
            cwd=root,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        return {
            "ok": res.returncode == 0,
            "returncode": res.returncode,
            "stdout": (res.stdout or "")[:16000],
            "stderr": (res.stderr or "")[:8000],
        }
    except Exception as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def system_overview() -> dict:
    return {
        "assistant_name": "Mike",
        "ollama": ollama_status(),
        "performance": performance.recommend_execution_limits(),
        "tts": tts.get_tts_status(),
        "vision": {"mode": vision.get_mode(), "capturing": vision.is_capturing()},
        "network_enabled": bool(getattr(config, "NETWORK_ENABLED", True)),
        "theme": getattr(config, "UI_THEME", "auto"),
        "accent": getattr(config, "UI_ACCENT", "#d97757"),
    }


def inspect_file(path: str) -> dict:
    return attachments.inspect_attachment(path)


def paste_image(data_url: str) -> dict:
    save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "clipboard")
    return attachments.inspect_clipboard_image(data_url, save_dir=save_dir)


def git_info(project_root: str) -> dict:
    return checkpoints.git_overview(project_root)
