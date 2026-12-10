"""Context Manager для локальных моделей Mikee (ЧАСТЬ 12.2, CTX-001).

Разделяет бюджеты контекста по слоям (session, history, memory, skills, project, rag, docs),
удаляет дубликаты, сжимает старую историю и очищает секреты до передачи модели.
"""
import hashlib

import egress_manager
import sensitive_text

DEFAULT_LAYER_BUDGETS = {
    "session": 1200,
    "memory": 1000,
    "skills": 1600,
    "project": 2200,
    "rag": 1800,
    "docs": 1400,
    "history": 2800,
}


def _sanitize_chunk(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    safe = sensitive_text.redact_sensitive_lines(raw)
    lines = []
    for line in safe.splitlines():
        if egress_manager.contains_secret_pattern(line):
            lines.append("[строка скрыта: обнаружен секрет]")
        else:
            lines.append(line)
    return "\n".join(lines).strip()


def _trim_text(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= 24:
        return text[:max_chars]
    return text[: max_chars - 16].rstrip() + "\n…[сокращено]"


def deduplicate_blocks(blocks: list) -> list:
    """Удалить точные и пробельно-эквивалентные дубликаты текстовых блоков с сохранением порядка."""
    seen = set()
    out = []
    for b in blocks or []:
        s = _sanitize_chunk(b)
        if not s:
            continue
        norm = " ".join(s.split()).lower()
        digest = hashlib.sha1(norm.encode("utf-8", errors="ignore")).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        out.append(s)
    return out


def compress_history(messages: list, *, max_chars: int = 2800, keep_recent: int = 4) -> list:
    """Сжать старую историю диалога, сохранив последние сообщения и ключевые решения."""
    cleaned = []
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "user")
        content = _sanitize_chunk(msg.get("content") or "")
        if content:
            cleaned.append({"role": role, "content": content})

    if not cleaned:
        return []

    total = sum(len(m["content"]) for m in cleaned)
    if total <= max_chars:
        return cleaned

    recent = cleaned[-max(1, int(keep_recent)):]
    older = cleaned[:-max(1, int(keep_recent))] if len(cleaned) > keep_recent else []

    recent_chars = sum(len(m["content"]) for m in recent)
    summary_budget = max(0, max_chars - recent_chars)

    if older and summary_budget >= 80:
        bullets = []
        for m in older:
            first_line = m["content"].splitlines()[0][:120]
            bullets.append(f"- {m['role']}: {first_line}")
        summary = _trim_text("Краткая сводка предыдущих шагов:\n" + "\n".join(bullets), summary_budget)
        return [{"role": "system", "content": summary}] + recent

    # Если даже последние сообщения превышают бюджет — аккуратно подрезаем самые длинные
    per_msg = max(120, max_chars // max(1, len(recent)))
    return [{"role": m["role"], "content": _trim_text(m["content"], per_msg)} for m in recent]


def build_context_bundle(
    *,
    total_budget_chars: int = 10000,
    layer_budgets: dict = None,
    session_blocks: list = None,
    memory_blocks: list = None,
    skill_blocks: list = None,
    project_blocks: list = None,
    rag_blocks: list = None,
    doc_blocks: list = None,
    history_messages: list = None,
) -> dict:
    """Собрать сбалансированный, очищенный от секретов и дублей пакет контекста под заданный бюджет."""
    budgets = dict(DEFAULT_LAYER_BUDGETS)
    if isinstance(layer_budgets, dict):
        for k, v in layer_budgets.items():
            if k in budgets:
                budgets[k] = max(0, int(v))

    raw_layers = {
        "session": session_blocks or [],
        "memory": memory_blocks or [],
        "skills": skill_blocks or [],
        "project": project_blocks or [],
        "rag": rag_blocks or [],
        "docs": doc_blocks or [],
    }

    layers_out = {}
    used_chars = 0
    remaining_total = max(200, int(total_budget_chars))

    for name in ("session", "memory", "skills", "project", "rag", "docs"):
        deduped = deduplicate_blocks(raw_layers[name])
        joined = "\n\n".join(deduped)
        limit = min(budgets[name], remaining_total)
        trimmed = _trim_text(joined, limit)
        layers_out[name] = trimmed
        used_chars += len(trimmed)
        remaining_total = max(0, int(total_budget_chars) - used_chars)

    hist_limit = min(budgets["history"], remaining_total)
    compressed_hist = compress_history(history_messages or [], max_chars=hist_limit)
    hist_chars = sum(len(m["content"]) for m in compressed_hist)
    used_chars += hist_chars

    return {
        "layers": layers_out,
        "history": compressed_hist,
        "total_chars": used_chars,
        "budget_chars": int(total_budget_chars),
        "within_budget": used_chars <= int(total_budget_chars),
    }
