"""Единый локальный агрегатор и экспортер аудита безопасности и телеметрии Mikee (v31).

Собирает только метаданные (без сырых аргументов и секретов) из:
- execution_runtime.RUNTIME.events()
- tool_registry.PERMISSIONS.audit_log()
- egress_manager.EGRESS.audit_log()
- activity.ActivityCenter.list_tasks()
"""
import dataclasses
import datetime
import json
import os
import re

import activity
import egress_manager
import execution_runtime
import sensitive_text
import tool_registry

_SECRET_INLINE_RE = re.compile(
    r"(?:\bsk-[A-Za-z0-9_-]{16,}\b|\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bAIza[0-9A-Za-z_-]{20,}\b|"
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}\b)",
    re.I,
)


def _sanitize_value(value):
    """Рекурсивно очистить строки от секретов и чувствительных фрагментов."""
    if isinstance(value, str):
        cleaned = sensitive_text.redact_sensitive_lines(value)
        cleaned = _SECRET_INLINE_RE.sub("[REDACTED]", cleaned)
        if egress_manager.contains_secret_pattern(cleaned):
            return "[REDACTED_SECRET]"
        return cleaned
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v) for v in value]
    return value


def _to_safe_dict(entry) -> dict:
    if hasattr(entry, "to_dict") and callable(entry.to_dict):
        raw = entry.to_dict()
    elif dataclasses.is_dataclass(entry):
        raw = dataclasses.asdict(entry)
    elif isinstance(entry, dict):
        raw = dict(entry)
    else:
        raw = {"value": str(entry)}
    return _sanitize_value(raw)


def collect_audit_snapshot(
    *,
    limit: int = 100,
    activity_db_path: str = None,
    runtime: execution_runtime.ToolRuntime = None,
    registry: tool_registry.ToolRegistry = None,
    egress: egress_manager.EgressManager = None,
) -> dict:
    """Собрать единый санитизированный снимок аудита всех подсистем безопасности."""
    cap = max(1, min(int(limit or 100), 500))
    rt = runtime or execution_runtime.RUNTIME
    reg = registry or tool_registry.PERMISSIONS
    eg = egress or egress_manager.EGRESS

    rt_events = [_to_safe_dict(e) for e in rt.events(limit=cap)]
    perm_entries = [_to_safe_dict(e) for e in reg.audit_log(limit=cap)]
    egress_entries = [_to_safe_dict(e) for e in eg.audit_log(limit=cap)]

    tasks = []
    try:
        ac = activity.ActivityCenter(db_path=activity_db_path) if activity_db_path else activity.ActivityCenter()
        for t in ac.list_tasks(limit=min(cap, 50)):
            tasks.append(_sanitize_value({
                "id": t.get("id", ""),
                "title": str(t.get("title", ""))[:120],
                "kind": t.get("kind", ""),
                "status": t.get("status", ""),
                "updated_at": t.get("updated_at", 0),
            }))
    except Exception:
        tasks = []

    denied_permissions = sum(1 for p in perm_entries if not p.get("authorized", False))
    blocked_egress = sum(1 for e in egress_entries if not e.get("allowed", False))

    return {
        "ok": True,
        "schema_version": "1.0",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "summary": {
            "runtime_events": len(rt_events),
            "permission_decisions": len(perm_entries),
            "denied_permissions": denied_permissions,
            "egress_decisions": len(egress_entries),
            "blocked_egress": blocked_egress,
            "tracked_tasks": len(tasks),
        },
        "runtime_events": rt_events,
        "permission_audit": perm_entries,
        "egress_audit": egress_entries,
        "tasks": tasks,
    }


def render_audit_markdown(snapshot: dict) -> str:
    """Сформировать компактный Markdown-отчёт аудита без секретов."""
    s = snapshot.get("summary") or {}
    lines = [
        "# Mikee — Сводный аудит безопасности и телеметрии",
        "",
        f"- **Дата:** {snapshot.get('generated_at', '')}",
        f"- **Событий ToolRuntime:** {s.get('runtime_events', 0)}",
        f"- **Решений ToolRegistry (PERMISSIONS):** {s.get('permission_decisions', 0)} (отклонено: {s.get('denied_permissions', 0)})",
        f"- **Решений EgressManager:** {s.get('egress_decisions', 0)} (заблокировано: {s.get('blocked_egress', 0)})",
        f"- **Задач в ActivityCenter:** {s.get('tracked_tasks', 0)}",
    ]
    return "\n".join(lines) + "\n"


def export_audit_snapshot(
    out_path: str = "",
    *,
    limit: int = 100,
    activity_db_path: str = None,
) -> dict:
    """Собрать и при указании out_path сохранить санитизированный аудит в JSON и Markdown."""
    snap = collect_audit_snapshot(limit=limit, activity_db_path=activity_db_path)
    md = render_audit_markdown(snap)
    snap["markdown"] = md
    if out_path:
        target = os.path.abspath(out_path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in snap.items() if k != "markdown"}, f, ensure_ascii=False, indent=2)
        md_path = os.path.splitext(target)[0] + ".md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md)
        snap["out_json"] = target
        snap["out_md"] = md_path
    return snap
