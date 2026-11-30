"""Проверка доступности локального Ollama и установленных моделей Mike."""
import json
import threading
import urllib.request

import config


def fetch() -> list:
    """Вернуть установленные модели из локального API Ollama."""
    url = config.OLLAMA_URL.rstrip("/") + "/api/tags"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read(1_000_000).decode("utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        return []
    available = {
        item["name"] for item in payload["models"]
        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]
    }
    return [
        {"key": level, "short": f"{level}: {tag}",
         "status": "установлена" if tag in available else "не установлена",
         "installed": tag in available}
        for level, tag in config.OLLAMA_MODELS.items()
    ]


class Monitor:
    """Совместимый интерфейс старого usage_monitor без обращения к подпискам и CLI."""

    def __init__(self, get_exe=None, notify=None, on_update=None):
        self.notify = notify or (lambda _message: None)
        self.on_update = on_update or (lambda _models: None)
        self.limits = []
        self.available = False
        self.checked = False
        self._lock = threading.Lock()

    def check(self):
        if not self._lock.acquire(blocking=False):
            return
        try:
            self.limits = fetch()
            self.available = bool(self.limits)
            self.checked = True
            self.on_update(self.limits)
        finally:
            self._lock.release()

    def check_soon(self):
        threading.Thread(target=self.check, daemon=True).start()

    def loop(self, stop_event=None, every=300):
        """Периодически проверять Ollama; внешний владелец может остановить цикл через Event."""
        stop_event = stop_event if stop_event is not None else threading.Event()
        interval = max(0.1, float(every))
        while not stop_event.is_set():
            self.check()
            if stop_event.wait(interval):
                break

    def summary(self) -> str:
        if not self.checked:
            return "Пока не удалось проверить локальный Ollama."
        if not self.available:
            return "Ollama недоступна. Запустите её и проверьте адрес 127.0.0.1:11434."
        installed = [item["short"] for item in self.limits if item["installed"]]
        missing = [item["short"] for item in self.limits if not item["installed"]]
        result = "Ollama доступна. Установлены: " + (", ".join(installed) or "нет")
        if missing:
            result += ". Не установлены: " + ", ".join(missing)
        return result + "."
