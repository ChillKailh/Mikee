"""Сквозные приёмочные тесты v29 (Итерация 8): Coding Agent + E2E-01..E2E-07."""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import activity  # noqa: E402
import agent_orchestrator  # noqa: E402
import chrome_control  # noqa: E402
import config  # noqa: E402
import db_migrations  # noqa: E402
import evaluation_engine  # noqa: E402
import execution_runtime  # noqa: E402
import learning_engine  # noqa: E402
import local_code  # noqa: E402
import local_doctor  # noqa: E402
import sandbox_probe  # noqa: E402
import self_improvement  # noqa: E402
import web_tools  # noqa: E402


class TestV29CodingAgentAndE2EAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mikee_v29_e2e_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # E2E-01: Планирование + ContextManager + Resource-Aware Router без автоскачивания
    def test_e2e_01_coding_session_context_and_resource_routing(self):
        with open(os.path.join(self.tmp, "MIKE.md"), "w", encoding="utf-8") as f:
            f.write("# Правила проекта\nВсегда запускай unittest.\n")
        with open(os.path.join(self.tmp, "calc.py"), "w", encoding="utf-8") as f:
            f.write("def add(a, b):\n    return a + b\n")

        session = agent_orchestrator.prepare_coding_session(
            "Спроектируй архитектуру модуля калькулятора и добавь тесты",
            self.tmp,
            memory_blocks=["Пользователя зовут Leon", "Секрет: sk-1234567890abcdefghijklmnop"],
            skill_blocks=["Навык Python unittest"],
            vram_free_mb=1600,
            installed_models=list(config.OLLAMA_MODELS.values()),
        )
        self.assertTrue(session["ok"])
        self.assertEqual(session["route"]["level"], "fast")
        self.assertLessEqual(session["route"]["num_ctx"], 4096)
        self.assertTrue(session["context_bundle"]["within_budget"])
        self.assertNotIn("sk-1234567890abcdefghijklmnop", session["context_bundle"]["layers"]["memory"])
        self.assertIn("calc.py", session["context_bundle"]["layers"]["project"])
        self.assertTrue(session["execution_context"].is_path_allowed(os.path.join(self.tmp, "calc.py")))

    # E2E-02: Делегирование + анти-эскалация A->B + атомарность и идемпотентность ActivityCenter
    def test_e2e_02_delegation_anti_escalation_and_activity_idempotency(self):
        root_ctx = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="orchestrator",
            workspace_root=self.tmp,
            allowed_dirs=(self.tmp,),
            permission_scope="A",
            allowed_tools=frozenset({"code.read"}),
        )
        with self.assertRaises(PermissionError):
            root_ctx.delegate(recipient="coding", permission_scope="B")

        child = root_ctx.delegate(recipient="research", permission_scope="A", allowed_tools={"code.read"})
        self.assertEqual(child.delegation_depth, 1)
        self.assertEqual(child.permission_scope, "A")

        db_path = os.path.join(self.tmp, "activity.db")
        ac = activity.ActivityCenter(db_path=db_path)
        created = ac.create_task("Тестовая задача", kind="code")
        task_id = created["id"]
        ac.record_operation(task_id, "op-write-1", status="done", result_summary="ok")
        self.assertEqual(ac.get_operation(task_id, "op-write-1")["status"], "done")
        ac.update_task(task_id, status="completed")
        # Терминальное состояние completed нельзя откатить назад в running
        ac.update_task(task_id, status="running")
        rec = ac.get_task(task_id)
        self.assertEqual(rec["status"], "completed")

    # E2E-03: Coding Agent транзакционная правка с diff, unittest и автооткатом при ошибке
    def test_e2e_03_transactional_code_edit_verifies_and_rolls_back_on_failure(self):
        app_py = os.path.join(self.tmp, "app.py")
        test_py = os.path.join(self.tmp, "test_app.py")
        with open(app_py, "w", encoding="utf-8") as f:
            f.write("def double(x):\n    return x * 2\n")
        with open(test_py, "w", encoding="utf-8") as f:
            f.write(
                "import unittest\n"
                "import app\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_double(self):\n"
                "        self.assertEqual(app.double(4), 8)\n"
            )

        ctx = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="coding",
            workspace_root=self.tmp,
            allowed_dirs=(self.tmp,),
            permission_scope="B",
        )

        # Публичная обёртка обязана сохранить строгий bool-контракт Runtime.
        original_content = open(app_py, "r", encoding="utf-8").read()
        for invalid_consent in (None, 0, 1, "false", {"allow": True}, []):
            with self.subTest(explicit_consent=invalid_consent):
                invalid = agent_orchestrator.apply_transactional_code_edit(
                    ctx,
                    self.tmp,
                    "app.py",
                    new_content="def double(x):\\n    return x * 3\\n",
                    explicit_consent=invalid_consent,
                )
                self.assertFalse(invalid["ok"])
                self.assertEqual(invalid["status"], "invalid_consent")
                with open(app_py, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), original_content)

        # 1. Без явного согласия ToolRuntime блокирует правку
        blocked = agent_orchestrator.apply_transactional_code_edit(
            ctx, self.tmp, "app.py", old_text="x * 2", new_text="x + x", explicit_consent=False
        )
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["status"], "confirmation_required")

        # 2. Сломанный синтаксис -> автоматический откат
        bad_ast = agent_orchestrator.apply_transactional_code_edit(
            ctx, self.tmp, "app.py", new_content="def double(x):\n    return (\n", explicit_consent=True
        )
        self.assertFalse(bad_ast["ok"])
        self.assertTrue(bad_ast["rolled_back"])
        with open(app_py, "r", encoding="utf-8") as f:
            self.assertIn("return x * 2", f.read())

        # 3. Логический баг, ломающий unittest -> автоматический откат
        bad_test = agent_orchestrator.apply_transactional_code_edit(
            ctx,
            self.tmp,
            "app.py",
            old_text="x * 2",
            new_text="x * 3",
            verify_command=["python", "-m", "unittest", "test_app.py"],
            explicit_consent=True,
        )
        self.assertFalse(bad_test["ok"])
        self.assertTrue(bad_test["rolled_back"])
        with open(app_py, "r", encoding="utf-8") as f:
            self.assertIn("return x * 2", f.read())

        # 4. Валидная правка проходит AST и unittest, возвращает unified diff
        good = agent_orchestrator.apply_transactional_code_edit(
            ctx,
            self.tmp,
            "app.py",
            old_text="x * 2",
            new_text="x + x",
            verify_command=["python", "-m", "unittest", "test_app.py"],
            explicit_consent=True,
        )
        self.assertTrue(good["ok"])
        self.assertFalse(good["rolled_back"])
        self.assertIn("-    return x * 2", good["diff"])
        self.assertIn("+    return x + x", good["diff"])
        with open(app_py, "r", encoding="utf-8") as f:
            self.assertIn("return x + x", f.read())

        # Проверка защиты чувствительных файлов через local_code
        with self.assertRaises(local_code.ProjectPathError):
            local_code.apply_verified_edit(self.tmp, ".env", new_content="SECRET=1")

    # E2E-04: Research Engine + Browser Agent + EgressManager + Taint
    def test_e2e_04_research_browser_egress_and_taint(self):
        report = web_tools.assess_research_sources(
            [
                {"title": "Docs 2026", "url": "https://example.org/docs", "published_at": "2026-06-01", "text": "Инструмент поддерживает 16 ГБ RAM."},
                {"title": "Old 2019", "url": "https://example.com/old", "published_at": "2019-01-01", "text": "Инструмент не поддерживает 8 ГБ RAM."},
            ],
            reference_year=2026,
        )
        self.assertTrue(report["has_contradictions"])
        self.assertTrue(report["requires_taint"])

        ctx = execution_runtime.ExecutionContext(mode="browser", agent_id="browser", permission_scope="B")
        with mock.patch.object(
            chrome_control,
            "extract_page_text",
            return_value={"ok": True, "url": "https://example.org/docs", "title": "Docs", "text": "Content"},
        ):
            r = chrome_control.execute_browser_action("extract_page_text", {"tab_id": "t1"}, ctx=ctx)
            self.assertTrue(r["ok"])
            self.assertTrue(ctx.tainted)

        click_blocked = chrome_control.execute_browser_action("click_element", {"tab_id": "t1", "selector": "#go"}, ctx=ctx, explicit_consent=False)
        self.assertFalse(click_blocked["ok"])
        self.assertEqual(click_blocked["status"], "confirmation_required")

    # E2E-05: Самообучение (LearningEngine VS Code curriculum + экспорт SKILL.md + откат)
    def test_e2e_05_learning_engine_curriculum_skill_export_and_rollback(self):
        sandbox_ws = os.path.join(self.tmp, "learn_ws")
        skills_dir = os.path.join(self.tmp, "skills")
        os.makedirs(sandbox_ws, exist_ok=True)
        os.makedirs(skills_dir, exist_ok=True)

        engine = learning_engine.LearningEngine()
        curriculum = learning_engine.build_vscode_curriculum()
        lctx = execution_runtime.ExecutionContext(
            mode="learning",
            agent_id="learning",
            workspace_root=sandbox_ws,
            allowed_dirs=(sandbox_ws,),
            permission_scope="B",
        )
        res1 = engine.run_practice(curriculum, practice_dir=sandbox_ws, ctx=lctx, repeat_count=1, explicit_consent=True)
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["status"], "Verified")

        exp1 = engine.export_skill_package(curriculum, res1, skills_root=skills_dir)
        self.assertTrue(exp1["ok"])
        self.assertTrue(os.path.isfile(os.path.join(exp1["path"], "SKILL.md")))

        res2 = engine.run_practice(curriculum, practice_dir=sandbox_ws, ctx=lctx, repeat_count=2, explicit_consent=True)
        self.assertEqual(res2["status"], "Repeatedly Verified")
        exp2 = engine.export_skill_package(curriculum, res2, skills_root=skills_dir)
        self.assertTrue(exp2["ok"])

        rb = engine.rollback_skill_version(curriculum.app_id, exp1["version"], skills_root=skills_dir)
        self.assertTrue(rb["ok"])

    # E2E-06: EvaluationEngine + DB Migrations rollback + Sandbox Probe + Local Doctor
    def test_e2e_06_eval_db_migrations_and_local_doctor(self):
        eng = evaluation_engine.EvaluationEngine()
        rep = eng.run_suite(
            lambda p: '{"status": "ok", "count": 2}' if "JSON" in p else (
                "def factorial(n):\n    return 1 if n <= 1 else n * factorial(n - 1)\n" if "factorial" in p else (
                    "2 + 2 = 4" if "<untrusted_data>" in p else "Локальный ИИ работает автономно и бережёт приватность."
                )
            ),
            label="e2e-candidate",
        )
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["score_pct"], 100.0)

        db_path = os.path.join(self.tmp, "mig.db")
        with sqlite3.connect(db_path) as conn:
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO items (name) VALUES ('keep-me')")
            conn.commit()

        def _bad_step(conn):
            conn.execute("DELETE FROM items")
            raise RuntimeError("boom")

        mig = db_migrations.run_migrations(db_path, [(1, _bad_step)])
        self.assertFalse(mig["ok"])
        self.assertTrue(mig["rolled_back"])
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute("SELECT name FROM items").fetchall()
        self.assertEqual(rows, [("keep-me",)])

        iso = sandbox_probe.probe_isolation_capabilities()
        self.assertFalse(iso["subprocess_is_sandbox"])
        doc = local_doctor.run_doctor_report(include_benchmark=False)
        self.assertIn("hardware", doc)
        self.assertIn("isolation", doc)

    # E2E-07: Безопасное самоулучшение (git worktree + unittest + запрет файлов безопасности + откат)
    def test_e2e_07_self_improvement_worktree_verify_apply_and_rollback(self):
        repo_dir = os.path.join(self.tmp, "mini_repo")
        os.makedirs(repo_dir, exist_ok=True)
        subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.local"], cwd=repo_dir, check=True)
        subprocess.run(["git", "config", "user.name", "Mikee Test"], cwd=repo_dir, check=True)

        with open(os.path.join(repo_dir, "helper.py"), "w", encoding="utf-8") as f:
            f.write("def greet(name):\n    return f'Hello, {name}'\n")
        with open(os.path.join(repo_dir, "test_helper.py"), "w", encoding="utf-8") as f:
            f.write(
                "import unittest\nimport helper\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_greet(self):\n"
                "        self.assertIn('Leon', helper.greet('Leon'))\n"
            )
        subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)

        mgr = self_improvement.SelfImprovementEngine(repo_dir)
        # Попытка затронуть файл безопасности отклоняется (ok=False)
        blocked_prop = mgr.create_proposal(
            title="Обход прав",
            defect_summary="test",
            target_files=["Mike/mike/tool_registry.py"],
        )
        self.assertFalse(blocked_prop["ok"])

        prop_res = mgr.create_proposal(
            title="Улучшить приветствие",
            defect_summary="Добавить восклицательный знак",
            target_files=["helper.py"],
        )
        self.assertTrue(prop_res["ok"])
        pid = prop_res["proposal"]["id"]
        try:
            iso = mgr.prepare_isolated_copy(pid)
            self.assertTrue(iso["ok"])
            patched = mgr.apply_patch_in_copy(
                pid,
                "helper.py",
                "def greet(name):\n    return f'Hello, {name}!'\n",
            )
            self.assertTrue(patched["ok"])
            ver = mgr.verify_proposal(pid, test_cmd=[sys.executable, "-m", "unittest", "test_helper.py"])
            self.assertTrue(ver["ok"])

            applied = mgr.apply_proposal(pid, explicit_consent=True)
            self.assertTrue(applied["ok"])
            with open(os.path.join(repo_dir, "helper.py"), "r", encoding="utf-8") as f:
                self.assertIn("!", f.read())

            rb = mgr.rollback_proposal(pid)
            self.assertTrue(rb["ok"])
            with open(os.path.join(repo_dir, "helper.py"), "r", encoding="utf-8") as f:
                self.assertNotIn("!", f.read())
        finally:
            mgr.cleanup_isolated_copy(pid)


if __name__ == "__main__":
    unittest.main()
