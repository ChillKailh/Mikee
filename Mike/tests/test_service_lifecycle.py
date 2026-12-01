"""Regression tests for service lifecycle helpers."""
import os
import sys
import threading
import unittest

MIKE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mike")
sys.path.insert(0, MIKE_DIR)

import service_lifecycle  # noqa: E402


class TestJoinThreads(unittest.TestCase):
    def test_unstarted_thread_is_skipped(self):
        worker = threading.Thread(target=lambda: None)
        self.assertIsNone(worker.ident)
        self.assertEqual(service_lifecycle.join_threads_until_timeout([worker], timeout=0), [])
        self.assertFalse(worker.is_alive())

    def test_started_thread_is_joined_and_not_reported(self):
        release = threading.Event()
        worker = threading.Thread(target=release.wait, daemon=True)
        worker.start()
        release.set()
        try:
            self.assertEqual(service_lifecycle.join_threads_until_timeout([worker], timeout=1), [])
        finally:
            worker.join(timeout=1)
        self.assertFalse(worker.is_alive())

    def test_current_thread_is_not_joined(self):
        current = threading.current_thread()
        self.assertEqual(
            service_lifecycle.join_threads_until_timeout([current], timeout=0, current_thread=current),
            [],
        )


if __name__ == "__main__":
    unittest.main()
