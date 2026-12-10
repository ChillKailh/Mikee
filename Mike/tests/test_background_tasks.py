"""Regression tests for the shared background TaskRegistry."""
import os
import sys
import threading
import unittest

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

from background_tasks import TaskRegistry, wait_or_restore  # noqa: E402


class TestTaskRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = TaskRegistry()


    def test_wait_or_restore_restores_services_when_shutdown_times_out(self):
        calls = []
        result = wait_or_restore(lambda: False, lambda: calls.append("restore"))
        self.assertFalse(result)
        self.assertEqual(calls, ["restore"])

    def test_wait_or_restore_restores_services_and_reraises_wait_error(self):
        calls = []

        def fail_wait():
            raise RuntimeError("shutdown failed")

        with self.assertRaisesRegex(RuntimeError, "shutdown failed"):
            wait_or_restore(fail_wait, lambda: calls.append("restore"))
        self.assertEqual(calls, ["restore"])

    def test_wait_timeout_closes_admission_until_resume(self):
        started = threading.Event()
        release = threading.Event()

        def worker():
            started.set()
            release.wait()

        self.assertTrue(self.registry.start(worker, name="held"))
        self.assertTrue(started.wait(1))
        self.assertEqual(self.registry.active_names, ("held",))

        self.assertFalse(self.registry.wait(timeout=0.01))
        self.assertFalse(self.registry.start(lambda: None))
        release.set()
        self.assertTrue(self.registry.wait(timeout=1))
        self.assertEqual(self.registry.active_names, ())

        self.registry.resume()
        self.assertTrue(self.registry.start(lambda: None, name="resumed"))
        self.assertTrue(self.registry.wait(timeout=1))

    def test_worker_cannot_wait_on_itself_and_registry_stays_open(self):
        checked = threading.Event()
        result = []

        def worker():
            result.append(self.registry.wait(timeout=0))
            checked.set()

        self.assertTrue(self.registry.start(worker, name="self-check"))
        self.assertTrue(checked.wait(1))
        self.assertTrue(self.registry.wait(timeout=1))
        self.assertEqual(result, [False])

        self.registry.resume()
        self.assertTrue(self.registry.start(lambda: None, name="after-self-check"))
        self.assertTrue(self.registry.wait(timeout=1))

    def test_call_returns_result_and_propagates_worker_error(self):
        ok, value = self.registry.call(lambda left, right: left + right, args=(2, 3))
        self.assertTrue(ok)
        self.assertEqual(value, 5)
        self.assertTrue(self.registry.wait(timeout=1))
        self.assertEqual(self.registry.active_names, ())

        # wait() intentionally closes admission; reopen it before the next call.
        self.registry.resume()
        with self.assertRaisesRegex(ValueError, "worker failed"):
            self.registry.call(lambda: (_ for _ in ()).throw(ValueError("worker failed")))
        self.assertTrue(self.registry.wait(timeout=1))
        self.assertEqual(self.registry.active_names, ())

    def test_call_reports_rejection_after_shutdown_and_works_after_resume(self):
        self.assertTrue(self.registry.wait(timeout=0))
        self.assertEqual(self.registry.call(lambda: "not run"), (False, None))

        self.registry.resume()
        self.assertEqual(self.registry.call(lambda: "ready"), (True, "ready"))


if __name__ == "__main__":
    unittest.main()
