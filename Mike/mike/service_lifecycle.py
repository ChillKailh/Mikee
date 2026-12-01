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


def start_reusable_workers(targets, stop_event, existing_threads, *,
                           thread_factory=None, join_timeout=0.5):
    """Start missing named workers and keep already-live workers.

    This mirrors the app-service group: if a previous stop event is set, a new
    generation event is created; live workers are reused by name. On partial
    startup failure, signal and join every worker known to the group, then
    return only those still alive along with the exception.
    """
    factory = thread_factory or threading.Thread
    if stop_event.is_set():
        stop_event = threading.Event()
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
        for worker in workers:
            worker.join(timeout=max(0.0, float(join_timeout)))
        alive = [worker for worker in workers if worker.is_alive()]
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
    workers = [
        factory(target=target, args=(stop_event,), name=name, daemon=True)
        for target, name in targets
    ]
    started = []
    try:
        for worker in workers:
            worker.start()
            started.append(worker)
    except Exception as exc:
        stop_event.set()
        for worker in started:
            worker.join(timeout=max(0.0, float(join_timeout)))
        alive = [worker for worker in started if worker.is_alive()]
        return False, stop_event, alive, exc
    return True, stop_event, workers, None
