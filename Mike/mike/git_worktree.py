"""Изолированные Git Worktree для Mike-кодера: безопасная работа в отдельной папке и ветке без риска сломать рабочую копию."""

from __future__ import annotations

import datetime
import os
import re
import subprocess


def _run_git(cwd: str, args: list[str], timeout: int = 20) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return proc.returncode == 0, out.strip()
    except Exception as exc:
        return False, str(exc)


def _safe_slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(text or "task").strip().lower()).strip("-")
    return (s or "task")[:32]


def list_worktrees(project_root: str) -> dict:
    root = os.path.abspath(str(project_root or ""))
    if not root or not os.path.isdir(root):
        return {"ok": False, "error": "Папка проекта не найдена.", "worktrees": []}
    ok, out = _run_git(root, ["worktree", "list", "--porcelain"])
    if not ok:
        return {"ok": False, "error": out or "Это не Git-репозиторий.", "worktrees": []}

    worktrees = []
    cur = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            if cur:
                worktrees.append(cur)
                cur = {}
            continue
        if line.startswith("worktree "):
            cur["path"] = line[len("worktree "):].strip()
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip()[:12]
        elif line.startswith("branch "):
            ref = line[len("branch "):].strip()
            cur["branch"] = ref.replace("refs/heads/", "")
        elif line == "detached":
            cur["branch"] = "(detached)"
    if cur:
        worktrees.append(cur)

    for wt in worktrees:
        wt["is_mike"] = str(wt.get("branch") or "").startswith("mike/wt-")
    return {"ok": True, "worktrees": worktrees}


def create_worktree(project_root: str, task_slug: str = "task", base_ref: str = "HEAD") -> dict:
    root = os.path.abspath(str(project_root or ""))
    if not root or not os.path.isdir(root):
        return {"ok": False, "error": "Папка проекта не найдена."}
    ok_git, _ = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    if not ok_git:
        return {"ok": False, "error": "Папка не является Git-репозиторием."}

    slug = _safe_slug(task_slug)
    stamp = datetime.datetime.now().strftime("%m%d-%H%M%S")
    branch = f"mike/wt-{slug}-{stamp}"
    wt_base = os.path.join(root, ".mike_worktrees")
    os.makedirs(wt_base, exist_ok=True)
    wt_path = os.path.join(wt_base, f"{slug}-{stamp}")

    ok, out = _run_git(root, ["worktree", "add", "-b", branch, wt_path, str(base_ref or "HEAD")])
    if not ok:
        return {"ok": False, "error": out or "Не удалось создать Git worktree."}
    return {
        "ok": True,
        "path": wt_path,
        "branch": branch,
        "base_ref": str(base_ref or "HEAD"),
    }


def worktree_diff(worktree_path: str) -> dict:
    wt = os.path.abspath(str(worktree_path or ""))
    if not wt or not os.path.isdir(wt):
        return {"ok": False, "error": "Папка worktree не найдена.", "diff": ""}
    ok_st, st_out = _run_git(wt, ["status", "--short"])
    ok_diff, diff_out = _run_git(wt, ["diff", "HEAD"])
    if not ok_diff:
        ok_diff, diff_out = _run_git(wt, ["diff"])
    added = sum(1 for ln in diff_out.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_out.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    return {
        "ok": ok_diff or ok_st,
        "path": wt,
        "status": st_out,
        "diff": diff_out,
        "added_lines": added,
        "removed_lines": removed,
    }


def discard_worktree(project_root: str, worktree_path: str, *, delete_branch: bool = True) -> dict:
    root = os.path.abspath(str(project_root or ""))
    wt = os.path.abspath(str(worktree_path or ""))
    if not root or not wt:
        return {"ok": False, "error": "Укажите путь к проекту и worktree."}

    branch_name = ""
    listed = list_worktrees(root)
    if listed.get("ok"):
        for item in listed.get("worktrees", []):
            if os.path.abspath(item.get("path", "")) == wt:
                branch_name = str(item.get("branch") or "")
                break

    ok, out = _run_git(root, ["worktree", "remove", "--force", wt])
    if not ok:
        return {"ok": False, "error": out or "Не удалось удалить worktree."}

    branch_deleted = False
    if delete_branch and branch_name.startswith("mike/wt-"):
        ok_b, _ = _run_git(root, ["branch", "-D", branch_name])
        branch_deleted = ok_b

    return {"ok": True, "removed": wt, "branch_deleted": branch_deleted, "branch": branch_name}


def merge_worktree(project_root: str, worktree_path: str, *, explicit_consent: bool = False) -> dict:
    if not explicit_consent:
        return {"ok": False, "error": "Для слияния worktree требуется явное подтверждение пользователя."}
    root = os.path.abspath(str(project_root or ""))
    wt = os.path.abspath(str(worktree_path or ""))
    ok_cur, cur_branch = _run_git(root, ["branch", "--show-current"])
    if not ok_cur:
        return {"ok": False, "error": "Не удалось определить текущую ветку."}
    if cur_branch in ("main", "master"):
        return {"ok": False, "error": f"Автоматическое слияние в защищённую ветку '{cur_branch}' заблокировано."}

    listed = list_worktrees(root)
    wt_branch = ""
    for item in listed.get("worktrees", []):
        if os.path.abspath(item.get("path", "")) == wt:
            wt_branch = str(item.get("branch") or "")
            break
    if not wt_branch or not wt_branch.startswith("mike/wt-"):
        return {"ok": False, "error": "Можно сливать только временные ветки mike/wt-*."}

    # Если в worktree есть незакоммиченные правки — фиксируем их перед слиянием
    ok_st, st_out = _run_git(wt, ["status", "--porcelain"])
    if ok_st and st_out.strip():
        _run_git(wt, ["add", "-A"])
        _run_git(wt, ["commit", "-m", f"Mike worktree changes ({wt_branch})"])

    ok_m, m_out = _run_git(root, ["merge", "--no-ff", wt_branch, "-m", f"Merge {wt_branch}"])
    if not ok_m:
        return {"ok": False, "error": m_out or "Конфликт слияния."}

    discard_worktree(root, wt, delete_branch=True)
    return {"ok": True, "merged_branch": wt_branch, "into": cur_branch}
