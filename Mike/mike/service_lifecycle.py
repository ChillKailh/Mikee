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
    from being multiplied by the number of workers. Unstarted thread objects
    are skipped because they cannot be joined and are not active workers.
    """
    current = current_thread if current_thread is not None else threading.current_thread()
    deadline = monotonic() + max(0.0, float(timeout))
    workers = tuple(threads)
    for worker in workers:
        if worker is current or getattr(worker, "ident", True) is None:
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


def start_reusable_workers(targets, stop_event, existing_threads, *,
                           thread_factory=None, join_timeout=0.5):
    """Start missing named workers and keep already-live workers.

    This mirrors the app-service group: workers from the current generation
    are reused by name. If the previous stop event is set, its live workers are
    joined before a fresh event and generation are created; a timed-out old
    generation blocks replacement instead of being mistaken for reusable work.
    On partial startup failure, signal and join known workers against one
    deadline, then return only those still alive along with the exception.
    """
    factory = thread_factory or threading.Thread
    existing_threads = tuple(existing_threads)
    if stop_event.is_set():
        # Workers bound to a set event belong to the previous generation. Never
        # report them as reused under a fresh event: they will still exit on the old one.
        previous = [worker for worker in existing_threads if worker.is_alive()]
        if threading.current_thread() in previous:
            error = RuntimeError("Нельзя запустить новое поколение из worker предыдущего поколения")
            return False, stop_event, previous, error
        previous = join_threads_until_timeout(previous, timeout=join_timeout)
        if previous:
            error = RuntimeError("Предыдущее поколение worker ещё не завершилось")
            return False, stop_event, previous, error
        stop_event = threading.Event()
        existing_threads = ()
    existing = {
        worker.name: worker
        for worker in existing_threads
        if worker.is_alive()
    }
    workers = list(existing.values())
    try:
        for target, name in targets:
            if name in existing:
                continue
            worker = factory(target=target, args=(stop_event,), name=name, daemon=True)
            worker.start()
            workers.append(worker)
    except Exception as exc:
        stop_event.set()
        alive = join_threads_until_timeout(workers, timeout=join_timeout)
        return False, stop_event, alive, exc
    return True, stop_event, workers, None


def start_generation_workers(targets, stop_event, existing_threads, *,
                             thread_factory=None, join_timeout=0.5):
    """Start one worker generation unless any worker from the old one is alive.

    This mirrors the periodic core-service group. Threads are constructed as a
    generation before any are started; if starting one fails, only workers
    successfully started are signalled, joined and retained.
    """
    alive = [worker for worker in existing_threads if worker.is_alive()]
    if alive:
        return not stop_event.is_set(), stop_event, existing_threads, None

    factory = thread_factory or threading.Thread
    stop_event = threading.Event()
    workers = []
    started = []
    try:
        # Construct the whole generation before starting it, but treat factory
        # failures as startup failures too (no partially started generation).
        workers = [
            factory(target=target, args=(stop_event,), name=name, daemon=True)
            for target, name in targets
        ]
        for worker in workers:
            worker.start()
            started.append(worker)
    except Exception as exc:
        stop_event.set()
        alive = join_threads_until_timeout(started, timeout=join_timeout)
        return False, stop_event, alive, exc
    return True, stop_event, workers, None

class RestartWhenIdle:
    """Run one restart callback after an old worker generation exits.

    One reaper owns all pending joins. Cancelling clears its callback but
    does not create another waiter; a later request can attach a new callback
    and additional workers to that same reaper.
    """

    def __init__(self, *, thread_factory=None, thread_name="Mike-restart-when-idle"):
        self._lock = threading.RLock()
        self._thread_factory = thread_factory or threading.Thread
        self._thread_name = thread_name
        self._thread = None
        self._pending_workers = set()
        self._pending_callback = None

    def cancel(self):
        """Cancel the pending restart without spawning another reaper later."""
        with self._lock:
            self._pending_callback = None

    def restart_when_idle(self, workers, callback):
        """Call callback after all live workers exit; repeated requests share one reaper.

        Returns False if called from one of the workers being joined. Requests
        made while a reaper is active update its pending work and callback.
        Exceptions while creating or starting the reaper are propagated.
        """
        current = threading.current_thread()
        alive = tuple(worker for worker in workers if worker.is_alive())
        if current in alive:
            return False

        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._pending_workers.update(alive)
                self._pending_callback = callback
                return True

            if not alive:
                callback()
                return True

            self._pending_workers.update(alive)
            self._pending_callback = callback

            def wait_and_restart():
                reaper = threading.current_thread()
                while True:
                    with self._lock:
                        pending = tuple(self._pending_workers)
                        self._pending_workers.clear()
                    for worker in pending:
                        if worker is not reaper:
                            worker.join()
                    if pending:
                        continue

                    with self._lock:
                        if self._thread is not reaper:
                            return
                        # A new request may have arrived after the empty snapshot.
                        # Re-check under the final lock before declaring the group idle.
                        if self._pending_workers:
                            continue
                        pending_callback = self._pending_callback
                        self._pending_callback = None
                        self._thread = None
                        # Keep the lock through callback: a concurrent cancel/stop
                        # then runs strictly before or after the new generation starts.
                        if pending_callback is not None:
                            pending_callback()
                        return

            thread = None
            try:
                thread = self._thread_factory(
                    target=wait_and_restart, name=self._thread_name, daemon=True
                )
                self._thread = thread
                thread.start()
            except Exception:
                if self._thread is thread:
                    self._thread = None
                self._pending_callback = None
                self._pending_workers.clear()
                raise
            return True


