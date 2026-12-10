"""Тесты v24 (Итерация 3): Network/Egress Manager (NET-001) и LearningEngine VS Code + версионируемый SKILL.md (LEARN-001)."""
import json
import os
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import egress_manager  # noqa: E402
import execution_runtime  # noqa: E402
import learning_engine  # noqa: E402
import study_engine  # noqa: E402
import web_tools  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV24EgressAndLearningEngine(unittest.TestCase):
    def test_egress_blocks_cloud_ai_secrets_ssrf_and_enforces_data_classes(self):
        em = egress_manager.EgressManager()
        orig_net = getattr(config, "NETWORK_ENABLED", True)
        try:
            config.NETWORK_ENABLED = True

            # 1. Облачный ИИ-хост запрещён даже при explicit_consent=True
            d_cloud = em.evaluate(
                "https://api.openai.com/v1/chat/completions",
                category="docs_fetch",
                data_class=egress_manager.DATA_PUBLIC,
                explicit_consent=True,
            )
            self.assertFalse(d_cloud.allowed)

            # 2. Секреты в URL или payload блокируются и НЕ попадают в аудит
            secret_tok = "sk-1234567890abcdef1234567890"
            d_sec = em.evaluate(
                f"https://docs.python.org/3/?q={secret_tok}",
                category="public_search",
                data_class=egress_manager.DATA_PUBLIC,
            )
            self.assertFalse(d_sec.allowed)
            for entry in em.audit_log(10):
                self.assertNotIn(secret_tok, entry.host)
                self.assertNotIn(secret_tok, entry.reason)

            # 3. SSRF к приватному/метаданных IP блокируется
            d_ssrf = em.evaluate("http://169.254.169.254/latest/meta-data/", category="docs_fetch")
            self.assertFalse(d_ssrf.allowed)

            # 4. Локальный Ollama loopback разрешён при allow_loopback=True
            d_local = em.evaluate(
                "http://127.0.0.1:11434/api/tags",
                category="docs_fetch",
                allow_loopback=True,
            )
            self.assertTrue(d_local.allowed)

            # 5. User Data в публичный поиск запрещён
            d_ud = em.evaluate(
                "https://www.bing.com/search?q=python",
                category="public_search",
                data_class=egress_manager.DATA_USER_DATA,
            )
            self.assertFalse(d_ud.allowed)

            # 6. Public docs_fetch разрешён при NETWORK_ENABLED=True и блокируется при False
            d_ok = em.evaluate("https://code.visualstudio.com/docs/python/python-tutorial", category="docs_fetch")
            self.assertTrue(d_ok.allowed)

            config.NETWORK_ENABLED = False
            d_off = em.evaluate("https://code.visualstudio.com/docs/python/python-tutorial", category="docs_fetch")
            self.assertFalse(d_off.allowed)
        finally:
            config.NETWORK_ENABLED = orig_net

    def test_web_tools_and_study_engine_enforce_egress(self):
        with self.assertRaises(web_tools.WebError):
            web_tools.search("как починить ошибку sk-1234567890abcdef1234567890")

        with self.assertRaises(ValueError):
            study_engine._default_fetch_url("https://api.openai.com/v1/models")

    def test_learning_engine_vscode_curriculum_verify_export_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            practice_dir = os.path.join(td, "practice_ws")
            outside_dir = os.path.join(td, "outside_ws")
            skills_root = os.path.join(td, "user_skills")
            os.makedirs(practice_dir, exist_ok=True)
            os.makedirs(outside_dir, exist_ok=True)

            curriculum = learning_engine.build_vscode_curriculum()
            engine = learning_engine.LearningEngine()

            # 1. Отказ при попытке практиковаться вне разрешённого каталога ExecutionContext
            ctx = execution_runtime.ExecutionContext(
                mode="code",
                agent_id="learning",
                workspace_root=practice_dir,
                allowed_dirs=(practice_dir,),
                permission_scope="B",
            )
            bad_path_res = engine.run_practice(curriculum, practice_dir=outside_dir, ctx=ctx)
            self.assertFalse(bad_path_res["ok"])
            self.assertEqual(bad_path_res["status"], "Planned")

            # 2. Полный прогон 5 упражнений 2 раза -> статус Repeatedly Verified
            rep = engine.run_practice(curriculum, practice_dir=practice_dir, ctx=ctx, repeat_count=2)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["status"], "Repeatedly Verified")
            self.assertEqual(rep["verified_runs"], 2)
            self.assertEqual(len(rep["runs"][0]["exercises"]), 5)
            self.assertTrue(all(e["verified"] for e in rep["runs"][0]["exercises"]))

            # 3. Экспорт v1 и v2 в структуру Agent Skills + откат к v1
            exp1 = engine.export_skill_package(curriculum, rep, skills_root=skills_root)
            self.assertTrue(exp1["ok"])
            self.assertEqual(exp1["version"], 1)
            skill_md = os.path.join(exp1["path"], "SKILL.md")
            self.assertTrue(os.path.isfile(skill_md))
            self.assertTrue(os.path.isfile(os.path.join(exp1["path"], "references", "sources.md")))
            self.assertTrue(os.path.isfile(os.path.join(exp1["path"], "tests", "exercises.json")))

            exp2 = engine.export_skill_package(curriculum, rep, skills_root=skills_root)
            self.assertEqual(exp2["version"], 2)

            rb = engine.rollback_skill_version("vscode", 1, skills_root=skills_root)
            self.assertTrue(rb["ok"])
            meta_after = json.loads(open(os.path.join(exp1["path"], "meta.json"), "r", encoding="utf-8").read())
            self.assertEqual(meta_after["version"], 1)

            # 4. Через workspace_bridge требуется явное согласие
            no_consent = workspace_bridge.run_vscode_practice(practice_dir, explicit_consent=False)
            self.assertFalse(no_consent["ok"])
            with_consent = workspace_bridge.run_vscode_practice(
                practice_dir, repeat_count=1, export_skills_root=skills_root, explicit_consent=True
            )
            self.assertTrue(with_consent["ok"])
            self.assertEqual(with_consent["status"], "Verified")


if __name__ == "__main__":
    unittest.main()
