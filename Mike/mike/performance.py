"""Профили производительности, ResourceGuard и мониторинг ресурсов (i7-12650H / 16 ГБ RAM / RTX 4050 6 ГБ VRAM)."""
import gc
import os
import shutil
import subprocess
import sys

try:
    import psutil
except ImportError:
    psutil = None

import config

LOW_RAM_THRESHOLD_GB = 2.5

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



def is_on_battery() -> bool:
    """Проверить, работает ли ноутбук от батареи (Win32 GetSystemPowerStatus / Linux power_supply)."""
    if sys.platform == "win32":
        try:
            import ctypes

            class SYSTEM_POWER_STATUS(ctypes.Structure):
                _fields_ = [
                    ("ACLineStatus", ctypes.c_byte),
                    ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte),
                    ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong),
                    ("BatteryFullLifeTime", ctypes.c_ulong),
                ]

            st = SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                return st.ACLineStatus == 0
        except Exception:
            return False
    else:
        ps_dir = "/sys/class/power_supply"
        if os.path.isdir(ps_dir):
            try:
                for name in os.listdir(ps_dir):
                    if name.startswith(("AC", "ADP", "ACAD")):
                        online_p = os.path.join(ps_dir, name, "online")
                        if os.path.isfile(online_p):
                            with open(online_p, "r", encoding="utf-8") as f:
                                return f.read().strip() == "0"
            except Exception:
                return False
    return False


def recommended_keep_alive(profile: str = None, *, on_battery: bool = None) -> str:
    """Рекомендуемый OLLAMA keep_alive для быстрого освобождения VRAM при простое."""
    bat = is_on_battery() if on_battery is None else bool(on_battery)
    prof = "eco" if bat else get_profile(profile)
    if prof == "eco":
        return "60s"
    if prof == "balanced":
        return "2m"
    return "5m"


def get_profile(name: str = None) -> str:
    raw = str(name or getattr(config, "PERFORMANCE_PROFILE", "balanced") or "balanced").strip().lower()
    return raw if raw in PROFILES else "balanced"


def _fallback_ram_stats() -> tuple[float, float, float, float]:
    """Получить (ram_pct, ram_used_gb, ram_available_gb, ram_total_gb) без psutil (Win32 / Linux /proc/meminfo)."""
    if sys.platform == "win32":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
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

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_gb = round(stat.ullTotalPhys / (1024 ** 3), 2)
                avail_gb = round(stat.ullAvailPhys / (1024 ** 3), 2)
                used_gb = round(max(0.0, total_gb - avail_gb), 2)
                return float(stat.dwMemoryLoad), used_gb, avail_gb, total_gb
        except Exception:
            pass
    elif os.path.isfile("/proc/meminfo"):
        try:
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        val = parts[1].strip().split()[0]
                        info[parts[0].strip()] = int(val) * 1024
            total = info.get("MemTotal", 0)
            avail = info.get("MemAvailable", info.get("MemFree", 0))
            if total > 0:
                total_gb = round(total / (1024 ** 3), 2)
                avail_gb = round(avail / (1024 ** 3), 2)
                used_gb = round(max(0.0, total_gb - avail_gb), 2)
                pct = round((total - avail) * 100.0 / total, 1)
                return pct, used_gb, avail_gb, total_gb
        except Exception:
            pass
    return 0.0, 0.0, 0.0, 0.0


def sample_resources() -> dict:
    """Снять текущие показатели CPU, RAM и GPU/VRAM (если доступно)."""
    if psutil is not None:
        vm = psutil.virtual_memory()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        ram_pct = float(vm.percent)
        ram_available_gb = round(vm.available / (1024 ** 3), 2)
        ram_used_gb = round((vm.total - vm.available) / (1024 ** 3), 2)
        ram_total_gb = round(vm.total / (1024 ** 3), 2)
    else:
        cpu_pct = 0.0
        ram_pct, ram_used_gb, ram_available_gb, ram_total_gb = _fallback_ram_stats()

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
                timeout=2, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
        "ram_available_gb": ram_available_gb,
        "ram_total_gb": ram_total_gb,
        "gpu_name": gpu_name,
        "vram_used_mb": vram_used_mb,
        "vram_total_mb": vram_total_mb,
        "vram_pct": vram_pct,
    }


def recommend_execution_limits(profile: str = None, *, resources: dict = None, on_battery: bool = None) -> dict:
    """Вычислить безопасные лимиты очереди/параллелизма без переключения выбранной модели."""
    bat = is_on_battery() if on_battery is None else bool(on_battery)
    prof_key = "eco" if (bat and profile is None) else get_profile(profile)
    spec = PROFILES[prof_key]
    res = resources if isinstance(resources, dict) else sample_resources()

    max_agents = spec["max_parallel_agents"]
    context_cap = spec["context_cap"]
    constrained = False
    reason = ""
    if bat:
        max_agents = 1
        context_cap = min(context_cap, 4096)
        constrained = True
        reason = "Работа от батареи (режим экономии)"

    if res.get("ram_pct", 0.0) >= spec["throttle_ram_pct"]:
        max_agents = 1
        context_cap = min(context_cap, 4096)
        constrained = True
        reason = f"Высокая загрузка RAM ({res['ram_pct']:.0f}%)"
    if res.get("ram_total_gb", 0.0) > 0 and res.get("ram_available_gb", 99.0) < LOW_RAM_THRESHOLD_GB:
        max_agents = 1
        context_cap = min(context_cap, 4096)
        constrained = True
        low_msg = f"Мало свободной RAM ({res['ram_available_gb']:.1f} ГБ)"
        reason = (reason + "; " if reason else "") + low_msg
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
        "on_battery": bat,
        "keep_alive": recommended_keep_alive(prof_key, on_battery=bat),
        "reason": reason,
        "resources": res,
    }


def resource_guard_check(profile: str = None, *, resources: dict = None, free_caches_cb=None) -> dict:
    """ResourceGuard для 16 ГБ RAM / 6 ГБ VRAM: при нехватке памяти очищает кэши и сжимает контекст (модель не переключает)."""
    limits = recommend_execution_limits(profile, resources=resources)
    res = limits["resources"]
    low_memory = bool(limits["constrained"])
    caches_freed = False
    if low_memory:
        if free_caches_cb:
            try:
                free_caches_cb()
                caches_freed = True
            except Exception:
                pass
        gc.collect()

    context_max_chars = 8000 if low_memory else (10000 if limits["profile"] == "eco" else 14000)
    warning = ""
    if low_memory:
        warning = (
            f"Ограничение памяти ({limits['reason']}). "
            "Контекст автоматически сжат и параллельные тяжёлые задачи отключены; выбранная модель не изменена."
        )
    return {
        "ok": True,
        "low_memory": low_memory,
        "caches_freed": caches_freed,
        "context_max_chars": context_max_chars,
        "warning": warning,
        "limits": limits,
        "resources": res,
    }
