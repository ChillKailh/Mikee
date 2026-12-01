"""Управление длительными фоновыми задачами Mike."""
import threading
import time


class TaskRegistry:
    """Учитывает worker-потоки и позволяет безопасно дождаться их завершения."""

    def __init__(self):
        self._lock = threading.RLock()
        self._threads = {}
        self._accepting = True

    @property
    def active_names(self):
        with self._lock:
            return tuple(name for thread, name in self._threads.items() if thread.is_alive())

    def start(self, target, args=(), kwargs=None, *, name=None):
        """Запустить worker и зарегистрировать его до начала выполнения."""
        kwargs = dict(kwargs or {})
        label = str(name or getattr(target, "__name__", "background-task"))[:80]

        def run():
            try:
                target(*args, **kwargs)
            finally:
                with self._lock:
                    self._threads.pop(threading.current_thread(), None)

        worker = threading.Thread(target=run, name=f"Mike-task-{label}", daemon=True)
        with self._lock:
            if not self._accepting:
                return False
            self._threads[worker] = label
            try:
                worker.start()
            except Exception:
                self._threads.pop(worker, None)
                raise
        return True

    def resume(self):
        """Снова разрешить новые задачи после отменённого завершения приложения."""
        with self._lock:
            self._accepting = True

    def call(self, target, args=(), kwargs=None, *, name=None):
        """Выполнить задачу в реестре и синхронно вернуть её результат.

        Сама работа остаётся зарегистрированной до завершения, поэтому shutdown
        не может пропустить её, пока вызывающий UI/API поток ожидает ответ.
        """
        kwargs = dict(kwargs or {})
        completed = threading.Event()
        outcome = {}

        def invoke():
            try:
                outcome["result"] = target(*args, **kwargs)
            except BaseException as exc:
                outcome["error"] = exc
            finally:
                completed.set()

        if not self.start(invoke, name=name):
            return False, None
        completed.wait()
        if "error" in outcome:
            raise outcome["error"]
        return True, outcome.get("result")

    def wait(self, timeout=5.0, *, allow_current=False):
        """Закрыть приём новых задач и дождаться worker, не выполняя self-join.

        По умолчанию вызов из зарегистрированного worker отклоняется без
        изменения состояния. Для контролируемого выхода allow_current=True
        исключает только вызывающий поток, но ждёт все остальные задачи.
        """
        deadline = time.monotonic() + max(0.0, float(timeout))
        current = threading.current_thread()
        with self._lock:
            workers = list(self._threads)
            if current in workers and not allow_current:
                return False
            self._accepting = False
        for worker in workers:
            if worker is current:
                continue
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
        with self._lock:
            alive = [
                worker for worker in self._threads
                if worker is not current and worker.is_alive()
            ]
        return not alive


def wait_or_restore(wait, restore):
    """Дождаться остановки; при отказе или исключении восстановить службы."""
    try:
        stopped = wait()
    except Exception:
        restore()
        raise
    if stopped:
        return True
    restore()
    return False


def run_exclusive(lock, target):
    """Выполнить операцию только если её эксклюзивный замок свободен."""
    if not lock.acquire(blocking=False):
        return False, None
    try:
        return True, target()
    finally:
        lock.release()


def launch_replacement(start, release, reacquire, restore):
    """Передать singleton новой копии; восстановить службы только после возврата mutex."""
    release()
    try:
        return start()
    except Exception:
        # Без подтверждённого возврата mutex старый экземпляр не должен запускать
        # фоновые службы: иначе он может работать параллельно с другим Mike.
        if reacquire() is not True:
            raise RuntimeError("Не удалось подтвердить повторный захват mutex Mike")
        restore()
        raise
