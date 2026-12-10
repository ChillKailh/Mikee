"""Единый локальный диагностический CLI и отчёт готовности Mikee на ПК пользователя (ЧАСТЬ 22.6 и 27.8).

Собирает фактические данные об оборудовании, Ollama, голосе, OS-изоляции и целостности БД
без имитации проверки и без автоскачивания моделей.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config  # noqa: E402
import db_migrations  # noqa: E402
import local_benchmark  # noqa: E402
import sandbox_probe  # noqa: E402
import tts  # noqa: E402


def run_doctor_report(*, include_benchmark: bool = False) -> dict:
    """Сформировать полный локальный диагностический отчёт по текущему устройству."""
    hw = local_benchmark.probe_hardware()
    rec = local_benchmark.recommend_context_profile(hw)
    tags = local_benchmark.list_installed_ollama_models()

    benchmarks = []
    if include_benchmark and tags.get("reachable") and tags.get("models"):
        bench = local_benchmark.run_full_benchmark()
        benchmarks = bench.get("benchmarks") or []

    try:
        voice_status = tts.status()
    except Exception as exc:
        voice_status = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    isolation = sandbox_probe.probe_isolation_capabilities()

    db_checks = {}
    for db_name in ("mike_activity.db", "mike_workspace.db"):
        p = os.path.join(HERE, db_name)
        db_checks[db_name] = db_migrations.check_integrity(p)

    return {
        "generated_at": time.time(),
        "verification_scope": "local_device_probe",
        "hardware": hw,
        "recommended_context": rec,
        "ollama": {
            "url": getattr(config, "OLLAMA_URL", "http://127.0.0.1:11434"),
            "reachable": bool(tags.get("reachable")),
            "installed_models": tags.get("models") or [],
            "error": tags.get("error", ""),
        },
        "benchmarks": benchmarks,
        "voice": voice_status,
        "isolation": isolation,
        "databases": db_checks,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Mikee Local Doctor — локальная диагностика ПК")
    parser.add_argument("--json", action="store_true", help="Вывести отчёт в JSON")
    parser.add_argument("--benchmark", action="store_true", help="Выполнить замер TTFT и tok/s для установленной модели Ollama")
    args = parser.parse_args(argv)

    report = run_doctor_report(include_benchmark=bool(args.benchmark))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        hw = report["hardware"]
        ol = report["ollama"]
        iso = report["isolation"]
        print(f"ОС: {hw.get('os')} {hw.get('os_release')} | Python {hw.get('python')}")
        print(f"CPU: {hw.get('cpu')} ({hw.get('cpu_cores')} ядер) | RAM: {hw.get('ram_available_gb')}/{hw.get('ram_total_gb')} ГБ")
        if hw.get("gpu_detected"):
            print(f"GPU: {hw.get('gpu_name')} | VRAM: {hw.get('vram_free_mb')}/{hw.get('vram_total_mb')} МБ")
        else:
            print("GPU: NVIDIA nvidia-smi не обнаружен")
        print(f"Ollama ({ol.get('url')}): {'доступен' if ol.get('reachable') else 'недоступен'} | Модели: {', '.join(ol.get('installed_models') or []) or 'нет'}")
        print(f"OS-изоляция: {iso.get('note')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
