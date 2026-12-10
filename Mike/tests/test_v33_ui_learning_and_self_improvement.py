"""Кроссплатформенные тесты UI-панели LearningEngine и SelfImprovementEngine (v33)."""
import ast
import os
import re
import sys
import tempfile
import unittest

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import workspace_bridge  # noqa: E402


class TestV33UiLearningAndSelfImprovement(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(MIKE_DIR, "ui.html"), encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(MIKE_DIR, "ui.py"), encoding="utf-8") as f:
            self.ui_py = f.read()

    def test_ui_html_and_api_contract_for_learning_and_self_improvement(self):
        required_markers = [
            'id="learningEngineCard"',
            'id="selfImproveCard"',
            'id="learningConsentCheck"',
            'id="siApplyConsentCheck"',
            'onclick="runLearningCurriculumUi()"',
            'onclick="rollbackLearningSkillUi()"',
            'onclick="refreshSelfImproveUi()"',
            'onclick="createSelfImproveUi()"',
            'applySelfImproveUi(',
            'rollbackSelfImproveUi(',
        ]
        for marker in required_markers:
            self.assertIn(marker, self.html, f"Missing UI marker: {marker}")

        tree = ast.parse(self.ui_py)
        api_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
        api_methods = {
            n.name for n in api_cls.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        expected_calls = {
            "ws_run_vscode_practice",
            "ws_rollback_learning_skill",
            "ws_list_self_improvement_proposals",
            "ws_create_self_improvement_proposal",
            "ws_apply_self_improvement_proposal",
            "ws_rollback_self_improvement_proposal",
        }
        js_calls = set(re.findall(r"\bapi\(\)\s*\.\s*([A-Za-z_]\w*)", self.html))
        self.assertTrue(expected_calls.issubset(js_calls))
        self.assertTrue(expected_calls.issubset(api_methods))

    def test_learning_practice_and_skill_rollback_require_consent_and_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            practice_dir = os.path.join(tmp, "practice")
            skills_root = os.path.join(tmp, "skills")
            os.makedirs(practice_dir, exist_ok=True)
            os.makedirs(skills_root, exist_ok=True)

            denied = workspace_bridge.rollback_learning_skill(
                "vscode", 1, skills_root=skills_root, explicit_consent=False
            )
            self.assertFalse(denied.get("ok"))

            r1 = workspace_bridge.run_vscode_practice(
                practice_dir, repeat_count=1, export_skills_root=skills_root, explicit_consent=True
            )
            self.assertTrue(r1.get("ok"), r1)
            self.assertTrue((r1.get("exported_skill") or {}).get("ok"))

            r2 = workspace_bridge.run_vscode_practice(
                practice_dir, repeat_count=2, export_skills_root=skills_root, explicit_consent=True
            )
            self.assertTrue(r2.get("ok"), r2)

            rb = workspace_bridge.rollback_learning_skill(
                "vscode", 1, skills_root=skills_root, explicit_consent=True
            )
            self.assertTrue(rb.get("ok"), rb)

    def test_self_improvement_bridge_blocks_protected_files_and_requires_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = os.path.join(tmp, "repo")
            state_dir = os.path.join(tmp, "state")
            os.makedirs(os.path.join(repo_dir, "Mike", "mike"), exist_ok=True)
            with open(os.path.join(repo_dir, "Mike", "mike", "helper.py"), "w", encoding="utf-8") as f:
                f.write("VALUE = 1\n")

            blocked = workspace_bridge.create_self_improvement_proposal(
                "Bypass guard",
                "Try editing security file",
                ["Mike/mike/tool_registry.py"],
                repo_root=repo_dir,
                state_dir=state_dir,
            )
            self.assertFalse(blocked.get("ok"))

            created = workspace_bridge.create_self_improvement_proposal(
                "Tune helper",
                "Adjust helper constant",
                ["Mike/mike/helper.py"],
                rationale="Regression fix",
                repo_root=repo_dir,
                state_dir=state_dir,
            )
            self.assertTrue(created.get("ok"), created)
            pid = (created.get("proposal") or {}).get("id") or created.get("proposal_id") or ""
            self.assertTrue(pid)

            listed = workspace_bridge.list_self_improvement_proposals(repo_root=repo_dir, state_dir=state_dir)
            self.assertTrue(listed.get("ok"))
            self.assertEqual(len(listed.get("proposals") or []), 1)

            denied_apply = workspace_bridge.apply_self_improvement_proposal(
                pid, repo_root=repo_dir, state_dir=state_dir, explicit_consent=False
            )
            self.assertFalse(denied_apply.get("ok"))

            denied_rb = workspace_bridge.rollback_self_improvement_proposal(
                pid, repo_root=repo_dir, state_dir=state_dir, explicit_consent=False
            )
            self.assertFalse(denied_rb.get("ok"))


if __name__ == "__main__":
    unittest.main()
