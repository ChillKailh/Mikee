"""Тесты v26 (Итерация 5): безопасные миграции SQLite с бэкапом/откатом (db_migrations) и local_doctor CLI."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import activity  # noqa: E402
import db_migrations  # noqa: E402
import local_benchmark  # noqa: E402
import local_doctor  # noqa: E402
import workspace_bridge  # noqa: E402


class TestV26MigrationsAndLocalDoctor(unittest.TestCase):
    def test_db_migrations_backup_apply_and_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "user.db")
            bak_dir = os.path.join(td, "backups")

            # Создаём БД с пользовательскими данными
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO items (name) VALUES ('важная запись пользователя')")
            conn.commit()
            conn.close()

            # 1. Успешная миграция до v1
            res_ok = db_migrations.run_migrations(
                db_path,
                [(1, "ALTER TABLE items ADD COLUMN tag TEXT DEFAULT ''")],
                backup_dir=bak_dir,
            )
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["before_version"], 0)
            self.assertEqual(res_ok["after_version"], 1)
            self.assertTrue(os.path.isfile(res_ok["backup_path"]))

            # 2. Неудачная миграция на v2 должна откатиться из бэкапа и сохранить данные пользователя!
            def failing_step(c):
                c.execute("INSERT INTO items (name) VALUES ('временная сломанная строка')")
                raise RuntimeError("симулированный сбой миграции")

            res_fail = db_migrations.run_migrations(
                db_path,
                [
                    (1, "SELECT 1"),
                    (2, failing_step),
                ],
                backup_dir=bak_dir,
            )
            self.assertFalse(res_fail["ok"])
            self.assertTrue(res_fail["rolled_back"])
            self.assertEqual(res_fail["after_version"], 1)

            # Проверяем целостность и сохранность исходной строки без временной сломанной строки
            integ = db_migrations.check_integrity(db_path)
            self.assertTrue(integ["ok"])
            self.assertEqual(integ["version"], 1)
            conn2 = sqlite3.connect(db_path)
            rows = [r[0] for r in conn2.execute("SELECT name FROM items").fetchall()]
            conn2.close()
            self.assertEqual(rows, ["важная запись пользователя"])

    def test_activity_center_applies_schema_migration_v1(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "act.db")
            ac = activity.ActivityCenter(db_path=db_path)
            ac.create_task("Проверка миграции")
            integ = db_migrations.check_integrity(db_path)
            self.assertTrue(integ["ok"])
            self.assertGreaterEqual(integ["version"], 1)

    def test_local_doctor_report_and_cli_json(self):
        with mock.patch.object(
            local_benchmark,
            "probe_hardware",
            return_value={"os": "Windows", "os_release": "11", "python": "3.13.0", "cpu": "i7-12650H", "cpu_cores": 16, "ram_total_gb": 16.0, "ram_available_gb": 10.0, "gpu_detected": True, "gpu_name": "RTX 4050", "vram_total_mb": 6144, "vram_free_mb": 5000},
        ), mock.patch.object(
            local_benchmark,
            "list_installed_ollama_models",
            return_value={"ok": True, "reachable": True, "models": ["qwen3.5:4b"]},
        ):
            rep = workspace_bridge.run_local_doctor(include_benchmark=False)
            self.assertEqual(rep["verification_scope"], "local_device_probe")
            self.assertEqual(rep["hardware"]["gpu_name"], "RTX 4050")
            self.assertEqual(rep["ollama"]["installed_models"], ["qwen3.5:4b"])
            self.assertIn("isolation", rep)
            self.assertIn("databases", rep)

            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = local_doctor.main(["--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["recommended_context"]["tier"], "mid_6gb_vram")


if __name__ == "__main__":
    unittest.main()
