"""Автономный прогон локальной приёмки Mikee на Windows 11 / RTX 4050 (v30).

Запускает полный набор проверок (`tests/run_checks.py`), диагностику устройства
(`local_doctor.py`), опциональный benchmark Ollama и `EvaluationEngine`, после чего
формирует честный Markdown-отчёт с рекомендуемыми статусами верификации.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
MIKE_ROOT = os.path.abspath(os.path.join(TESTS_DIR, ".."))
MIKE_SRC = os.path.join(MIKE_ROOT, "mike")
if MIKE_SRC not in sys.path:
    sys.path.insert(0, MIKE_SRC)

import local_doctor  # noqa: E402

_SUMMARY_RE = re.compile(r"Тестов:\s*(\d+),\s*упало:\s*(\d+)(?:,\s*нужен Windows:\s*(\d+))?")


def parse_run_checks_output(output: str, returncode: int) -> dict:
    """Разобрать вывод tests/run_checks.py в структурированную сводку."""
    text = str(output or "")
    m = _SUMMARY_RE.search(text)
    total = int(m.group(1)) if m else 0
    failed = int(m.group(2)) if m else (1 if returncode != 0 else 0)
    win_skipped = int(m.group(3)) if (m and m.group(3) is not None) else 0
    executed = max(0, total - win_skipped)
    ok = (returncode == 0) and (failed == 0) and (total > 0)
    return {
        "ok": ok,
        "returncode": int(returncode),
        "total": total,
        "executed": executed,
        "failed": failed,
        "windows_skipped": win_skipped,
        "tail": "\n".join(text.splitlines()[-12:]),
    }


def run_test_suite(mike_root: str = MIKE_ROOT, timeout: int = 300) -> dict:
    """Запустить Mike/tests/run_checks.py без генерации __pycache__."""
    script = os.path.join(os.path.abspath(mike_root), "tests", "run_checks.py")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, script],
        cwd=os.path.abspath(mike_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=max(30, int(timeout)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return parse_run_checks_output(combined, proc.returncode)


def compute_verification_verdict(
    *,
    platform_name: str,
    test_summary: dict,
    doctor_report: dict,
    eval_report: dict = None,
) -> dict:
    """Вычислить честный статус верификации строго по правилам Master Spec v4.0."""
    is_win = str(platform_name).lower() == "win32"
    tests_ok = bool(test_summary and test_summary.get("ok"))
    win_skipped = int((test_summary or {}).get("windows_skipped", 0))

    hw = (doctor_report or {}).get("hardware") or {}
    has_gpu = bool(hw.get("gpu") or hw.get("gpu_name") or hw.get("vram_total_mb"))
    bench = (doctor_report or {}).get("benchmark")
    benchmarks_list = (doctor_report or {}).get("benchmarks") or []
    bench_ok = bool(
        (isinstance(bench, dict) and bench.get("ok"))
        or (isinstance(benchmarks_list, list) and any(isinstance(b, dict) and b.get("ok") for b in benchmarks_list))
    )
    oll = (doctor_report or {}).get("ollama") or {}
    ollama_ok = bool(oll.get("available") or oll.get("reachable"))

    windows_verified = bool(is_win and tests_ok and win_skipped == 0)
    hardware_verified = bool(windows_verified and has_gpu and ollama_ok and bench_ok)

    if not tests_ok:
        recommended = "Failed"
    elif hardware_verified:
        recommended = "Hardware Verified"
    elif windows_verified:
        recommended = "Windows Verified"
    else:
        recommended = "Integration Tested"

    remaining = []
    if not is_win:
        remaining.append("Запустить на реальном ПК с Windows 11 (текущая ОС не Windows).")
    if win_skipped > 0:
        remaining.append(f"Выполнить {win_skipped} Windows-тестов на Windows 11.")
    if not ollama_ok:
        remaining.append("Запустить локальный сервер Ollama с установленными моделями.")
    if not (has_gpu and bench_ok):
        remaining.append("Выполнить прогон с флагом --benchmark на реальном GPU (RTX 4050).")
    if eval_report is not None and not eval_report.get("ok"):
        remaining.append("Исправить замечания EvaluationEngine на выбранной локальной модели.")

    return {
        "platform": platform_name,
        "windows_verified": windows_verified,
        "hardware_verified": hardware_verified,
        "recommended_status": recommended,
        "remaining_steps": remaining,
    }


def render_markdown_report(report: dict) -> str:
    """Сформировать читаемый Markdown-отчёт локальной приёмки."""
    ts = report.get("generated_at", "")
    verdict = report.get("verdict") or {}
    tests = report.get("tests") or {}
    doctor = report.get("doctor") or {}
    hw = doctor.get("hardware") or {}
    ollama = doctor.get("ollama") or {}
    iso = doctor.get("isolation") or {}

    lines = [
        "# Mikee — Отчёт локальной приёмки (Windows Acceptance Report)",
        "",
        f"- **Дата:** {ts}",
        f"- **Платформа:** `{verdict.get('platform', sys.platform)}`",
        f"- **Рекомендуемый статус:** **{verdict.get('recommended_status', 'Unknown')}**",
        f"- **Windows Verified:** `{verdict.get('windows_verified', False)}`",
        f"- **Hardware Verified:** `{verdict.get('hardware_verified', False)}`",
        "",
        "## 1. Результаты автотестов (`tests/run_checks.py`)",
        "",
        "| Показатель | Значение |",
        "|---|---|",
        f"| Итог | {'OK' if tests.get('ok') else 'FAILED'} |",
        f"| Всего тестов обнаружено | {tests.get('total', 0)} |",
        f"| Реально выполнено | {tests.get('executed', 0)} |",
        f"| Падений | {tests.get('failed', 0)} |",
        f"| Пропущено (нужен Windows) | {tests.get('windows_skipped', 0)} |",
        "",
        "## 2. Железо, Ollama и изоляция (`local_doctor`)",
        "",
        f"- **CPU / RAM:** {hw.get('cpu_cores') or hw.get('cpu_count') or '?'} ядер, RAM всего: {hw.get('ram_total_gb', '?')} ГБ",
        f"- **GPU / VRAM:** {hw.get('gpu_name') or hw.get('gpu') or 'не обнаружен'} (VRAM: {hw.get('vram_total_mb', '?')} МБ)",
        f"- **Ollama доступен:** `{bool(ollama.get('available') or ollama.get('reachable'))}` (моделей: {len(ollama.get('model_names') or ollama.get('installed_models') or ollama.get('models') or [])})",
        f"- **OS-изоляция (`subprocess_is_sandbox`):** `{iso.get('subprocess_is_sandbox', False)}`, сильная песочница: `{iso.get('strong_isolation_available', False)}`",
    ]

    if report.get("eval"):
        ev = report["eval"]
        lines.extend([
            "",
            "## 3. Объективная оценка (`EvaluationEngine`)",
            "",
            f"- **Статус:** `{'OK' if ev.get('ok') else 'FAILED'}` ({ev.get('score_pct', 0)}%)",
        ])

    rem = verdict.get("remaining_steps") or []
    if rem:
        lines.extend(["", "## Что осталось до полного подтверждения", ""])
        for item in rem:
            lines.append(f"- {item}")

    return "\n".join(lines) + "\n"


def run_acceptance(
    *,
    include_benchmark: bool = False,
    include_eval: bool = False,
    skip_tests: bool = False,
    out_md: str = "",
) -> dict:
    """Выполнить полный цикл локальной приёмки и при указании out_md сохранить отчёт."""
    test_summary = (
        {"ok": True, "returncode": 0, "total": 0, "executed": 0, "failed": 0, "windows_skipped": 0, "tail": "skipped"}
        if skip_tests
        else run_test_suite(MIKE_ROOT)
    )
    doctor_report = local_doctor.run_doctor_report(include_benchmark=bool(include_benchmark))
    eval_report = None
    if include_eval:
        import workspace_bridge
        eval_report = workspace_bridge.run_evaluation_suite()

    verdict = compute_verification_verdict(
        platform_name=sys.platform,
        test_summary=test_summary,
        doctor_report=doctor_report,
        eval_report=eval_report,
    )
    report = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "verdict": verdict,
        "tests": test_summary,
        "doctor": doctor_report,
        "eval": eval_report,
    }
    md = render_markdown_report(report)
    report["markdown"] = md

    if out_md:
        out_path = os.path.abspath(out_md)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md)
        json_path = os.path.splitext(out_path)[0] + ".json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in report.items() if k != "markdown"}, f, ensure_ascii=False, indent=2)
        report["out_md"] = out_path
        report["out_json"] = json_path

    return report


def main():
    parser = argparse.ArgumentParser(description="Mikee — локальная приёмка на Windows 11")
    parser.add_argument("--benchmark", action="store_true", help="Выполнить замер скорости Ollama на GPU")
    parser.add_argument("--eval", action="store_true", help="Выполнить объективный EvaluationEngine на Ollama")
    parser.add_argument("--out", default="windows_acceptance_report.md", help="Путь сохранения Markdown-отчёта")
    args = parser.parse_args()

    res = run_acceptance(
        include_benchmark=args.benchmark,
        include_eval=args.eval,
        out_md=args.out,
    )
    print(res["markdown"])
    print(f"Отчёт сохранён: {res.get('out_md', '')}")
    if not res["tests"].get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    main()
