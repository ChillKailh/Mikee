"""Тесты v25 (Итерация 4): безопасный Self-Improvement (E2E-07) и честная диагностика OS-изоляции (sandbox_probe)."""
import os
import subprocess
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import sandbox_probe  # noqa: E402
import self_improvement  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV25SelfImprovementAndSandboxProbe(unittest.TestCase):
    def test_self_improvement_blocks_security_files_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            eng = self_improvement.SelfImprovementEngine(td, state_dir=os.path.join(td, "_state"))
            for forbidden in (
                "Mike/mike/tool_registry.py",
                "Mike/mike/execution_runtime.py",
                "Mike/mike/egress_manager.py",
                "Mike/mike/secret_store.py",
                ".mike-ai/RULES.md",
                "Mike/AGENTS.md",
                "../outside.py",
            ):
                res = eng.create_proposal(
                    title="Попытка обойти защиту",
                    defect_summary="test",
                    target_files=[forbidden],
                )
                self.assertFalse(res["ok"], f"Expected refusal for {forbidden}")

    def test_self_improvement_full_e2e_worktree_verify_apply_and_rollback(self):
        with tempfile.TemporaryDirectory() as base:
            repo = os.path.join(base, "repo")
            state = os.path.join(base, "state")
            os.makedirs(repo, exist_ok=True)

            # Создаём реальный временный git-репозиторий с багом в calc.py
            with open(os.path.join(repo, "calc.py"), "w", encoding="utf-8") as f:
                f.write("def double(x):\n    return x + 1  # bug\n")
            with open(os.path.join(repo, "test_calc.py"), "w", encoding="utf-8") as f:
                f.write(
                    "import unittest\n"
                    "from calc import double\n\n"
                    "class TestCalc(unittest.TestCase):\n"
                    "    def test_double(self):\n"
                    "        self.assertEqual(double(5), 10)\n"
                )
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@local"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

            eng = self_improvement.SelfImprovementEngine(repo, state_dir=state)
            created = eng.create_proposal(
                title="Починить double()",
                defect_summary="double(5) возвращает 6 вместо 10",
                target_files=["calc.py"],
                rationale="Заменить x + 1 на x * 2",
            )
            self.assertTrue(created["ok"])
            pid = created["proposal"]["id"]

            # 1. Изолированная копия (git worktree)
            iso = eng.prepare_isolated_copy(pid)
            self.assertTrue(iso["ok"])
            self.assertTrue(iso["is_git_worktree"])

            # 2. Сначала патчим неверно -> verify_proposal должен упасть и apply должен быть запрещён
            eng.apply_patch_in_copy(pid, "calc.py", "def double(x):\n    return x + 2\n")
            ver_fail = eng.verify_proposal(pid)
            self.assertFalse(ver_fail["ok"])
            self.assertEqual(ver_fail["status"], "verification_failed")
            self.assertFalse(eng.apply_proposal(pid, explicit_consent=True)["ok"])

            # Основной репозиторий всё ещё не тронут!
            self.assertIn("x + 1", open(os.path.join(repo, "calc.py"), encoding="utf-8").read())

            # 3. Патчим правильно -> verify_proposal проходит
            eng.apply_patch_in_copy(pid, "calc.py", "def double(x):\n    return x * 2\n")
            ver_ok = eng.verify_proposal(pid)
            self.assertTrue(ver_ok["ok"])
            self.assertEqual(ver_ok["status"], "verified")

            # 4. Без явного согласия применение запрещено
            no_consent = eng.apply_proposal(pid, explicit_consent=False)
            self.assertFalse(no_consent["ok"])

            # 5. С явным согласием применяется в основной репозиторий + создаётся бэкап
            applied = eng.apply_proposal(pid, explicit_consent=True)
            self.assertTrue(applied["ok"])
            self.assertIn("x * 2", open(os.path.join(repo, "calc.py"), encoding="utf-8").read())

            # 6. Откат полностью возвращает исходный файл
            rb = eng.rollback_proposal(pid)
            self.assertTrue(rb["ok"])
            self.assertIn("x + 1", open(os.path.join(repo, "calc.py"), encoding="utf-8").read())

            # 7. Очистка worktree
            cl = eng.cleanup_isolated_copy(pid)
            self.assertTrue(cl["ok"])
            self.assertFalse(os.path.exists(iso["isolated_copy"]))

    def test_sandbox_probe_is_honest_and_fail_closed(self):
        info = sandbox_probe.probe_isolation_capabilities()
        self.assertFalse(info["subprocess_is_sandbox"])

        # Без сильной OS-изоляции запуск недоверенного кода строго запрещён
        denied = sandbox_probe.evaluate_untrusted_code_execution(
            {"strong_isolation_available": False, "strong_isolation_backends": []},
            sandbox_configured=True,
        )
        self.assertFalse(denied["allowed"])

        # Даже если изоляция есть на ОС, но не сконфигурирована — fail-closed
        denied2 = sandbox_probe.evaluate_untrusted_code_execution(
            {"strong_isolation_available": True, "strong_isolation_backends": ["windows_sandbox"]},
            sandbox_configured=False,
        )
        self.assertFalse(denied2["allowed"])

        # Разрешено только при наличии и активной конфигурации сильной песочницы
        ok = sandbox_probe.evaluate_untrusted_code_execution(
            {"strong_isolation_available": True, "strong_isolation_backends": ["windows_sandbox"]},
            sandbox_configured=True,
        )
        self.assertTrue(ok["allowed"])
        self.assertEqual(ok["backend"], "windows_sandbox")

        # workspace_bridge.probe_isolation работает безопасно
        wb_probe = workspace_bridge.probe_isolation()
        self.assertFalse(wb_probe["subprocess_is_sandbox"])


if __name__ == "__main__":
    unittest.main()
