"""Движок практического самообучения, объективной верификации навыков и версионируемого экспорта SKILL.md (LEARN-001 / SKILL-001).

Каждый навык проверяется независимой объективной функцией `verify_fn` (файлы, синтаксис, тесты,
состояние), а не самооценкой языковой модели. Практика строго ограничена `ExecutionContext`.
"""
import ast
from dataclasses import dataclass, field
import json
import os
import shutil
import subprocess
import sys
import time

import execution_runtime
import tool_registry

VALID_SKILL_STATUSES = (
    "Planned",
    "Researching",
    "Knowledge Collected",
    "Practice Started",
    "Verified",
    "Repeatedly Verified",
    "Outdated",
    "Requires Revalidation",
)


@dataclass
class LearningExercise:
    """Одно воспроизводимое практическое упражнение с независимой объективной проверкой."""

    exercise_id: str
    title: str
    description: str
    action_fn: object
    verify_fn: object


@dataclass
class LearningCurriculum:
    """Учебная программа освоения приложения или инструмента."""

    app_id: str
    title: str
    goal: str
    app_version: str = "any"
    sources: list = field(default_factory=list)
    exercises: list = field(default_factory=list)
    limitations: list = field(default_factory=list)


def _run_python_tests_in(workspace_dir: str, timeout: float = 20.0) -> tuple[int, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"],
        cwd=workspace_dir,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        creationflags=flags,
    )
    output = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    return res.returncode, output


def build_vscode_curriculum() -> LearningCurriculum:
    """Построить воспроизводимый практический курс освоения рабочего цикла VS Code + Python-проекта."""

    def ex1_action(ws: str) -> dict:
        os.makedirs(ws, exist_ok=True)
        readme = os.path.join(ws, "README.md")
        with open(readme, "w", encoding="utf-8") as f:
            f.write("# Mikee Practice Project\n\nСоздано в рамках практического упражнения VS Code.\n")
        return {"file": "README.md"}

    def ex1_verify(ws: str) -> bool:
        readme = os.path.join(ws, "README.md")
        if not os.path.isfile(readme):
            return False
        content = open(readme, "r", encoding="utf-8").read()
        return "Mikee Practice Project" in content

    def ex2_action(ws: str) -> dict:
        app_py = os.path.join(ws, "app.py")
        test_py = os.path.join(ws, "test_app.py")
        with open(app_py, "w", encoding="utf-8") as f:
            f.write("def add(a: int, b: int) -> int:\n    return a + b\n")
        with open(test_py, "w", encoding="utf-8") as f:
            f.write(
                "import unittest\n"
                "from app import add\n\n"
                "class TestApp(unittest.TestCase):\n"
                "    def test_add(self):\n"
                "        self.assertEqual(add(2, 3), 5)\n"
            )
        return {"files": ["app.py", "test_app.py"]}

    def ex2_verify(ws: str) -> bool:
        for fn in ("app.py", "test_app.py"):
            p = os.path.join(ws, fn)
            if not os.path.isfile(p):
                return False
            try:
                ast.parse(open(p, "r", encoding="utf-8").read(), filename=fn)
            except SyntaxError:
                return False
        return True

    def ex3_action(ws: str) -> dict:
        app_py = os.path.join(ws, "app.py")
        text = open(app_py, "r", encoding="utf-8").read()
        if "def multiply" not in text:
            text += "\n\ndef multiply(a: int, b: int) -> int:\n    return a * b\n"
            with open(app_py, "w", encoding="utf-8") as f:
                f.write(text)
        test_py = os.path.join(ws, "test_app.py")
        t_text = open(test_py, "r", encoding="utf-8").read()
        if "test_multiply" not in t_text:
            t_text = t_text.replace("from app import add", "from app import add, multiply")
            t_text += "\n    def test_multiply(self):\n        self.assertEqual(multiply(3, 4), 12)\n"
            with open(test_py, "w", encoding="utf-8") as f:
                f.write(t_text)
        return {"updated": ["app.py", "test_app.py"]}

    def ex3_verify(ws: str) -> bool:
        app_txt = open(os.path.join(ws, "app.py"), "r", encoding="utf-8").read()
        test_txt = open(os.path.join(ws, "test_app.py"), "r", encoding="utf-8").read()
        return ("def multiply" in app_txt) and ("test_multiply" in test_txt)

    def ex4_action(ws: str) -> dict:
        code, out = _run_python_tests_in(ws)
        return {"returncode": code, "output": out[:400]}

    def ex4_verify(ws: str) -> bool:
        code, out = _run_python_tests_in(ws)
        return code == 0 and ("OK" in out)

    def ex5_action(ws: str) -> dict:
        # Проверяем цикл: намеренная ошибка -> обнаружение тестом -> исправление -> повторная проверка
        app_py = os.path.join(ws, "app.py")
        orig = open(app_py, "r", encoding="utf-8").read()
        broken = orig.replace("return a * b", "return a - b")
        with open(app_py, "w", encoding="utf-8") as f:
            f.write(broken)
        fail_code, _ = _run_python_tests_in(ws)
        with open(app_py, "w", encoding="utf-8") as f:
            f.write(orig)
        fixed_code, _ = _run_python_tests_in(ws)
        return {"detected_failure": fail_code != 0, "recovered": fixed_code == 0}

    def ex5_verify(ws: str) -> bool:
        code, out = _run_python_tests_in(ws)
        return code == 0 and ("OK" in out)

    return LearningCurriculum(
        app_id="vscode",
        title="Visual Studio Code — Python Workspace",
        goal="Создать, отредактировать, протестировать и восстановить после ошибки Python-проект в разрешённой папке",
        app_version="1.x",
        sources=[
            "https://code.visualstudio.com/docs/python/python-tutorial",
            "https://code.visualstudio.com/docs/editor/workspaces",
        ],
        exercises=[
            LearningExercise("workspace_init", "Инициализация рабочей папки", "Создать README.md в разрешённой области", ex1_action, ex1_verify),
            LearningExercise("python_project_create", "Создание Python-проекта", "Создать app.py и test_app.py с проверкой AST", ex2_action, ex2_verify),
            LearningExercise("search_and_edit", "Поиск и правка кода", "Добавить функцию multiply и тест для неё", ex3_action, ex3_verify),
            LearningExercise("terminal_run_and_test", "Запуск тестов в терминале", "Выполнить unittest и подтвердить код возврата 0", ex4_action, ex4_verify),
            LearningExercise("error_recovery", "Обнаружение и исправление ошибки", "Смоделировать баг, поймать тестом и восстановить рабочий код", ex5_action, ex5_verify),
        ],
        limitations=[
            "Упражнения проверяют файловый и терминальный цикл Python-проекта локально; интерактивные клики UIA внутри GUI VS Code требуют реальной Windows-среды.",
        ],
    )


class LearningEngine:
    """Движок практического обучения с объективной верификацией и версионированием SKILL.md."""

    def __init__(self, *, runtime: execution_runtime.ToolRuntime = None):
        self.runtime = runtime or execution_runtime.RUNTIME

    def run_practice(
        self,
        curriculum: LearningCurriculum,
        *,
        practice_dir: str,
        ctx: execution_runtime.ExecutionContext,
        repeat_count: int = 1,
        explicit_consent: bool = True,
    ) -> dict:
        """Выполнить практический курс в разрешённом каталоге с объективной проверкой каждого шага."""
        abs_dir = os.path.abspath(practice_dir)
        if not ctx.is_path_allowed(abs_dir):
            return {
                "ok": False,
                "status": "Planned",
                "error": f"каталог практики вне разрешённой области ExecutionContext: {abs_dir}",
                "runs": [],
            }

        repeats = max(1, int(repeat_count))
        runs = []
        verified_runs = 0
        status = "Practice Started"

        for run_idx in range(1, repeats + 1):
            if ctx.is_cancelled():
                return {
                    "ok": False,
                    "cancelled": True,
                    "status": status,
                    "verified_runs": verified_runs,
                    "runs": runs,
                    "error": "практика отменена пользователем",
                }
            ex_results = []
            all_passed = True
            for ex in curriculum.exercises:
                if ctx.is_cancelled():
                    all_passed = False
                    ex_results.append({"id": ex.exercise_id, "ok": False, "verified": False, "error": "отменено"})
                    break
                desc = tool_registry.ToolDescriptor(
                    name=f"learn.{curriculum.app_id}.{ex.exercise_id}"[:60],
                    origin="code_agent",
                    effect="write",
                    title=ex.title[:160],
                    auto_approve=False,
                )
                res = self.runtime.execute(
                    ctx,
                    desc,
                    lambda _fn=ex.action_fn: _fn(abs_dir),
                    explicit_consent=explicit_consent,
                    verify=lambda _val, _vfn=ex.verify_fn: bool(_vfn(abs_dir)),
                )
                ex_results.append({
                    "id": ex.exercise_id,
                    "title": ex.title,
                    "ok": res.ok,
                    "verified": res.verified,
                    "status": res.status,
                    "error": res.error,
                    "detail": res.value if isinstance(res.value, dict) else {},
                })
                if not (res.ok and res.verified):
                    all_passed = False
                    break

            runs.append({"run": run_idx, "passed": all_passed, "exercises": ex_results})
            if all_passed:
                verified_runs += 1

        if verified_runs >= 2 and verified_runs == repeats:
            status = "Repeatedly Verified"
        elif verified_runs >= 1 and verified_runs == repeats:
            status = "Verified"
        else:
            status = "Practice Started"

        return {
            "ok": verified_runs == repeats,
            "app_id": curriculum.app_id,
            "title": curriculum.title,
            "status": status,
            "verified_runs": verified_runs,
            "total_runs": repeats,
            "practice_dir": abs_dir,
            "runs": runs,
            "checked_at": time.time(),
        }

    def export_skill_package(
        self,
        curriculum: LearningCurriculum,
        practice_report: dict,
        *,
        skills_root: str,
    ) -> dict:
        """Сохранить проверенный навык в структуре Agent Skills (SKILL.md, references/, tests/, versions/) с версионированием."""
        status = str(practice_report.get("status") or "Planned")
        if status not in ("Verified", "Repeatedly Verified"):
            return {
                "ok": False,
                "error": f"экспорт запрещён: навык не подтверждён объективно (текущий статус: {status})",
            }

        app_dir = os.path.join(os.path.abspath(skills_root), "applications", curriculum.app_id)
        refs_dir = os.path.join(app_dir, "references")
        tests_dir = os.path.join(app_dir, "tests")
        versions_dir = os.path.join(app_dir, "versions")
        os.makedirs(refs_dir, exist_ok=True)
        os.makedirs(tests_dir, exist_ok=True)
        os.makedirs(versions_dir, exist_ok=True)

        meta_path = os.path.join(app_dir, "meta.json")
        prev_ver = 0
        if os.path.isfile(meta_path):
            try:
                prev_ver = int(json.loads(open(meta_path, "r", encoding="utf-8").read()).get("version", 0))
            except Exception:
                prev_ver = 0
        new_ver = prev_ver + 1

        ex_lines = "\n".join(f"- `{ex.exercise_id}` — {ex.title}: {ex.description}" for ex in curriculum.exercises)
        src_lines = "\n".join(f"- {s}" for s in (curriculum.sources or []))
        lim_lines = "\n".join(f"- {x}" for x in (curriculum.limitations or []))
        skill_md = (
            "---\n"
            f"name: {curriculum.app_id}\n"
            f"title: {curriculum.title}\n"
            f"version: {new_ver}\n"
            f"status: {status}\n"
            f"app_version: {curriculum.app_version}\n"
            "---\n\n"
            f"# {curriculum.title}\n\n"
            f"## Цель\n{curriculum.goal}\n\n"
            f"## Подтверждённые операции\n{ex_lines}\n\n"
            f"## Источники\n{src_lines or '- Локальная практика'}\n\n"
            f"## Известные ограничения\n{lim_lines or '- Нет'}\n"
        )

        meta = {
            "app_id": curriculum.app_id,
            "title": curriculum.title,
            "version": new_ver,
            "status": status,
            "app_version": curriculum.app_version,
            "verified_runs": practice_report.get("verified_runs", 0),
            "checked_at": practice_report.get("checked_at", time.time()),
            "sources": list(curriculum.sources or []),
            "limitations": list(curriculum.limitations or []),
        }

        with open(os.path.join(app_dir, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(skill_md)
        with open(os.path.join(refs_dir, "sources.md"), "w", encoding="utf-8") as f:
            f.write("# Источники\n\n" + (src_lines or "- Локальная практика") + "\n")
        with open(os.path.join(tests_dir, "exercises.json"), "w", encoding="utf-8") as f:
            json.dump(practice_report.get("runs", []), f, ensure_ascii=False, indent=2)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        # Снимок версии для отката
        ver_snap = os.path.join(versions_dir, f"v{new_ver}")
        os.makedirs(ver_snap, exist_ok=True)
        shutil.copy2(os.path.join(app_dir, "SKILL.md"), os.path.join(ver_snap, "SKILL.md"))
        shutil.copy2(meta_path, os.path.join(ver_snap, "meta.json"))

        return {"ok": True, "app_id": curriculum.app_id, "version": new_ver, "status": status, "path": app_dir}

    def rollback_skill_version(self, app_id: str, target_version: int, *, skills_root: str) -> dict:
        """Откатить SKILL.md и meta.json на ранее сохранённую версию."""
        app_dir = os.path.join(os.path.abspath(skills_root), "applications", app_id)
        snap = os.path.join(app_dir, "versions", f"v{int(target_version)}")
        snap_md = os.path.join(snap, "SKILL.md")
        snap_meta = os.path.join(snap, "meta.json")
        if not (os.path.isfile(snap_md) and os.path.isfile(snap_meta)):
            return {"ok": False, "error": f"версия v{target_version} не найдена для {app_id}"}
        shutil.copy2(snap_md, os.path.join(app_dir, "SKILL.md"))
        shutil.copy2(snap_meta, os.path.join(app_dir, "meta.json"))
        return {"ok": True, "app_id": app_id, "restored_version": int(target_version)}
