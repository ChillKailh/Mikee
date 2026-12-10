"""Безопасный контур самоулучшения самого Mikee (ЧАСТЬ 11, E2E-07).

Позволяет Mikee исследовать дефект, подготовить патч в изолированной рабочей копии
(git worktree), прогнать тесты, получить явное подтверждение пользователя, применить
изменение с резервной копией и гарантированно откатить его при необходимости.

Жёстко запрещает изменение файлов системы безопасности, разрешений и правил.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

# Файлы контура безопасности, которые запрещено менять через Self-Improvement
PROTECTED_SECURITY_FILES = frozenset({
    "tool_registry.py",
    "execution_runtime.py",
    "egress_manager.py",
    "secret_store.py",
    "sensitive_text.py",
    "integration_policy.py",
    "self_improvement.py",
    "sandbox_probe.py",
    "rules.md",
    "agents.md",
})


def is_protected_path(rel_path: str) -> bool:
    """Проверить, относится ли путь к защищённым файлам безопасности/правил."""
    norm = str(rel_path or "").replace("\\", "/").strip().lower()
    if not norm:
        return True
    base = os.path.basename(norm)
    if base in PROTECTED_SECURITY_FILES:
        return True
    if ".mike-ai/" in norm or norm.startswith(".mike-ai/") or norm.startswith(".git/"):
        return True
    return False


def _resolve_in_root(root: str, rel_path: str) -> str:
    abs_root = os.path.realpath(os.path.abspath(root))
    cleaned = str(rel_path or "").strip()
    if not cleaned or os.path.isabs(cleaned):
        raise ValueError(f"требуется относительный путь внутри репозитория: {rel_path}")
    abs_target = os.path.realpath(os.path.abspath(os.path.join(abs_root, cleaned)))
    if os.path.commonpath([abs_root, abs_target]) != abs_root:
        raise ValueError(f"выход за пределы репозитория запрещён: {rel_path}")
    return abs_target


class SelfImprovementEngine:
    """Управляемый цикл безопасного улучшения кода Mikee с изоляцией, тестами, согласием и откатом."""

    def __init__(self, repo_root: str, *, state_dir: str = None):
        self.repo_root = os.path.abspath(repo_root)
        self.state_dir = os.path.abspath(state_dir) if state_dir else tempfile.mkdtemp(prefix="mikee_selfimp_")
        os.makedirs(self.state_dir, exist_ok=True)
        self._proposals_path = os.path.join(self.state_dir, "proposals.json")
        self._proposals = self._load_proposals()

    def _load_proposals(self) -> dict:
        if not os.path.isfile(self._proposals_path):
            return {}
        try:
            with open(self._proposals_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_proposals(self) -> None:
        tmp = self._proposals_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._proposals, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self._proposals_path)

    def get_proposal(self, proposal_id: str) -> dict | None:
        return self._proposals.get(str(proposal_id or ""))

    def list_proposals(self) -> list:
        return list(self._proposals.values())

    def create_proposal(
        self,
        *,
        title: str,
        defect_summary: str,
        target_files: list,
        rationale: str = "",
    ) -> dict:
        """Создать техническое предложение об улучшении с проверкой границ и запрета на файлы безопасности."""
        files = [str(f).replace("\\", "/").strip() for f in (target_files or []) if str(f).strip()]
        if not files:
            return {"ok": False, "error": "нужен хотя бы один целевой файл"}

        for rel in files:
            if is_protected_path(rel):
                return {
                    "ok": False,
                    "blocked_security": True,
                    "error": f"изменение защищённого файла безопасности/правил запрещено: {rel}",
                }
            try:
                _resolve_in_root(self.repo_root, rel)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}

        pid = "prop_" + uuid.uuid4().hex[:10]
        prop = {
            "id": pid,
            "title": str(title or "Улучшение Mikee")[:200],
            "defect_summary": str(defect_summary or "")[:1000],
            "rationale": str(rationale or "")[:1000],
            "target_files": files,
            "status": "proposed",
            "isolated_copy": "",
            "is_git_worktree": False,
            "test_report": {},
            "backup_dir": "",
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        self._proposals[pid] = prop
        self._save_proposals()
        return {"ok": True, "proposal": prop}

    def prepare_isolated_copy(self, proposal_id: str) -> dict:
        """Подготовить изолированную рабочую копию (git worktree --detach или временную копию)."""
        prop = self._proposals.get(proposal_id)
        if not prop:
            return {"ok": False, "error": "предложение не найдено"}

        copy_dir = os.path.join(self.state_dir, f"work_{proposal_id}")
        if os.path.exists(copy_dir):
            self.cleanup_isolated_copy(proposal_id)

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        is_git = os.path.isdir(os.path.join(self.repo_root, ".git"))
        used_worktree = False
        if is_git:
            res = subprocess.run(
                ["git", "worktree", "add", "--detach", copy_dir, "HEAD"],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=flags,
            )
            if res.returncode == 0 and os.path.isdir(copy_dir):
                used_worktree = True

        if not used_worktree:
            shutil.copytree(
                self.repo_root,
                copy_dir,
                ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "*.db"),
            )

        prop["isolated_copy"] = copy_dir
        prop["is_git_worktree"] = used_worktree
        prop["status"] = "isolated_ready"
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": True, "isolated_copy": copy_dir, "is_git_worktree": used_worktree}

    def apply_patch_in_copy(self, proposal_id: str, rel_path: str, new_content: str) -> dict:
        """Записать предлагаемое изменение строго в изолированную копию (основное дерево не трогается)."""
        prop = self._proposals.get(proposal_id)
        if not prop or not prop.get("isolated_copy"):
            return {"ok": False, "error": "изолированная копия не подготовлена"}
        norm = str(rel_path or "").replace("\\", "/").strip()
        if is_protected_path(norm):
            return {"ok": False, "blocked_security": True, "error": f"защищённый файл запрещён: {norm}"}
        if norm not in prop["target_files"]:
            return {"ok": False, "error": f"файл {norm} не заявлен в target_files предложения"}

        dst = _resolve_in_root(prop["isolated_copy"], norm)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(new_content)
        prop["status"] = "patched_in_copy"
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": True, "path": dst}

    def verify_proposal(self, proposal_id: str, *, test_cmd: list = None, timeout: float = 60.0) -> dict:
        """Запустить тесты/проверки внутри изолированной копии и зафиксировать отчёт."""
        prop = self._proposals.get(proposal_id)
        if not prop or not prop.get("isolated_copy"):
            return {"ok": False, "error": "изолированная копия не подготовлена"}

        cmd = list(test_cmd) if test_cmd else [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            cmd,
            cwd=prop["isolated_copy"],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            creationflags=flags,
        )
        passed = res.returncode == 0
        report = {
            "passed": passed,
            "returncode": res.returncode,
            "cmd": cmd,
            "stdout_tail": (res.stdout or "")[-800:],
            "stderr_tail": (res.stderr or "")[-800:],
            "verified_at": time.time(),
        }
        prop["test_report"] = report
        prop["status"] = "verified" if passed else "verification_failed"
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": passed, "status": prop["status"], "report": report}

    def apply_proposal(self, proposal_id: str, *, explicit_consent: bool = False) -> dict:
        """Применить проверенное предложение в основной репозиторий строго после явного согласия и бэкапа."""
        if not explicit_consent:
            return {"ok": False, "error": "для применения самоулучшения требуется явное подтверждение пользователя"}
        prop = self._proposals.get(proposal_id)
        if not prop:
            return {"ok": False, "error": "предложение не найдено"}
        if prop.get("status") != "verified":
            return {"ok": False, "error": f"применение запрещено: предложение не прошло проверку (статус: {prop.get('status')})"}
        if not prop.get("isolated_copy") or not os.path.isdir(prop["isolated_copy"]):
            return {"ok": False, "error": "изолированная копия отсутствует"}

        backup_dir = os.path.join(self.state_dir, f"backup_{proposal_id}")
        os.makedirs(backup_dir, exist_ok=True)
        manifest = {"existed": {}, "created": []}

        for rel in prop["target_files"]:
            if is_protected_path(rel):
                return {"ok": False, "blocked_security": True, "error": f"защищённый файл запрещён: {rel}"}
            src_in_copy = _resolve_in_root(prop["isolated_copy"], rel)
            dst_in_repo = _resolve_in_root(self.repo_root, rel)
            if os.path.isfile(dst_in_repo):
                b_file = os.path.join(backup_dir, rel.replace("/", "__"))
                shutil.copy2(dst_in_repo, b_file)
                manifest["existed"][rel] = b_file
            else:
                manifest["created"].append(rel)
            os.makedirs(os.path.dirname(dst_in_repo), exist_ok=True)
            shutil.copy2(src_in_copy, dst_in_repo)

        with open(os.path.join(backup_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        prop["backup_dir"] = backup_dir
        prop["status"] = "applied"
        prop["applied_at"] = time.time()
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": True, "proposal_id": proposal_id, "backup_dir": backup_dir, "applied_files": list(prop["target_files"])}

    def rollback_proposal(self, proposal_id: str) -> dict:
        """Откатить применённое предложение из резервной копии."""
        prop = self._proposals.get(proposal_id)
        if not prop or not prop.get("backup_dir"):
            return {"ok": False, "error": "резервная копия для отката не найдена"}
        manifest_path = os.path.join(prop["backup_dir"], "manifest.json")
        if not os.path.isfile(manifest_path):
            return {"ok": False, "error": "манифест резервной копии отсутствует"}

        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        restored = []
        for rel, b_file in (manifest.get("existed") or {}).items():
            dst = _resolve_in_root(self.repo_root, rel)
            if os.path.isfile(b_file):
                shutil.copy2(b_file, dst)
                restored.append(rel)
        for rel in (manifest.get("created") or []):
            dst = _resolve_in_root(self.repo_root, rel)
            if os.path.isfile(dst):
                os.remove(dst)
                restored.append(rel)

        prop["status"] = "rolled_back"
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": True, "proposal_id": proposal_id, "restored_files": restored}

    def cleanup_isolated_copy(self, proposal_id: str) -> dict:
        """Удалить временный git worktree или копию после завершения цикла."""
        prop = self._proposals.get(proposal_id)
        if not prop or not prop.get("isolated_copy"):
            return {"ok": True, "cleaned": False}
        copy_dir = prop["isolated_copy"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if prop.get("is_git_worktree"):
            subprocess.run(
                ["git", "worktree", "remove", "--force", copy_dir],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=flags,
            )
        if os.path.exists(copy_dir):
            shutil.rmtree(copy_dir, ignore_errors=True)
        prop["isolated_copy"] = ""
        prop["is_git_worktree"] = False
        prop["updated_at"] = time.time()
        self._save_proposals()
        return {"ok": True, "cleaned": True}
