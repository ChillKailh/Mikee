"""Тесты профилей производительности, Hooks, Центра активности, мультиагентности и сетевого тумблера."""
import contextlib
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

from activity import ActivityCenter  # noqa: E402
import config  # noqa: E402
from hooks import HookManager  # noqa: E402
from multi_agent import MultiAgentCoordinator  # noqa: E402
import performance  # noqa: E402
import web_tools  # noqa: E402


class TestActivityHooksMultiAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.act_db = os.path.join(self.tmp.name, "activity.db")
        self.activity = ActivityCenter(self.act_db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_performance_profiles_and_vram_throttling(self):
        eco = performance.recommend_execution_limits("eco", resources={"ram_pct": 40.0, "vram_pct": 30.0})
        self.assertEqual(eco["max_parallel_agents"], 1)
        self.assertFalse(eco["constrained"])

        # При высокой загрузке 6 ГБ VRAM максимальный профиль снижает параллелизм до 1
        throttled = performance.recommend_execution_limits("max", resources={"ram_pct": 60.0, "vram_pct": 95.0})
        self.assertTrue(throttled["constrained"])
        self.assertEqual(throttled["max_parallel_agents"], 1)
        self.assertFalse(throttled["allow_parallel_heavy"])

    def test_hooks_permission_isolation_and_logging(self):
        mgr = HookManager()
        called = []
        mgr.register("safe_log", "before_tool", lambda ctx: called.append(ctx.get("tool")), requires_consent=False)
        mgr.register("risky_hook", "before_tool", lambda ctx: called.append("risky"), requires_consent=True)
        mgr.register("broken_hook", "before_tool", lambda _ctx: (_ for _ in ()).throw(RuntimeError("boom")))

        res = mgr.emit("before_tool", {"tool": "read_file"}, explicit_consent=False)
        self.assertEqual(len(res), 3)
        self.assertEqual(called, ["read_file"])  # risky_hook заблокирован, broken_hook изолирован
        self.assertTrue(res[1]["blocked"])
        self.assertFalse(res[2]["ok"])
        self.assertEqual(len(mgr.list_logs()), 3)

    def test_activity_center_controls_and_restart_recovery(self):
        safe_task = self.activity.create_task("Безопасный анализ", safe_to_resume=True, status="running")
        risky_task = self.activity.create_task("Опасное удаление", safe_to_resume=False, status="running")
        done_task = self.activity.create_task("Уже готово", safe_to_resume=True, status="completed")

        # Пауза / возобновление
        t = self.activity.pause_task(safe_task["id"])
        self.assertEqual(t["status"], "paused")
        t = self.activity.resume_task(safe_task["id"])
        self.assertEqual(t["status"], "running")

        # Имитация перезапуска Windows
        rec = self.activity.recover_after_restart()
        self.assertIn(safe_task["id"], rec["auto_resumed"])
        self.assertIn(risky_task["id"], rec["awaiting_confirm"])
        self.assertEqual(self.activity.get_task(done_task["id"])["status"], "completed")

        # Одобрение рискованной операции
        approved = self.activity.confirm_task(risky_task["id"], approved=True)
        self.assertEqual(approved["status"], "running")

    def test_recovery_keeps_already_queued_safe_task_unchanged(self):
        task = self.activity.create_task("Уже поставлена в очередь", safe_to_resume=True, status="queued")
        with self.activity._connect() as conn:
            conn.execute("UPDATE activity_tasks SET updated_at = 123.0 WHERE id = ?", (task["id"],))

        first = self.activity.recover_after_restart()
        self.assertIn(task["id"], first["auto_resumed"])
        self.assertEqual(self.activity.get_task(task["id"])["updated_at"], 123.0)

        second = self.activity.recover_after_restart()
        self.assertIn(task["id"], second["auto_resumed"])
        self.assertEqual(self.activity.get_task(task["id"])["updated_at"], 123.0)

    def test_recovery_moves_risky_queued_task_to_confirmation_once(self):
        task = self.activity.create_task(
            "Рискованная задача в очереди",
            safe_to_resume=False,
            status="queued",
            context={"operation": "external_change"},
        )
        self.activity.update_task(task["id"], result_summary="Частичный результат сохранён")

        first = self.activity.recover_after_restart()
        self.assertIn(task["id"], first["awaiting_confirm"])
        recovered = self.activity.get_task(task["id"])
        self.assertEqual(recovered["status"], "waiting_confirm")
        self.assertEqual(recovered["context"], {"operation": "external_change"})
        self.assertEqual(recovered["result_summary"], "Частичный результат сохранён")
        recovered_at = recovered["updated_at"]

        second = self.activity.recover_after_restart()
        self.assertNotIn(task["id"], second["awaiting_confirm"])
        unchanged = self.activity.get_task(task["id"])
        self.assertEqual(unchanged["status"], "waiting_confirm")
        self.assertEqual(unchanged["updated_at"], recovered_at)
        self.assertEqual(unchanged["context"], {"operation": "external_change"})

    def test_update_task_cannot_overwrite_a_terminal_state(self):
        task = self.activity.create_task("Завершённая задача", safe_to_resume=True, status="running")
        cancelled = self.activity.cancel_task(task["id"])
        self.assertEqual(cancelled["status"], "cancelled")
        original_action = cancelled["current_action"]
        original_progress = cancelled["progress"]

        # A stale worker update must not revive the task or overwrite its terminal metadata.
        stale = self.activity.update_task(
            task["id"],
            status="running",
            current_action="Устаревшее обновление",
            progress=99,
        )
        self.assertEqual(stale["status"], "cancelled")
        self.assertEqual(stale["current_action"], original_action)
        self.assertEqual(stale["progress"], original_progress)

        # Updating metadata while retaining the same terminal status remains supported.
        same_terminal = self.activity.update_task(
            task["id"],
            status="cancelled",
            result_summary="Итог отмены сохранён",
        )
        self.assertEqual(same_terminal["status"], "cancelled")
        self.assertEqual(same_terminal["result_summary"], "Итог отмены сохранён")


    def test_stale_pause_and_confirmation_cannot_overwrite_concurrent_transitions(self):
        second = ActivityCenter(self.act_db)
        task = self.activity.create_task("Конкурирующая пауза", status="running")
        stale_snapshot = self.activity.get_task(task["id"])

        # Имитируем чтение running первым экземпляром до того, как второй отменит задачу.
        original_get = self.activity.get_task
        reads = [stale_snapshot]
        def stale_once(task_id):
            return reads.pop() if reads else original_get(task_id)
        with mock.patch.object(self.activity, "get_task", side_effect=stale_once):
            cancelled = second.cancel_task(task["id"])
            self.assertEqual(cancelled["status"], "cancelled")
            observed = self.activity.pause_task(task["id"])
        self.assertEqual(observed["status"], "cancelled")
        self.assertEqual(second.get_task(task["id"])["status"], "cancelled")

        waiting = self.activity.create_task("Подтверждение", status="waiting_confirm")
        stale_waiting = self.activity.get_task(waiting["id"])
        reads = [stale_waiting]
        def stale_waiting_once(task_id):
            return reads.pop() if reads else original_get(task_id)
        with mock.patch.object(self.activity, "get_task", side_effect=stale_waiting_once):
            denied = second.confirm_task(waiting["id"], approved=False)
            self.assertEqual(denied["status"], "cancelled")
            observed = self.activity.confirm_task(waiting["id"], approved=True)
        self.assertEqual(observed["status"], "cancelled")
        self.assertEqual(second.get_task(waiting["id"])["status"], "cancelled")

    def test_stale_confirmation_cannot_reject_after_concurrent_approval(self):
        second = ActivityCenter(self.act_db)
        task = self.activity.create_task("Устаревшее отклонение", status="waiting_confirm")
        stale_snapshot = self.activity.get_task(task["id"])
        original_get = self.activity.get_task
        reads = [stale_snapshot]

        def stale_once(task_id):
            return reads.pop() if reads else original_get(task_id)

        with mock.patch.object(self.activity, "get_task", side_effect=stale_once):
            approved = second.confirm_task(task["id"], approved=True)
            self.assertEqual(approved["status"], "running")
            observed = self.activity.confirm_task(task["id"], approved=False)

        self.assertEqual(observed["status"], "running")
        self.assertEqual(observed["current_action"], "Подтверждено пользователем")
        self.assertEqual(second.get_task(task["id"])["status"], "running")

    def test_multi_agent_dynamic_roles_and_file_conflict_serialization(self):
        roles = MultiAgentCoordinator.select_specializations("Исследуй архитектуру, напиши код и проверь безопасность тестами")
        for expected in ("researcher", "architect", "coder", "tester", "security_auditor"):
            self.assertIn(expected, roles)

        coord = MultiAgentCoordinator(
            activity=self.activity,
            runner=lambda role, prompt, model, context="": f"{role}: ok ({model})",
        )
        # Конфликт по одному и тому же файлу должен принудительно включить sequential
        res = coord.run_task(
            "Общая правка",
            subtasks=[
                {"role": "coder", "prompt": "p1", "target_files": ["a.py"], "mutating": True},
                {"role": "tester", "prompt": "p2", "target_files": ["a.py"], "mutating": False},
            ],
            model="qwen3.5:4b-q4_K_M",
            profile="max",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["execution_mode"], "sequential")
        self.assertEqual(len(res["subagents"]), 2)

    def test_network_toggle_blocks_web_tools(self):
        with mock.patch.object(config, "NETWORK_ENABLED", False):
            with self.assertRaises(web_tools.WebError):
                web_tools.search("новости")
            with self.assertRaises(web_tools.WebError):
                web_tools.open_page("https://example.com")


    def test_concurrent_recovery_is_serialized_across_activity_centers(self):
        second = ActivityCenter(self.act_db)
        task = self.activity.create_task(
            "Рискованная задача для конкурентного восстановления",
            safe_to_resume=False,
            status="queued",
        )
        barrier = threading.Barrier(2)
        results = []
        errors = []

        def recover(center):
            try:
                barrier.wait(timeout=5)
                results.append(center.recover_after_restart())
            except Exception as exc:
                errors.append(exc)

        workers = [
            threading.Thread(target=recover, args=(self.activity,)),
            threading.Thread(target=recover, args=(second,)),
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=10)
        self.assertFalse(any(worker.is_alive() for worker in workers))
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        recovered = self.activity.get_task(task["id"])
        self.assertEqual(recovered["status"], "waiting_confirm")
        confirmations = sum(task["id"] in result["awaiting_confirm"] for result in results)
        self.assertEqual(confirmations, 1)



    def test_cancel_waiting_on_restart_recovery_wins_without_reviving_task(self):
        second = ActivityCenter(self.act_db)
        task = self.activity.create_task(
            "Отмена во время восстановления", safe_to_resume=False, status="running"
        )
        snapshot_taken = threading.Event()
        release_recovery = threading.Event()
        cancel_update_attempted = threading.Event()
        cancel_update_finished = threading.Event()
        errors = []
        original_recovery_connect = self.activity._connect
        original_cancel_connect = second._connect

        class RecoveryConnectionProxy:
            def __init__(self, connection):
                self.connection = connection

            def execute(self, sql, *args):
                result = self.connection.execute(sql, *args)
                if "SELECT * FROM activity_tasks WHERE status IN" in sql:
                    snapshot_taken.set()
                    if not release_recovery.wait(5):
                        raise RuntimeError("recovery synchronization timed out")
                return result

        class CancelConnectionProxy:
            def __init__(self, connection):
                self.connection = connection

            def execute(self, sql, *args):
                if sql.lstrip().upper().startswith("UPDATE ACTIVITY_TASKS"):
                    cancel_update_attempted.set()
                    try:
                        return self.connection.execute(sql, *args)
                    finally:
                        cancel_update_finished.set()
                return self.connection.execute(sql, *args)

        @contextlib.contextmanager
        def gated_recovery_connect():
            with original_recovery_connect() as connection:
                yield RecoveryConnectionProxy(connection)

        @contextlib.contextmanager
        def observed_cancel_connect():
            with original_cancel_connect() as connection:
                yield CancelConnectionProxy(connection)

        def recover():
            try:
                self.activity.recover_after_restart()
            except Exception as exc:
                errors.append(exc)

        def cancel():
            try:
                second.cancel_task(task["id"])
            except Exception as exc:
                errors.append(exc)

        with mock.patch.object(self.activity, "_connect", side_effect=gated_recovery_connect):
            with mock.patch.object(second, "_connect", side_effect=observed_cancel_connect):
                recovery_worker = threading.Thread(target=recover)
                recovery_worker.start()
                self.assertTrue(snapshot_taken.wait(2))
                cancel_worker = threading.Thread(target=cancel)
                cancel_worker.start()
                self.assertTrue(cancel_update_attempted.wait(2))
                # Recovery still owns BEGIN IMMEDIATE: the cancellation UPDATE must
                # remain blocked until the recovery transaction is released.
                self.assertFalse(cancel_update_finished.wait(0.2))
                release_recovery.set()
                recovery_worker.join(5)
                cancel_worker.join(5)

        self.assertFalse(recovery_worker.is_alive())
        self.assertFalse(cancel_worker.is_alive())
        self.assertEqual(errors, [])
        final = self.activity.get_task(task["id"])
        self.assertEqual(final["status"], "cancelled")
        self.assertEqual(final["current_action"], "Отменено пользователем")


if __name__ == "__main__":
    unittest.main()
