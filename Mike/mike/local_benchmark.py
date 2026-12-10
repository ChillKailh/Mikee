"""Локальный диагностический benchmark оборудования и Ollama для Mikee (EVAL-001 / AI-001).

Строго локально: не обращается к облачным ИИ и никогда не скачивает отсутствующие модели Ollama.
"""
import json
import os
import platform
import subprocess
import time
import urllib.error
import urllib.request

import config
import local_llm
import performance


def _probe_nvidia_smi() -> dict:
    """Прочитать имя GPU и VRAM (МБ) через локальный nvidia-smi без мигающих окон."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=flags,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {"gpu_detected": False}
        first = res.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first.split(",")]
        if len(parts) < 4:
            return {"gpu_detected": False}
        return {
            "gpu_detected": True,
            "gpu_name": parts[0],
            "vram_total_mb": int(float(parts[1])),
            "vram_used_mb": int(float(parts[2])),
            "vram_free_mb": int(float(parts[3])),
        }
    except Exception:
        return {"gpu_detected": False}




def _probe_os_ram_gb() -> dict:
    """Нативное определение RAM без зависимости от psutil (Windows GlobalMemoryStatusEx / Linux /proc/meminfo)."""
    if os.name == "nt":
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                gb = 1024.0 ** 3
                return {
                    "ram_total_gb": round(stat.ullTotalPhys / gb, 2),
                    "ram_available_gb": round(stat.ullAvailPhys / gb, 2),
                }
        except Exception:
            pass
    elif os.path.isfile("/proc/meminfo"):
        try:
            vals = {}
            with open("/proc/meminfo", encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:"):
                        vals[parts[0]] = int(parts[1])
            if vals.get("MemTotal:"):
                kb_to_gb = 1024.0 * 1024.0
                return {
                    "ram_total_gb": round(vals["MemTotal:"] / kb_to_gb, 2),
                    "ram_available_gb": round(vals.get("MemAvailable:", 0) / kb_to_gb, 2),
                }
        except Exception:
            pass
    return {"ram_total_gb": 0.0, "ram_available_gb": 0.0}


def probe_hardware() -> dict:
    """Собрать фактический снимок CPU, RAM, GPU/VRAM и ОС на текущем устройстве."""
    ram = {}
    try:
        ram = performance.get_memory_stats() if hasattr(performance, "get_memory_stats") else {}
    except Exception:
        ram = {}

    if not ram or float(ram.get("ram_total_gb", 0.0) or 0.0) <= 0.0:
        try:
            guard = performance.resource_guard_check()
            ram = {
                "ram_total_gb": guard.get("ram_total_gb", 0.0),
                "ram_available_gb": guard.get("ram_available_gb", 0.0),
            }
        except Exception:
            ram = {"ram_total_gb": 0.0, "ram_available_gb": 0.0}

    if float(ram.get("ram_total_gb", 0.0) or 0.0) <= 0.0:
        ram = _probe_os_ram_gb()

    gpu = _probe_nvidia_smi()
    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "python": platform.python_version(),
        "cpu": platform.processor() or platform.machine() or "unknown",
        "cpu_cores": os.cpu_count() or 1,
        "ram_total_gb": round(float(ram.get("ram_total_gb", 0.0) or 0.0), 2),
        "ram_available_gb": round(float(ram.get("ram_available_gb", 0.0) or 0.0), 2),
        **gpu,
    }


def recommend_context_profile(hw: dict) -> dict:
    """Подобрать безопасные лимиты контекста на основе измеренных VRAM и RAM (без автопереключения моделей)."""
    vram_mb = int(hw.get("vram_total_mb") or 0)
    ram_gb = float(hw.get("ram_total_gb") or 0.0)
    if vram_mb >= 10000:
        return {
            "tier": "high_vram",
            "default_num_ctx": 12288,
            "vision_num_ctx": 8192,
            "max_loaded_models": 1,
            "recommended_env": {
                "OLLAMA_FLASH_ATTENTION": "1",
                "OLLAMA_KV_CACHE_TYPE": "q8_0",
                "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_NO_CLOUD": "1",
            },
        }
    if vram_mb >= 5500:
        # Класс RTX 4050 (6 ГБ VRAM) / 16 ГБ RAM
        return {
            "tier": "mid_6gb_vram",
            "default_num_ctx": 8192,
            "vision_num_ctx": 4096,
            "experimental_max_ctx": 12288 if ram_gb >= 15.0 else 8192,
            "max_loaded_models": 1,
            "recommended_env": {
                "OLLAMA_FLASH_ATTENTION": "1",
                "OLLAMA_KV_CACHE_TYPE": "q8_0",
                "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_NO_CLOUD": "1",
            },
        }
    return {
        "tier": "constrained",
        "default_num_ctx": 4096,
        "vision_num_ctx": 4096,
        "max_loaded_models": 1,
        "recommended_env": {
            "OLLAMA_NUM_PARALLEL": "1",
            "OLLAMA_MAX_LOADED_MODELS": "1",
            "OLLAMA_NO_CLOUD": "1",
        },
    }


def list_installed_ollama_models(timeout: float = 5.0) -> dict:
    """Получить список уже установленных локальных моделей через Ollama /api/tags (без автоскачивания)."""
    base = str(getattr(config, "OLLAMA_URL", "http://127.0.0.1:11434") or "http://127.0.0.1:11434").rstrip("/")
    url = f"{base}/api/tags"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [m.get("name", "") for m in (data.get("models") or []) if m.get("name")]
        return {"ok": True, "reachable": True, "models": models}
    except Exception as exc:
        return {"ok": False, "reachable": False, "models": [], "error": f"{type(exc).__name__}: {exc}"}


def benchmark_ollama_model(
    model: str,
    *,
    prompt: str = "Ответь одним коротким предложением на русском: 2 + 2 = ?",
    num_predict: int = 40,
    num_ctx: int = 4096,
    timeout: float = 45.0,
    cancel_event=None,
) -> dict:
    """Измерить TTFT (мс) и скорость генерации (tok/s) для УЖЕ установленной локальной модели Ollama."""
    target = str(model or "").strip()
    if not target:
        return {"ok": False, "model": "", "error": "не указано имя модели"}

    tags = list_installed_ollama_models(timeout=min(5.0, timeout))
    if not tags.get("reachable"):
        return {"ok": False, "model": target, "error": f"Ollama недоступен: {tags.get('error', '')}"}
    installed = tags.get("models") or []
    if target not in installed:
        return {
            "ok": False,
            "model": target,
            "error": f"Модель {target} не установлена в Ollama (автоскачивание запрещено).",
            "installed_models": installed,
        }

    base = str(getattr(config, "OLLAMA_URL", "http://127.0.0.1:11434") or "http://127.0.0.1:11434").rstrip("/")
    payload = json.dumps({
        "model": target,
        "prompt": prompt,
        "stream": True,
        "options": {"num_predict": int(num_predict), "num_ctx": int(num_ctx), "temperature": 0.1},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    vram_before = _probe_nvidia_smi().get("vram_used_mb")
    t_start = time.perf_counter()
    ttft_ms = None
    chunks = 0
    eval_count = 0
    eval_duration_ns = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw_line in resp:
                if cancel_event is not None and cancel_event.is_set():
                    return {"ok": False, "model": target, "cancelled": True, "error": "замер отменён пользователем"}
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                obj = json.loads(line)
                if obj.get("response"):
                    if ttft_ms is None:
                        ttft_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
                    chunks += 1
                if obj.get("done"):
                    eval_count = int(obj.get("eval_count") or chunks)
                    eval_duration_ns = int(obj.get("eval_duration") or 0)
                    break
    except Exception as exc:
        return {"ok": False, "model": target, "error": f"{type(exc).__name__}: {exc}"}

    total_sec = max(1e-6, time.perf_counter() - t_start)
    vram_after = _probe_nvidia_smi().get("vram_used_mb")
    if eval_duration_ns > 0 and eval_count > 0:
        tok_per_sec = round(eval_count / (eval_duration_ns / 1e9), 2)
    else:
        tok_per_sec = round(chunks / total_sec, 2)

    return {
        "ok": True,
        "model": target,
        "ttft_ms": ttft_ms if ttft_ms is not None else round(total_sec * 1000.0, 1),
        "total_ms": round(total_sec * 1000.0, 1),
        "tokens": eval_count or chunks,
        "tokens_per_sec": tok_per_sec,
        "vram_before_mb": vram_before,
        "vram_after_mb": vram_after,
    }


def run_full_benchmark(models: list = None, *, cancel_event=None) -> dict:
    """Выполнить полный локальный замер железа и выбранных установленных моделей Ollama."""
    hw = probe_hardware()
    rec = recommend_context_profile(hw)
    tags = list_installed_ollama_models()
    installed = tags.get("models") or []

    targets = [str(m).strip() for m in (models or []) if str(m).strip()]
    if not targets and installed:
        default_m = local_llm.resolve_model("default")
        targets = [default_m] if default_m in installed else [installed[0]]

    results = []
    for m in targets:
        if cancel_event is not None and cancel_event.is_set():
            break
        results.append(
            benchmark_ollama_model(
                m,
                num_ctx=rec.get("default_num_ctx", 8192),
                cancel_event=cancel_event,
            )
        )

    return {
        "ok": True,
        "hardware": hw,
        "recommendation": rec,
        "ollama_reachable": bool(tags.get("reachable")),
        "installed_models": installed,
        "benchmarks": results,
    }
