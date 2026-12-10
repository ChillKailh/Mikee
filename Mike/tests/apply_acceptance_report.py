"""Строгий валидатор отчёта Windows-приёмки и генератор обновлений статусов (v31).

Принимает JSON-отчёт от `windows_acceptance_runner.py`, проверяет, что прогон
действительно выполнялся на Windows (`win32`), без падений и без пропущенных
Windows-тестов, и только после этого разрешает обновление статусов требований
(`Windows Verified` / `Hardware Verified`) в `docs/MIkee-requirements.md`.
"""
import argparse
import json
import os
import sys

WINDOWS_SCOPED_REQ_IDS = ("COMP-001", "VOICE-001", "UPDATE-001")
HARDWARE_SCOPED_REQ_IDS = ("AI-001", "EVAL-001")


def validate_acceptance_report(report: dict) -> dict:
    """Проверить подлинность и полноту отчёта локальной приёмки (fail-closed)."""
    if not isinstance(report, dict):
        return {"ok": False, "eligible_updates": {}, "error": "Отчёт должен быть JSON-объектом."}

    verdict = report.get("verdict") or {}
    tests = report.get("tests") or {}
    doctor = report.get("doctor") or {}

    platform_name = str(verdict.get("platform") or "").lower()
    tests_ok = bool(tests.get("ok"))
    failed = int(tests.get("failed", 1))
    total = int(tests.get("total", 0))
    win_skipped = int(tests.get("windows_skipped", 1))

    if platform_name != "win32":
        return {
            "ok": False,
            "eligible_updates": {},
            "error": f"Повышение до Windows Verified запрещено: отчёт собран на платформе '{platform_name or 'unknown'}', а не 'win32'.",
        }
    if not tests_ok or failed != 0 or total <= 0 or win_skipped != 0:
        return {
            "ok": False,
            "eligible_updates": {},
            "error": f"Тесты не прошли полную Windows-приёмку (ok={tests_ok}, total={total}, failed={failed}, windows_skipped={win_skipped}).",
        }

    updates = {req_id: "Windows Verified" for req_id in WINDOWS_SCOPED_REQ_IDS}

    hw = doctor.get("hardware") or {}
    ollama = doctor.get("ollama") or {}
    bench = doctor.get("benchmark") or {}
    benchmarks_list = doctor.get("benchmarks") or []
    has_gpu = bool(hw.get("gpu") or hw.get("gpu_name") or hw.get("vram_total_mb"))
    ollama_ok = bool(ollama.get("available") or ollama.get("reachable"))
    bench_ok = bool(
        (isinstance(bench, dict) and bench.get("ok"))
        or (isinstance(benchmarks_list, list) and any(isinstance(b, dict) and b.get("ok") for b in benchmarks_list))
    )
    if has_gpu and ollama_ok and bench_ok:
        for req_id in HARDWARE_SCOPED_REQ_IDS:
            updates[req_id] = "Hardware Verified"

    return {
        "ok": True,
        "platform": platform_name,
        "tests_total": total,
        "eligible_updates": updates,
        "hardware_verified": all(updates.get(r) == "Hardware Verified" for r in HARDWARE_SCOPED_REQ_IDS),
    }


def apply_updates_to_requirements_text(md_text: str, eligible_updates: dict) -> tuple[str, list]:
    """Обновить колонку статуса для подтверждённых ID в тексте таблицы MIkee-requirements.md."""
    if not eligible_updates:
        return md_text, []
    changed = []
    out_lines = []
    for line in str(md_text or "").splitlines():
        updated_line = line
        for req_id, new_status in eligible_updates.items():
            marker = f"| **{req_id}** |"
            if line.startswith(marker):
                parts = line.split("|")
                if len(parts) >= 9:
                    parts[-2] = f" **{new_status}** "
                    updated_line = "|".join(parts)
                    changed.append({"id": req_id, "status": new_status})
                break
        out_lines.append(updated_line)
    return "\n".join(out_lines) + ("\n" if md_text.endswith("\n") else ""), changed


def apply_report_file(report_json_path: str, requirements_md_path: str, *, dry_run: bool = True) -> dict:
    """Загрузить JSON-отчёт, проверить его и (при dry_run=False) обновить MIkee-requirements.md."""
    with open(report_json_path, "r", encoding="utf-8") as f:
        report = json.load(f)
    check = validate_acceptance_report(report)
    if not check["ok"]:
        return check

    with open(requirements_md_path, "r", encoding="utf-8") as f:
        orig_md = f.read()
    new_md, changed = apply_updates_to_requirements_text(orig_md, check["eligible_updates"])
    if not dry_run and changed:
        with open(requirements_md_path, "w", encoding="utf-8") as f:
            f.write(new_md)

    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "changed": changed,
        "hardware_verified": check["hardware_verified"],
    }


def main():
    parser = argparse.ArgumentParser(description="Валидация Windows-отчёта приёмки и обновление MIkee-requirements.md")
    parser.add_argument("report_json", help="Путь к windows_acceptance_report.json")
    parser.add_argument(
        "--requirements",
        default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "MIkee-requirements.md")),
        help="Путь к docs/MIkee-requirements.md",
    )
    parser.add_argument("--apply", action="store_true", help="Применить обновления в файл (по умолчанию dry-run)")
    args = parser.parse_args()
    res = apply_report_file(args.report_json, args.requirements, dry_run=not args.apply)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    main()
