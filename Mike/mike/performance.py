"""Профили производительности и мониторинг ресурсов (i7-12650H / 16 ГБ RAM / RTX 4050 6 ГБ VRAM)."""
import shutil
import subprocess

try:
    import psutil
except ImportError:
    psutil = None

import config

PROFILES = {
    "eco": {
        "label": "Экономичный",
        "max_parallel_agents": 1,
        "context_cap": 4096,
        "allow_parallel_heavy": False,
        "throttle_ram_pct": 78.0,
        "throttle_vram_pct": 75.0,
    },
    "balanced": {
        "label": "Сбалансированный",
        "max_parallel_agents": 2,
        "context_cap": 8192,
        "allow_parallel_heavy": False,
        "throttle_ram_pct": 85.0,
        "throttle_vram_pct": 82.0,
    },
    "max": {
        "label": "Максимальная производительность",
        "max_parallel_agents": 3,
        "context_cap": 12288,
        "allow_parallel_heavy": True,
        "throttle_ram_pct": 92.0,
        "throttle_vram_pct": 90.0,
    },
}


def get_profile(name: str = None) -> str:
    raw = str(name or getattr(config, "PERFORMANCE_PROFILE", "balanced") or "balanced").strip().lower()
    return raw if raw in PROFILES else "balanced"


def sample_resources() -> dict:
    """Снять текущие показатели CPU, RAM и GPU/VRAM (если доступно)."""
    if psutil is not None:
        vm = psutil.virtual_memory()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        ram_pct = float(vm.percent)
        ram_used_gb = round((vm.total - vm.available) / (1024 ** 3), 2)
        ram_total_gb = round(vm.total / (1024 ** 3), 2)
    else:
        cpu_pct, ram_pct, ram_used_gb, ram_total_gb = 0.0, 0.0, 0.0, 0.0

    vram_used_mb = None
    vram_total_mb = None
    vram_pct = None
    gpu_name = ""
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 3:
                    gpu_name = parts[0]
                    vram_used_mb = int(float(parts[1]))
                    vram_total_mb = int(float(parts[2]))
                    if vram_total_mb > 0:
                        vram_pct = round(vram_used_mb * 100.0 / vram_total_mb, 1)
        except Exception:
            pass

    return {
        "cpu_pct": cpu_pct,
        "ram_pct": ram_pct,
        "ram_used_gb": ram_used_gb,
        "ram_total_gb": ram_total_gb,
        "gpu_name": gpu_name,
        "vram_used_mb": vram_used_mb,
        "vram_total_mb": vram_total_mb,
        "vram_pct": vram_pct,
    }


def recommend_execution_limits(profile: str = None, *, resources: dict = None) -> dict:
    """Вычислить безопасные лимиты очереди/параллелизма без переключения выбранной модели."""
    prof_key = get_profile(profile)
    spec = PROFILES[prof_key]
    res = resources if isinstance(resources, dict) else sample_resources()

    max_agents = spec["max_parallel_agents"]
    context_cap = spec["context_cap"]
    constrained = False
    reason = ""

    if res.get("ram_pct", 0.0) >= spec["throttle_ram_pct"]:
        max_agents = 1
        context_cap = min(context_cap, 4096)
        constrained = True
        reason = f"Высокая загрузка RAM ({res['ram_pct']:.0f}%)"
    if res.get("vram_pct") is not None and res["vram_pct"] >= spec["throttle_vram_pct"]:
        max_agents = 1
        context_cap = min(context_cap, 4096)
        constrained = True
        reason = (reason + "; " if reason else "") + f"Высокая загрузка VRAM ({res['vram_pct']:.0f}%)"

    return {
        "profile": prof_key,
        "profile_label": spec["label"],
        "max_parallel_agents": max_agents,
        "context_cap": context_cap,
        "allow_parallel_heavy": spec["allow_parallel_heavy"] and not constrained,
        "constrained": constrained,
        "reason": reason,
        "resources": res,
    }
