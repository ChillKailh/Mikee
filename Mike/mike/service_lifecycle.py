"""Shared thread-lifecycle primitives used by Mike's service groups.

Keep this module side-effect free: it coordinates already-created threads only.
Service-specific stop signals and recovery remain with the owning service.
"""
import threading
import time


def join_threads_until_timeout(threads, timeout=5.0, current_thread=None,
                              monotonic=time.monotonic):
    """Join workers against one deadline and return those still alive.

    The calling thread is never joined. A single deadline prevents a timeout
    from being multiplied by the number of workers.
    """
    current = current_thread if current_thread is not None else threading.current_thread()
    deadline = monotonic() + max(0.0, float(timeout))
    workers = tuple(threads)
    for worker in workers:
        if worker is current:
            continue
        worker.join(timeout=max(0.0, deadline - monotonic()))
    return [worker for worker in workers if worker is not current and worker.is_alive()]

def run_stop_sequence(steps, restore):
    """Run named stop callbacks in order and restore after the first failure.

    Each item is (name, callback). A false callback stops the sequence, invokes
    restore once, and returns (False, name). Exceptions also invoke restore
    once and are then re-raised so callers retain the original error contract.
    """
    for name, stop in steps:
        try:
            stopped = stop()
        except Exception:
            restore()
            raise
        if not stopped:
            restore()
            return False, name
    return True, None
