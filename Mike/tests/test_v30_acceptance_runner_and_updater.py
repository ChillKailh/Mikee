"""Тесты v30 (Итерация 9): Windows Acceptance Runner и автобэкап пользовательских данных инсталлятора."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
MIKE_ROOT = os.path.abspath(os.path.join(TESTS_DIR, ".."))
MIKE_DIR = os.path.join(MIKE_ROOT, "mike")
INSTALLER_DIR = os.path.join(MIKE_ROOT, "installer")
for p in (MIKE_DIR, INSTALLER_DIR, TESTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import db_migrations  # noqa: E402
import mike_setup  # noqa: E402
import windows_acceptance_runner as runner  # noqa: E402


class TestV30AcceptanceRunnerAndUpdater(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mikee_v30_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_acceptance_verdict_is_strict_and_never_fabricates_windows_or_hardware_verified(self):
        # На Linux даже при 0 падений статус не может быть Windows Verified
        v_linux = runner.compute_verification_verdict(
            platform_name="linux",
            test_summary={"ok": True, "total": 742, "failed": 0, "windows_skipped": 68},
            doctor_report={"hardware": {}, "ollama": {"available": False}},
        )
        self.assertFalse(v_linux["windows_verified"])
        self.assertFalse(v_linux["hardware_verified"])
        self.assertEqual(v_linux["recommended_status"], "Integration Tested")

        # На Windows при 0 падений и 0 пропусков, но без GPU benchmark -> Windows Verified
        v_win = runner.compute_verification_verdict(
            platform_name="win32",
            test_summary={"ok": True, "total": 742, "failed": 0, "windows_skipped": 0},
            doctor_report={"hardware": {"gpu_name": "RTX 4050"}, "ollama": {"available": True}, "benchmark": None},
        )
        self.assertTrue(v_win["windows_verified"])
        self.assertFalse(v_win["hardware_verified"])
        self.assertEqual(v_win["recommended_status"], "Windows Verified")

        # На Windows с GPU + Ollama + успешным benchmark -> Hardware Verified
        v_hw = runner.compute_verification_verdict(
            platform_name="win32",
            test_summary={"ok": True, "total": 742, "failed": 0, "windows_skipped": 0},
            doctor_report={
                "hardware": {"gpu_name": "NVIDIA GeForce RTX 4050", "vram_total_mb": 6144},
                "ollama": {"available": True},
                "benchmark": {"ok": True, "tokens_per_sec": 32.5},
            },
        )
        self.assertTrue(v_hw["windows_verified"])
        self.assertTrue(v_hw["hardware_verified"])
        self.assertEqual(v_hw["recommended_status"], "Hardware Verified")

    def test_acceptance_runner_parses_output_and_writes_markdown_and_json(self):
        parsed = runner.parse_run_checks_output("...\nТестов: 745, упало: 0, нужен Windows: 68\nИТОГ: всё в порядке", 0)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["total"], 745)
        self.assertEqual(parsed["executed"], 677)
        self.assertEqual(parsed["windows_skipped"], 68)

        out_md = os.path.join(self.tmp, "report", "acceptance.md")
        res = runner.run_acceptance(include_benchmark=False, include_eval=False, skip_tests=True, out_md=out_md)
        self.assertTrue(os.path.isfile(out_md))
        self.assertTrue(os.path.isfile(res["out_json"]))
        with open(out_md, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Windows Acceptance Report", content)
        self.assertIn("local_doctor", content)

    def test_installer_backup_user_data_preserves_sqlite_integrity_and_configs(self):
        data_dir = os.path.join(self.tmp, "user_mike")
        backup_root = os.path.join(self.tmp, "backups")
        os.makedirs(data_dir, exist_ok=True)

        db_path = os.path.join(data_dir, "mike_activity.db")
        with sqlite3.connect(db_path) as conn:
            conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT)")
            conn.execute("INSERT INTO tasks VALUES ('t1', 'Keep my task')")
            conn.commit()

        settings_path = os.path.join(data_dir, "settings.json")
        with open(settings_path, "w", encoding="utf-8") as f:
            f.write('{"USER_NAME": "Leon", "TTS_ENGINE": "piper"}\n')

        # Секреты не должны копироваться в незащищённый конфиг-бэкап
        secret_path = os.path.join(data_dir, "telegram.secret")
        with open(secret_path, "w", encoding="utf-8") as f:
            f.write("DPAPI:opaque")

        res = mike_setup.backup_user_data(data_dir, backup_root=backup_root)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["backed_up_dbs"]), 1)
        self.assertEqual(len(res["backed_up_files"]), 1)
        self.assertTrue(os.path.isfile(res["manifest_path"]))

        # Проверяем целостность бэкапа SQLite
        b_db = res["backed_up_dbs"][0]["backup_path"]
        int_res = db_migrations.check_integrity(b_db)
        self.assertTrue(int_res["ok"])
        with sqlite3.connect(b_db) as conn:
            rows = conn.execute("SELECT title FROM tasks").fetchall()
        self.assertEqual(rows, [("Keep my task",)])

        # Секрет не скопирован в папку бэкапа, но оригинал остался на месте
        self.assertTrue(os.path.isfile(secret_path))
        self.assertFalse(os.path.exists(os.path.join(res["backup_dir"], "telegram.secret")))

    def test_inno_setup_script_excludes_user_dbs_and_configs_from_overwrite(self):
        iss_path = os.path.join(INSTALLER_DIR, "mike_installer.iss")
        with open(iss_path, "r", encoding="utf-8") as f:
            iss_text = f.read()
        self.assertIn("Excludes:", iss_text)
        self.assertIn("*.db", iss_text)
        self.assertIn("settings.json", iss_text)
        self.assertIn("*.secret", iss_text)


    def test_parse_run_checks_output_handles_windows_line_without_skipped_suffix(self):
        parsed = runner.parse_run_checks_output(
            "СИНТАКСИС OK\nТестов: 765, упало: 0\nИТОГ: всё в порядке\n",
            0,
        )
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["total"], 765)
        self.assertEqual(parsed["executed"], 765)
        self.assertEqual(parsed["failed"], 0)
        self.assertEqual(parsed["windows_skipped"], 0)


if __name__ == "__main__":
    unittest.main()
