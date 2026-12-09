"""Контрольные точки (снимки файлов), откат изменений, Diff и безопасные операции Git."""
import difflib
import hashlib
import json
import os
import subprocess
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKPOINTS_DIR = os.path.join(HERE, "cache", "checkpoints")
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".ruff_cache", ".pytest_cache"}
MAX_SNAPSHOT_FILES = 200
MAX_FILE_BYTES = 1_000_000


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _collect_files(project_root: str, files: list = None) -> list:
    root = os.path.abspath(project_root)
    if not os.path.isdir(root):
        return []
    result = []
    if files:
        for rel in files:
            norm = os.path.normpath(os.path.join(root, rel))
            if os.path.commonpath([root, norm]) == root and os.path.isfile(norm):
                result.append(os.path.relpath(norm, root).replace("\\", "/"))
        return result[:MAX_SNAPSHOT_FILES]
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(full) <= MAX_FILE_BYTES:
                    result.append(os.path.relpath(full, root).replace("\\", "/"))
            except OSError:
                continue
            if len(result) >= MAX_SNAPSHOT_FILES:
                return result
    return result


def create_checkpoint(project_root: str, label: str = "Автоматическая точка", *, files: list = None, store_dir: str = None) -> dict:
    """Создать контрольную точку файлов проекта перед изменениями."""
    root = os.path.abspath(project_root)
    if not os.path.isdir(root):
        raise ValueError("Папка проекта не найдена для создания контрольной точки.")
    base_dir = store_dir or CHECKPOINTS_DIR
    os.makedirs(base_dir, exist_ok=True)
    cid = f"{int(time.time())}_{uuid.uuid4().hex[:8]}"
    cp_dir = os.path.join(base_dir, cid)
    blobs_dir = os.path.join(cp_dir, "blobs")
    os.makedirs(blobs_dir, exist_ok=True)

    rel_files = _collect_files(root, files=files)
    manifest_files = {}
    for rel in rel_files:
        full = os.path.join(root, rel)
        try:
            with open(full, "rb") as f:
                data = f.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                continue
            digest = _sha256(data)
            blob_path = os.path.join(blobs_dir, digest)
            if not os.path.exists(blob_path):
                with open(blob_path, "wb") as bf:
                    bf.write(data)
            manifest_files[rel] = {"sha256": digest, "size": len(data)}
        except OSError:
            continue

    manifest = {
        "id": cid,
        "label": str(label or "Контрольная точка")[:160],
        "project_root": root,
        "created_at": time.time(),
        "file_count": len(manifest_files),
        "files": manifest_files,
        "note": "Откат восстанавливает только файлы контрольной точки и не отменяет внешние сетевые или системные операции.",
    }
    with open(os.path.join(cp_dir, "manifest.json"), "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, ensure_ascii=False, indent=2)
    return manifest


def list_checkpoints(project_root: str = None, *, store_dir: str = None) -> list:
    """Список сохранённых контрольных точек (от новых к старым)."""
    base_dir = store_dir or CHECKPOINTS_DIR
    if not os.path.isdir(base_dir):
        return []
    target_root = os.path.normcase(os.path.abspath(project_root)) if project_root else None
    items = []
    for entry in os.listdir(base_dir):
        mp = os.path.join(base_dir, entry, "manifest.json")
        if not os.path.isfile(mp):
            continue
        try:
            with open(mp, encoding="utf-8") as f:
                data = json.load(f)
            if target_root and os.path.normcase(os.path.abspath(data.get("project_root", ""))) != target_root:
                continue
            items.append({
                "id": data["id"],
                "label": data.get("label", ""),
                "project_root": data.get("project_root", ""),
                "created_at": data.get("created_at", 0),
                "file_count": data.get("file_count", 0),
            })
        except (OSError, json.JSONDecodeError, KeyError):
            continue
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items


def diff_checkpoint(checkpoint_id: str, *, store_dir: str = None) -> dict:
    """Показать unified diff между контрольной точкой и текущим состоянием файлов."""
    base_dir = store_dir or CHECKPOINTS_DIR
    cp_dir = os.path.join(base_dir, os.path.basename(checkpoint_id))
    mp = os.path.join(cp_dir, "manifest.json")
    if not os.path.isfile(mp):
        return {"ok": False, "error": "Контрольная точка не найдена.", "changes": []}
    with open(mp, encoding="utf-8") as f:
        manifest = json.load(f)
    root = manifest["project_root"]
    changes = []
    for rel, meta in manifest.get("files", {}).items():
        blob_path = os.path.join(cp_dir, "blobs", meta["sha256"])
        old_bytes = open(blob_path, "rb").read() if os.path.isfile(blob_path) else b""
        cur_path = os.path.join(root, rel)
        if not os.path.isfile(cur_path):
            changes.append({"file": rel, "status": "deleted", "diff": f"--- a/{rel}\n+++ /dev/null\n(файл удалён)"})
            continue
        cur_bytes = open(cur_path, "rb").read()
        if _sha256(cur_bytes) == meta["sha256"]:
            continue
        old_lines = old_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
        cur_lines = cur_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
        diff_txt = "".join(difflib.unified_diff(old_lines, cur_lines, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        changes.append({"file": rel, "status": "modified", "diff": diff_txt[:8000]})
    return {"ok": True, "id": checkpoint_id, "changes": changes}


def restore_checkpoint(checkpoint_id: str, *, explicit_consent: bool = False, store_dir: str = None) -> dict:
    """Восстановить файлы из контрольной точки. Требует явного подтверждения."""
    if not explicit_consent:
        return {
            "ok": False,
            "error": "Для отката файлов из контрольной точки требуется явное подтверждение пользователя.",
        }
    base_dir = store_dir or CHECKPOINTS_DIR
    cp_dir = os.path.join(base_dir, os.path.basename(checkpoint_id))
    mp = os.path.join(cp_dir, "manifest.json")
    if not os.path.isfile(mp):
        return {"ok": False, "error": "Контрольная точка не найдена."}
    with open(mp, encoding="utf-8") as f:
        manifest = json.load(f)
    root = os.path.abspath(manifest["project_root"])
    restored = []
    for rel, meta in manifest.get("files", {}).items():
        target = os.path.abspath(os.path.join(root, rel))
        if os.path.commonpath([root, target]) != root:
            continue
        blob_path = os.path.join(cp_dir, "blobs", meta["sha256"])
        if not os.path.isfile(blob_path):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(blob_path, "rb") as src, open(target, "wb") as dst:
            dst.write(src.read())
        restored.append(rel)
    return {
        "ok": True,
        "id": checkpoint_id,
        "restored_files": restored,
        "warning": "Восстановлены только локальные файлы снимка. Внешние действия (отправленные сообщения, API-вызовы, системные команды) откатить нельзя.",
    }


def _run_git(project_root: str, args: list, timeout: int = 10) -> tuple[bool, str]:
    root = os.path.abspath(project_root)
    if not os.path.isdir(root):
        return False, "Папка проекта не найдена."
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (res.stdout or "") + (("\n" + res.stderr) if res.stderr else "")
        return res.returncode == 0, out.strip()
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def git_overview(project_root: str) -> dict:
    """Сводка Git по проекту: ветка, статус, diff, последние коммиты."""
    ok_br, branch = _run_git(project_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    if not ok_br:
        return {"is_git": False, "error": branch}
    _, status = _run_git(project_root, ["status", "--short"])
    _, diff = _run_git(project_root, ["diff", "--no-color"])
    _, log = _run_git(project_root, ["log", "-n", "12", "--oneline"])
    return {
        "is_git": True,
        "branch": branch,
        "status": status,
        "diff": diff[:20000],
        "log": log.splitlines() if log else [],
    }
