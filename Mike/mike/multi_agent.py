"""Динамическая мультиагентная система Mike (только локальные модели Ollama, квоты 6 ГБ VRAM / 16 ГБ RAM, tool-enabled coder и tester)."""
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import threading

import checkpoints
import local_llm
import performance

SPECIALIZATIONS = {
    "researcher": "Исследователь: поиск фактов, документации и контекста без изменения файлов.",
    "architect": "Архитектор: проектирование структуры модулей, интерфейсов и рисков.",
    "coder": "Программист: реализация изменений в коде с учётом существующих правил и контрольных точек.",
    "tester": "Тестировщик: составление и реальный запуск тестов, проверка синтаксиса и поиск регрессий.",
    "security_auditor": "Аудитор безопасности: проверка разрешений, путей, секретов и опасных вызовов.",
    "analyst": "Аналитик: сравнение вариантов, оценка производительности и ограничений.",
    "tech_writer": "Технический писатель: обновление документации и инструкций.",
}

_KEYWORDS = {
    "researcher": ("найди", "исследуй", "изучи", "документац", "источник", "сравни"),
    "architect": ("архитектур", "спроектируй", "структур", "модул", "дизайн"),
    "coder": ("реализуй", "напиши", "исправь", "добавь", "код", "рефактор", "баг"),
    "tester": ("тест", "проверь", "покрыт", "регресс", "ci"),
    "security_auditor": ("безопасн", "уязвим", "разрешен", "аудит", "секрет", "доступ"),
    "analyst": ("проанализируй", "оцени", "производительност", "метрик", "нагрузк"),
    "tech_writer": ("документ", "инструкц", "readme", "roadmap", "опиши"),
}

_MAX_FILE_READ_CHARS = 12000
_MAX_TOTAL_CONTEXT_CHARS = 24000


def _resolve_safe_project_path(project_root: str, rel_or_abs: str) -> str:
    """Проверить, что путь строго внутри project_root (без path traversal и выхода по symlink)."""
    root_real = os.path.realpath(os.path.abspath(project_root))
    raw = str(rel_or_abs or "").strip()
    if not raw:
        raise ValueError("Пустой путь к файлу проекта.")
    candidate = raw if os.path.isabs(raw) else os.path.join(root_real, raw)
    target_real = os.path.realpath(os.path.abspath(candidate))
    if os.path.commonpath([root_real, target_real]) != root_real:
        raise ValueError(f"Путь выходит за пределы проекта: {rel_or_abs}")
    return target_real


def _extract_coder_edits(raw_output: str) -> list:
    """Извлечь структурированный список правок из ответа coder (JSON или ```json ... ```)."""
    text = str(raw_output or "").strip()
    if not text:
        return []
    candidates = [text]
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE):
        candidates.append(m.group(1).strip())
    for chunk in candidates:
        try:
            parsed = json.loads(chunk)
        except Exception:
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("edits"), list):
            return [e for e in parsed["edits"] if isinstance(e, dict) and e.get("path")]
    return []


def _check_python_syntax(paths: list) -> list:
    """Проверить синтаксис изменённых .py файлов через ast.parse."""
    errors = []
    for p in paths:
        if not str(p).lower().endswith(".py") or not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                ast.parse(f.read(), filename=p)
        except SyntaxError as exc:
            errors.append(f"{os.path.basename(p)}:{exc.lineno}: {exc.msg}")
        except Exception as exc:
            errors.append(f"{os.path.basename(p)}: {type(exc).__name__}: {exc}")
    return errors


def _run_project_tests(project_root: str, test_command: str = "", timeout: float = 45.0) -> dict:
    """Выполнить тесты проекта в песочнице project_root (для субагента tester)."""
    root = os.path.abspath(project_root)
    if not os.path.isdir(root):
        return {"ok": False, "executed": False, "error": "Папка проекта не найдена."}
    cmd_str = str(test_command or "").strip()
    if cmd_str:
        argv = [
            (a[1:-1] if len(a) >= 2 and a[0] == a[-1] and a[0] in ('"', "'") else a)
            for a in shlex.split(cmd_str, posix=(os.name != "nt"))
        ]
    else:
        argv = [sys.executable, "-m", "unittest", "discover", "-s", "tests"] if os.path.isdir(os.path.join(root, "tests")) else [sys.executable, "-m", "unittest"]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(5.0, float(timeout)),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            creationflags=creationflags,
        )
        return {
            "ok": proc.returncode == 0,
            "executed": True,
            "command": " ".join(argv),
            "returncode": int(proc.returncode),
            "stdout": (proc.stdout or "")[-6000:],
            "stderr": (proc.stderr or "")[-6000:],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "executed": True, "command": " ".join(argv), "returncode": -1, "error": f"Таймаут тестов ({timeout:.0f} с)."}
    except Exception as exc:
        return {"ok": False, "executed": False, "command": " ".join(argv), "returncode": -1, "error": f"{type(exc).__name__}: {exc}"}


class MultiAgentCoordinator:
    """Координатор субагентов: динамический подбор ролей, блокировка конфликтующих файлов, чекпоинты и контроль ресурсов."""

    def __init__(self, *, activity=None, runner=None):
        self.activity = activity
        self.runner = runner or self._default_ollama_runner
        self._file_locks = {}
        self._locks_guard = threading.Lock()

    def _lock_for_file(self, path: str) -> threading.Lock:
        norm = os.path.normcase(os.path.abspath(path))
        with self._locks_guard:
            if norm not in self._file_locks:
                self._file_locks[norm] = threading.Lock()
            return self._file_locks[norm]

    @staticmethod
    def select_specializations(task: str) -> list:
        """Динамически определить нужные специализации субагентов по сути задачи."""
        low = str(task or "").lower()
        selected = []
        for role, hints in _KEYWORDS.items():
            if any(h in low for h in hints):
                selected.append(role)
        if not selected:
            selected = ["analyst", "coder"]
        return selected

    @staticmethod
    def _default_ollama_runner(role: str, prompt: str, *, model: str, context: str = "") -> str:
        messages = [
            {"role": "system", "content": f"Ты субагент Mike ({SPECIALIZATIONS.get(role, role)}). Отвечай кратко и по делу."},
            {"role": "user", "content": (f"Контекст:\n{context}\n\n" if context else "") + prompt},
        ]
        res = local_llm.chat(messages, model=model)
        return str((res.get("message") or {}).get("content") or "").strip()

    @staticmethod
    def _build_project_files_context(project_root: str, target_files: list) -> str:
        """Прочитать целевые файлы проекта для передачи в контекст coder/tester (с лимитом под 6 ГБ VRAM)."""
        if not project_root or not os.path.isdir(project_root) or not target_files:
            return ""
        parts = []
        total = 0
        for rel in target_files:
            try:
                full = _resolve_safe_project_path(project_root, rel)
            except ValueError:
                continue
            if not os.path.isfile(full):
                continue
            try:
                with open(full, "r", encoding="utf-8", errors="replace") as f:
                    body = f.read(_MAX_FILE_READ_CHARS)
            except OSError:
                continue
            disp = os.path.relpath(full, os.path.realpath(os.path.abspath(project_root))).replace("\\", "/")
            chunk = f"--- Файл: {disp} ---\n{body}"
            if total + len(chunk) > _MAX_TOTAL_CONTEXT_CHARS:
                break
            parts.append(chunk)
            total += len(chunk)
        return "\n\n".join(parts)

    def _apply_coder_edits(self, project_root: str, edits: list, *, checkpoint_store_dir: str = None) -> dict:
        """Создать контрольную точку и применить структурированные правки coder под per-file locks."""
        resolved = []
        rel_list = []
        root_real = os.path.realpath(os.path.abspath(project_root))
        for ed in edits:
            full = _resolve_safe_project_path(root_real, ed["path"])
            rel = os.path.relpath(full, root_real).replace("\\", "/")
            resolved.append((full, rel, ed))
            rel_list.append(rel)

        existing_rels = [rel for full, rel, _ in resolved if os.path.isfile(full)]
        cp = checkpoints.create_checkpoint(
            root_real,
            label="Мультиагент: перед правками coder",
            files=existing_rels or None,
            store_dir=checkpoint_store_dir,
        )

        diffs = []
        changed_paths = []
        locks = [self._lock_for_file(full) for full in sorted({f for f, _, _ in resolved})]
        for lk in locks:
            lk.acquire()
        try:
            for full, rel, ed in resolved:
                before = ""
                if os.path.isfile(full):
                    with open(full, "r", encoding="utf-8", errors="replace") as f:
                        before = f.read()
                if "content" in ed and ed["content"] is not None:
                    after = str(ed["content"])
                elif "old" in ed and "new" in ed:
                    old_s = str(ed["old"])
                    new_s = str(ed["new"])
                    if old_s not in before:
                        raise ValueError(f"Фрагмент для замены не найден в {rel}")
                    after = before.replace(old_s, new_s, 1)
                else:
                    continue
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
                diffs.append({"path": rel, "diff": diff_txt})
                changed_paths.append(full)
        finally:
            for lk in reversed(locks):
                lk.release()

        syntax_errors = _check_python_syntax(changed_paths)
        return {
            "ok": len(syntax_errors) == 0,
            "checkpoint_id": cp["id"],
            "changed_files": [d["path"] for d in diffs],
            "diffs": diffs,
            "syntax_errors": syntax_errors,
            "can_rollback": True,
        }

    def run_task(
        self,
        task: str,
        *,
        subtasks: list = None,
        model: str = None,
        context: str = "",
        profile: str = None,
        project_root: str = "",
        allow_edits: bool = False,
        test_command: str = "",
        checkpoint_store_dir: str = None,
        exec_ctx=None,
    ) -> dict:
        """Выполнить мультиагентную задачу с учётом лимитов VRAM/RAM, конфликтов по файлам, правок и тестов."""
        limits = performance.recommend_execution_limits(profile)
        chosen_model = model or local_llm.resolve_model("default")
        if not subtasks:
            roles = self.select_specializations(task)
            subtasks = [
                {"role": r, "prompt": f"Задача: {task}\nВыполни свою часть как {r}.", "target_files": [], "mutating": r == "coder"}
                for r in roles
            ]

        task_record = None
        if self.activity:
            task_record = self.activity.create_task(
                f"Мультиагентная задача: {task[:80]}",
                kind="multi_agent",
                model_used=chosen_model,
                safe_to_resume=not any(st.get("mutating") for st in subtasks),
            )

        # Проверяем конфликты по целевым файлам и ограничения ресурсов (6 ГБ VRAM / 16 ГБ RAM)
        all_targets = [os.path.normcase(os.path.abspath(f)) for st in subtasks for f in st.get("target_files", [])]
        has_file_conflict = len(all_targets) != len(set(all_targets))
        has_mutating = any(st.get("mutating") for st in subtasks) or bool(allow_edits)
        max_workers = 1 if (has_file_conflict or has_mutating or not limits["allow_parallel_heavy"]) else limits["max_parallel_agents"]

        import execution_runtime

        role_map = {
            "planner": "planning",
            "coder": "coding",
            "tester": "verification",
            "reviewer": "verification",
            "analyst": "research",
            "researcher": "research",
            "security": "security",
        }
        root_ctx = exec_ctx or execution_runtime.ExecutionContext(
            mode="code" if project_root else "chat",
            agent_id="orchestrator",
            workspace_root=project_root or "",
            allowed_dirs=(project_root,) if project_root else (),
            permission_scope="B" if allow_edits else "A",
        )

        results = []
        applied_diffs = []
        checkpoint_ids = []
        test_reports = []
        syntax_errors = []

        def _exec_one(idx: int, st: dict) -> dict:
            role = st.get("role", "analyst")
            child_role = role_map.get(role, "research")
            child_scope = "B" if (role == "coder" and allow_edits and root_ctx.permission_scope != "A") else "A"
            child_ctx = root_ctx.delegate(recipient=child_role, permission_scope=child_scope)
            if child_ctx.is_cancelled():
                return {
                    "index": idx,
                    "role": role,
                    "ok": False,
                    "cancelled": True,
                    "task_id": child_ctx.task_id,
                    "delegation_depth": child_ctx.delegation_depth,
                    "error": "Отменено контекстом выполнения",
                    "target_files": st.get("target_files") or [],
                }
            execution_runtime.RUNTIME.emit(execution_runtime.AgentEvent(
                event_type="TaskStarted",
                task_id=child_ctx.task_id,
                session_id=child_ctx.session_id,
                agent_id=child_ctx.agent_id,
                status="running",
            ))
            targets = st.get("target_files") or []
            locks = [self._lock_for_file(p) for p in sorted(set(targets))]
            for lk in locks:
                lk.acquire()
            try:
                files_ctx = self._build_project_files_context(project_root, targets) if project_root else ""
                eff_context = "\n\n".join(x for x in (context, files_ctx) if x)
                out = self.runner(role, st["prompt"], model=chosen_model, context=eff_context)
                rec = {
                    "index": idx,
                    "role": role,
                    "ok": True,
                    "output": out,
                    "target_files": targets,
                    "task_id": child_ctx.task_id,
                    "parent_task_id": child_ctx.parent_task_id,
                    "delegation_depth": child_ctx.delegation_depth,
                    "permission_scope": child_ctx.permission_scope,
                }
                execution_runtime.RUNTIME.emit(execution_runtime.AgentEvent(
                    event_type="TaskCompleted",
                    task_id=child_ctx.task_id,
                    session_id=child_ctx.session_id,
                    agent_id=child_ctx.agent_id,
                    status="completed",
                ))

                # Tool-enabled coder: если разрешены правки и указан project_root — применяем с чекпоинтом
                if role == "coder" and allow_edits and project_root and os.path.isdir(project_root):
                    edits = _extract_coder_edits(out)
                    if edits:
                        edit_res = self._apply_coder_edits(
                            project_root, edits, checkpoint_store_dir=checkpoint_store_dir
                        )
                        rec["edit_result"] = edit_res
                        if edit_res.get("checkpoint_id"):
                            checkpoint_ids.append(edit_res["checkpoint_id"])
                        applied_diffs.extend(edit_res.get("diffs") or [])
                        if edit_res.get("syntax_errors"):
                            syntax_errors.extend(edit_res["syntax_errors"])
                            rec["ok"] = False
                            rec["error"] = "Синтаксическая ошибка после правок: " + "; ".join(edit_res["syntax_errors"])

                # Tool-enabled tester: реальный запуск тестов проекта
                if role == "tester" and project_root and os.path.isdir(project_root) and (test_command or st.get("run_tests")):
                    t_res = _run_project_tests(project_root, test_command=st.get("test_command") or test_command)
                    rec["test_result"] = t_res
                    test_reports.append(t_res)
                    if t_res.get("executed") and not t_res.get("ok"):
                        rec["ok"] = False
                        rec["error"] = t_res.get("error") or f"Тесты завершились с кодом {t_res.get('returncode')}"

                return rec
            except Exception as exc:
                return {"index": idx, "role": role, "ok": False, "output": "", "error": f"{type(exc).__name__}: {exc}", "target_files": targets}
            finally:
                for lk in reversed(locks):
                    lk.release()

        if max_workers <= 1 or len(subtasks) <= 1:
            for idx, st in enumerate(subtasks):
                results.append(_exec_one(idx, st))
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = {pool.submit(_exec_one, idx, st): idx for idx, st in enumerate(subtasks)}
                for fut in as_completed(futs):
                    results.append(fut.result())
            results.sort(key=lambda r: r["index"])

        all_ok = all(r["ok"] for r in results) and len(syntax_errors) == 0
        summary = "\n\n".join(
            f"[{r['role']}] {r['output'] if r['ok'] else 'Ошибка: ' + r.get('error', '')}"
            for r in results
        )
        if self.activity and task_record:
            self.activity.update_task(
                task_record["id"],
                status="completed" if all_ok else "error",
                progress=100,
                subagents=[{"role": r["role"], "ok": r["ok"]} for r in results],
                result_summary=summary[:4000],
            )
        return {
            "ok": all_ok,
            "model": chosen_model,
            "execution_mode": "sequential" if max_workers <= 1 else f"parallel({max_workers})",
            "limits": limits,
            "subagents": results,
            "diffs": applied_diffs,
            "checkpoints": checkpoint_ids,
            "test_reports": test_reports,
            "syntax_errors": syntax_errors,
            "summary": summary,
        }
