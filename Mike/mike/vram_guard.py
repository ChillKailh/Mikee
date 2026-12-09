"""Живой HUD ресурсов (VRAM / RAM / активные модели Ollama) и авто-выгрузка по простою.

Помогает беречь 6 ГБ VRAM и 16 ГБ RAM на ноутбуке:
- показывает в UI текущее потребление видеопамяти и загруженную модель Ollama;
- если пользователь не обращался к LLM N минут (по умолчанию 10), тихо выгружает
  модель из VRAM через local_llm.unload_model().
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.request

import config

_LOCK = threading.Lock()
_LAST_ACTIVITY_TS = 0.0
_SNAPSHOT_CACHE: tuple[float, dict] = (0.0, {})
_IDLE_GUARD: IdleVramUnloader | None = None


def touch_activity() -> None:
    """Отметить активность LLM (сбрасывает таймер авто-выгрузки VRAM)."""
    global _LAST_ACTIVITY_TS
    with _LOCK:
        _LAST_ACTIVITY_TS = time.time()


def get_last_activity() -> float:
    with _LOCK:
        return _LAST_ACTIVITY_TS


def _query_nvidia_vram() -> dict:
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total,name",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=1.5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode == 0 and proc.stdout.strip():
            first = proc.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first.split(",")]
            if len(parts) >= 2:
                used = int(float(parts[0]))
                total = int(float(parts[1]))
                name = parts[2] if len(parts) > 2 else "GPU"
                return {
                    "available": True,
                    "used_mb": used,
                    "total_mb": total,
                    "percent": round(used * 100.0 / max(1, total), 1),
                    "gpu_name": name,
                }
    except Exception:
        pass
    return {"available": False, "used_mb": 0, "total_mb": 0, "percent": 0.0, "gpu_name": ""}


def _query_ram() -> dict:
    try:
        import psutil  # type: ignore
        vm = psutil.virtual_memory()
        return {
            "available": True,
            "used_gb": round(vm.used / (1024 ** 3), 1),
            "total_gb": round(vm.total / (1024 ** 3), 1),
            "percent": round(float(vm.percent), 1),
        }
    except Exception:
        pass
    # Фоллбэк для Linux /proc/meminfo
    if os.path.isfile("/proc/meminfo"):
        try:
            vals = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2:
                        vals[parts[0].rstrip(":")] = int(parts[1])
            tot = vals.get("MemTotal", 0)
            avail = vals.get("MemAvailable", vals.get("MemFree", 0))
            if tot > 0:
                used = max(0, tot - avail)
                return {
                    "available": True,
                    "used_gb": round(used / (1024 ** 2), 1),
                    "total_gb": round(tot / (1024 ** 2), 1),
                    "percent": round(used * 100.0 / tot, 1),
                }
        except Exception:
            pass
    return {"available": False, "used_gb": 0.0, "total_gb": 0.0, "percent": 0.0}


def _query_ollama_running_models(timeout: float = 1.2) -> list[dict]:
    base = str(getattr(config, "OLLAMA_URL", "") or getattr(config, "OLLAMA_HOST", "") or "http://127.0.0.1:11434").rstrip("/")
    url = f"{base}/api/ps"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        models = data.get("models") or []
        out = []
        for m in models:
            if not isinstance(m, dict):
                continue
            out.append({
                "name": str(m.get("name") or m.get("model") or ""),
                "size_vram_mb": round(int(m.get("size_vram") or 0) / (1024 ** 2)),
                "size_mb": round(int(m.get("size") or 0) / (1024 ** 2)),
            })
        return out
    except Exception:
        return []


def get_resource_snapshot(*, force: bool = False) -> dict:
    """Получить снимок VRAM, RAM и загруженных в Ollama моделей (с кэшем 4 с)."""
    global _SNAPSHOT_CACHE
    now = time.time()
    with _LOCK:
        if not force and _SNAPSHOT_CACHE[1] and (now - _SNAPSHOT_CACHE[0]) < 4.0:
            return dict(_SNAPSHOT_CACHE[1])

    vram = _query_nvidia_vram()
    ram = _query_ram()
    running = _query_ollama_running_models()
    idle_sec = int(max(0, now - get_last_activity())) if get_last_activity() > 0 else 0
    guard = _IDLE_GUARD
    snap = {
        "ok": True,
        "vram": vram,
        "ram": ram,
        "loaded_models": running,
        "idle_seconds": idle_sec,
        "auto_unload_enabled": bool(guard.enabled) if guard else True,
        "auto_unload_minutes": int(guard.idle_minutes) if guard else 10,
    }
    with _LOCK:
        _SNAPSHOT_CACHE = (now, dict(snap))
    return snap


class IdleVramUnloader:
    """Фоновый сторож: выгружает модель из VRAM после N минут простоя."""

    def __init__(self, *, idle_minutes: int = 10, check_interval: float = 30.0, unload_fn=None):
        self.idle_minutes = max(1, int(idle_minutes))
        self.check_interval = max(1.0, float(check_interval))
        self.enabled = True
        self._unload_fn = unload_fn
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._unloaded_for_ts = 0.0

    def configure(self, *, enabled: bool = None, idle_minutes: int = None) -> dict:
        if enabled is not None:
            self.enabled = bool(enabled)
        if idle_minutes is not None:
            self.idle_minutes = max(1, min(int(idle_minutes), 180))
        return {"ok": True, "enabled": self.enabled, "idle_minutes": self.idle_minutes}

    def check_once(self, *, now: float = None) -> dict:
        if not self.enabled:
            return {"unloaded": False, "reason": "disabled"}
        ts_now = time.time() if now is None else float(now)
        last = get_last_activity()
        if last <= 0 or last == self._unloaded_for_ts:
            return {"unloaded": False, "reason": "idle_already_handled"}
        if (ts_now - last) < self.idle_minutes * 60:
            return {"unloaded": False, "reason": "active"}

        fn = self._unload_fn
        if fn is None:
            import local_llm
            fn = local_llm.unload_model
        res = fn()
        self._unloaded_for_ts = last
        return {"unloaded": bool(res.get("ok", True)) if isinstance(res, dict) else True, "result": res}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="mike-vram-guard", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.check_interval):
            try:
                self.check_once()
            except Exception:
                pass


def get_idle_guard() -> IdleVramUnloader:
    global _IDLE_GUARD
    with _LOCK:
        if _IDLE_GUARD is None:
            _IDLE_GUARD = IdleVramUnloader(
                idle_minutes=int(getattr(config, "VRAM_AUTO_UNLOAD_MINUTES", 10) or 10)
            )
        return _IDLE_GUARD
