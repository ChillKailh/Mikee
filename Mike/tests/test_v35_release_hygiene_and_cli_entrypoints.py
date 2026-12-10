"""Регрессионные тесты гигиены репозитория, отсутствия облачных LLM SDK и CLI-точек входа (v35)."""
import ast
import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MIKE_DIR = os.path.join(REPO_ROOT, "Mike", "mike")
TESTS_DIR = os.path.join(REPO_ROOT, "Mike", "tests")
INSTALLER_DIR = os.path.join(REPO_ROOT, "Mike", "installer")

FORBIDDEN_CLOUD_LLM_IMPORTS = {
    "openai",
    "anthropic",
    "cohere",
    "groq",
    "mistralai",
    "google.generativeai",
    "google.genai",
}


class TestV35ReleaseHygieneAndCliEntrypoints(unittest.TestCase):
    def test_root_gitignore_protects_databases_and_secrets(self):
        with open(os.path.join(REPO_ROOT, ".gitignore"), encoding="utf-8") as f:
            gi = f.read()
        for pattern in ("*.db", "*.db-wal", "*.db-shm", "*.db.bak*", "*.secret"):
            self.assertIn(pattern, gi, f"Missing .gitignore rule: {pattern}")

    def test_no_cloud_llm_sdks_imported_in_mike_package(self):
        offenders = []
        for fn in sorted(os.listdir(MIKE_DIR)):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(MIKE_DIR, fn)
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if alias.name in FORBIDDEN_CLOUD_LLM_IMPORTS or top in FORBIDDEN_CLOUD_LLM_IMPORTS:
                            offenders.append((fn, alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    if node.module in FORBIDDEN_CLOUD_LLM_IMPORTS or top in FORBIDDEN_CLOUD_LLM_IMPORTS:
                        offenders.append((fn, node.module))
        self.assertEqual(offenders, [], f"Forbidden cloud LLM SDK imports found: {offenders}")

    def test_cli_entrypoints_help_exit_cleanly(self):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cli_scripts = [
            os.path.join(MIKE_DIR, "local_doctor.py"),
            os.path.join(INSTALLER_DIR, "mike_setup.py"),
            os.path.join(TESTS_DIR, "windows_acceptance_runner.py"),
            os.path.join(TESTS_DIR, "apply_acceptance_report.py"),
        ]
        for script in cli_scripts:
            self.assertTrue(os.path.isfile(script), f"CLI script missing: {script}")
            proc = subprocess.run(
                [sys.executable, script, "--help"],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"{os.path.basename(script)} --help failed ({proc.returncode}): {proc.stderr}",
            )
            self.assertTrue(
                (proc.stdout or "").strip(),
                f"{os.path.basename(script)} --help produced empty stdout",
            )


if __name__ == "__main__":
    unittest.main()
