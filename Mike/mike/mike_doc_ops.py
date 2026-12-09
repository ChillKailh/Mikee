"""Операции создания и открытия локальных документов (DOCX/TXT/код), вынесенные из монолита mike.py."""

from __future__ import annotations

import datetime
import os
import re
import subprocess

import tool_registry

CODE_EXT = [
    (r"пайтон\w*|питон\w*|python", "py"),
    (r"javascript|джаваскрипт\w*|\bjs\b", "js"),
    (r"html|хтмл", "html"),
    (r"css", "css"),
    (r"c\+\+|си плюс плюс", "cpp"),
    (r"\bc#|си шарп", "cs"),
    (r"java\b|джав\w", "java"),
    (r"sql|эскуэль", "sql"),
    (r"bash|баш\b|powershell|пауэршелл", "ps1"),
    (r"json", "json"),
]

DOCUMENT_ACTIONS = {
    "write": tool_registry.ToolDescriptor(
        "desktop.document_write", "desktop", "write", title="Создать документ",
    ),
    "open": tool_registry.ToolDescriptor(
        "desktop.document_open", "desktop", "system", title="Открыть документ в редакторе",
    ),
}


def document_action_allowed(action: str, explicit_consent=False) -> bool:
    descriptor = DOCUMENT_ACTIONS.get(action)
    try:
        decision = tool_registry.PERMISSIONS.evaluate_descriptor(
            descriptor, explicit_consent=explicit_consent,
        )
    except Exception as exc:
        print("разрешение документа:", type(exc).__name__, exc)
        return False
    return bool(decision.authorized)


def target_app(t: str) -> str:
    return "word" if re.search(r"\b(ворд\w*|word|документ\w*)", str(t or "")) else "notepad"


def save_and_open(
    content: str,
    ext: str,
    app: str,
    title: str,
    *,
    notes_dir: str,
    explicit_consent=False,
    opener=None,
    popen_fn=None,
) -> tuple:
    if not document_action_allowed("write", explicit_consent):
        return None, False
    os.makedirs(notes_dir, exist_ok=True)
    stem = re.sub(r"[^\w\- ]+", "", str(title or "")).strip()[:40] or "Mike"
    stem = f"{stem} {datetime.datetime.now():%d.%m %H-%M}"
    if app == "word":
        import docx
        path = os.path.join(notes_dir, stem + ".docx")
        doc = docx.Document()
        for para in str(content or "").split("\n"):
            doc.add_paragraph(para)
        doc.save(path)
        if not document_action_allowed("open", explicit_consent):
            return path, False
        (opener or os.startfile)(path)
    else:
        path = os.path.join(notes_dir, f"{stem}.{ext}")
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(content or "").rstrip() + "\n")
        if not document_action_allowed("open", explicit_consent):
            return path, False
        (popen_fn or subprocess.Popen)(["notepad.exe", path])
    return path, True
