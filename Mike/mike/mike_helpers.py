"""Вспомогательные самодостаточные утилиты, вынесенные из монолита mike.py для облегчения сопровождения."""
import datetime
import difflib
import os
import re

import apps
import builtin
import config
import local_llm
import tool_registry


def strip_markdown_fences(s: str) -> str:
    """Извлечь содержимое первого fenced code block (```...```), если он есть."""
    m = re.search(r"```[\w+#-]*\n(.*?)```", str(s or ""), re.S)
    return (m.group(1) if m else str(s or "")).strip()


def app_match(name: str):
    """Программа по названию: config.APPS, затем ярлыки меню «Пуск» (apps.py), с допуском опечаток."""
    target, _ = apps.find(name)
    if target:
        return target
    words = str(name or "").split()
    for key, cmd in config.APPS.items():
        if any(difflib.SequenceMatcher(None, w, key).ratio() >= 0.8 for w in words):
            return cmd
    return None


def open_app_target(name: str, target: str, *, explicit_consent=False, opener=None) -> str:
    """Открыть найденное приложение только после проверки общей политики разрешений."""
    descriptor = tool_registry.ToolDescriptor(
        "desktop.app_open", "desktop", "system", title="Открыть приложение",
    )
    decision = tool_registry.PERMISSIONS.evaluate_descriptor(
        descriptor, explicit_consent=explicit_consent,
    )
    if not decision.authorized:
        return "Необходимо явное разрешение, чтобы открыть приложение."
    try:
        fn = opener if opener is not None else os.startfile
        fn(target)
        return f"Открываю {name}."
    except Exception as exc:
        return f"Не получилось открыть {name}: {exc}"


def save_lecture_docx(
    title: str,
    kind: str,
    secs: int,
    summary: str,
    transcript: str,
    *,
    lectures_dir: str,
) -> str:
    """Сохранить конспект и полную расшифровку лекции/встречи в DOCX."""
    import docx

    os.makedirs(lectures_dir, exist_ok=True)
    stem = re.sub(r"[^\w\- .]+", "", str(title or "")).strip()[:60] or kind
    path = os.path.join(lectures_dir, f"{stem} {datetime.datetime.now():%d.%m %H-%M}.docx")
    d = docx.Document()
    d.add_heading(title, 0)
    d.add_paragraph(
        f"{kind.capitalize()} · {datetime.datetime.now():%d.%m.%Y} · {builtin.fmt_duration(secs)} · "
        "расшифровка GigaAM, конспект локальной модели"
    )
    d.add_heading("Конспект", 1)
    for line in str(summary or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^#+\s", s):
            d.add_heading(re.sub(r"^#+\s*", "", s), 2)
        elif re.match(r"^[-•*]\s", s):
            d.add_paragraph(re.sub(r"^[-•*]\s*", "", s).replace("**", ""), style="List Bullet")
        else:
            d.add_paragraph(s.replace("**", ""))
    d.add_heading("Полная расшифровка", 1)
    sentences = re.split(r"(?<=[.!?])\s+", str(transcript or ""))
    for i in range(0, len(sentences), 6):
        d.add_paragraph(" ".join(sentences[i:i + 6]))
    d.save(path)
    return path


def resolve_ollama_model(mode: str = "default", *, chat_model: str = None, project_overrides: dict = None) -> str:
    """Единое 3-уровневое разрешение локальной модели Ollama (чат -> проект -> глобально)."""
    return local_llm.resolve_model(
        mode=mode,
        chat_model=chat_model,
        project_models=project_overrides,
    )
