"""Локальные инструменты Mike для работы с Word (.docx), Excel (.xlsx), PowerShell (.ps1) и файлами на ПК."""

from __future__ import annotations

import os
import re
import subprocess
import sys

_BLOCKED_PATH_PREFIXES = (
    r"c:\windows\system32",
    r"c:\windows\syswow64",
    r"c:\program files\windowsapps",
    "/etc",
    "/bin",
    "/sbin",
    "/usr/bin",
    "/boot",
)

_DANGEROUS_PS_PATTERNS = (
    r"\bformat-volume\b",
    r"\bclear-disk\b",
    r"\bstop-computer\b",
    r"\brestart-computer\b",
    r"\bbcdedit\b",
    r"\bdiskpart\b",
    r"\bremove-item\b.*-(?:recurse|r)\b.*(?:c:\\\s*$|c:\\windows|\\\*)",
    r"\brm\s+-rf\s+/\s*$",
    r"\breg\s+delete\s+hklm",
    r"\binvoke-expression\b|\biex\b",
)


def _validate_local_path(path: str) -> tuple[bool, str]:
    raw = str(path or "").strip()
    if not raw:
        return False, "Не указан путь к файлу."
    full = os.path.abspath(os.path.expanduser(raw))
    norm = full.replace("/", "\\").lower() if os.name == "nt" else full.lower()
    for bad in _BLOCKED_PATH_PREFIXES:
        b = bad.replace("/", "\\").lower() if os.name == "nt" else bad.lower()
        if norm == b or norm.startswith(b + ("\\" if os.name == "nt" else "/")):
            return False, f"Запись в системную папку запрещена: {full}"
    return True, full


# ── Word (.docx) ──

def create_docx(
    path: str,
    *,
    title: str = "",
    paragraphs: list = None,
    tables: list = None,
) -> dict:
    """Создать документ Word (.docx) с заголовком, абзацами и таблицами."""
    ok, full = _validate_local_path(path)
    if not ok:
        return {"ok": False, "error": full}
    if not full.lower().endswith(".docx"):
        full += ".docx"
    try:
        import docx
    except ImportError:
        return {"ok": False, "error": "Библиотека python-docx не установлена (pip install python-docx)."}

    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    doc = docx.Document()
    if title:
        doc.add_heading(str(title), level=0)

    for item in (paragraphs or []):
        if isinstance(item, dict):
            text = str(item.get("text") or "")
            kind = str(item.get("type") or "paragraph").lower()
            if kind == "heading":
                lvl = max(1, min(4, int(item.get("level") or 1)))
                doc.add_heading(text, level=lvl)
            elif kind == "bullet":
                doc.add_paragraph(text, style="List Bullet")
            else:
                doc.add_paragraph(text)
        else:
            s = str(item or "")
            if s.startswith("### "):
                doc.add_heading(s[4:].strip(), level=3)
            elif s.startswith("## "):
                doc.add_heading(s[3:].strip(), level=2)
            elif s.startswith("# "):
                doc.add_heading(s[2:].strip(), level=1)
            elif s.startswith("- ") or s.startswith("* "):
                doc.add_paragraph(s[2:].strip(), style="List Bullet")
            else:
                doc.add_paragraph(s)

    for tbl_rows in (tables or []):
        if not tbl_rows or not isinstance(tbl_rows, list):
            continue
        cols = max(len(r) for r in tbl_rows if isinstance(r, (list, tuple)))
        if cols <= 0:
            continue
        t = doc.add_table(rows=len(tbl_rows), cols=cols)
        for r_idx, row in enumerate(tbl_rows):
            for c_idx in range(cols):
                val = str(row[c_idx]) if c_idx < len(row) else ""
                cell = t.cell(r_idx, c_idx)
                cell.text = val
                if r_idx == 0 and cell.paragraphs and cell.paragraphs[0].runs:
                    cell.paragraphs[0].runs[0].bold = True

    doc.save(full)
    return {"ok": True, "path": full, "type": "docx", "paragraphs": len(doc.paragraphs), "tables": len(doc.tables)}


def read_docx(path: str, *, max_chars: int = 20000) -> dict:
    """Прочитать текст и таблицы из существующего Word (.docx)."""
    full = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Файл не найден: {full}"}
    try:
        import docx
    except ImportError:
        return {"ok": False, "error": "Библиотека python-docx не установлена."}

    doc = docx.Document(full)
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    tables_data = []
    for t in doc.tables:
        rows = [[c.text.strip() for c in r.cells] for r in t.rows]
        tables_data.append(rows)
        parts.append("\n".join(" | ".join(r) for r in rows))
    text = "\n\n".join(parts)
    return {
        "ok": True,
        "path": full,
        "text": text[:max_chars],
        "truncated": len(text) > max_chars,
        "paragraphs": len(doc.paragraphs),
        "tables": len(tables_data),
    }


def edit_docx(
    path: str,
    *,
    replace_map: dict = None,
    append_paragraphs: list = None,
    append_table: list = None,
) -> dict:
    """Отредактировать существующий Word (.docx): замены текста, добавление абзацев или таблицы."""
    ok, full = _validate_local_path(path)
    if not ok:
        return {"ok": False, "error": full}
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Файл не найден: {full}"}
    try:
        import docx
    except ImportError:
        return {"ok": False, "error": "Библиотека python-docx не установлена."}

    doc = docx.Document(full)
    replaced = 0
    if isinstance(replace_map, dict) and replace_map:
        for p in doc.paragraphs:
            for old, new in replace_map.items():
                if old and old in p.text:
                    p.text = p.text.replace(str(old), str(new))
                    replaced += 1
        for t in doc.tables:
            for row in t.rows:
                for cell in row.cells:
                    for old, new in replace_map.items():
                        if old and old in cell.text:
                            cell.text = cell.text.replace(str(old), str(new))
                            replaced += 1

    added_p = 0
    for item in (append_paragraphs or []):
        s = str(item or "")
        if s.startswith("## "):
            doc.add_heading(s[3:].strip(), level=2)
        elif s.startswith("- "):
            doc.add_paragraph(s[2:].strip(), style="List Bullet")
        else:
            doc.add_paragraph(s)
        added_p += 1

    added_t = 0
    if append_table and isinstance(append_table, list):
        cols = max((len(r) for r in append_table if isinstance(r, (list, tuple))), default=0)
        if cols > 0:
            t = doc.add_table(rows=len(append_table), cols=cols)
            for r_idx, row in enumerate(append_table):
                for c_idx in range(cols):
                    t.cell(r_idx, c_idx).text = str(row[c_idx]) if c_idx < len(row) else ""
            added_t = 1

    doc.save(full)
    return {"ok": True, "path": full, "replaced": replaced, "added_paragraphs": added_p, "added_tables": added_t}


# ── Excel (.xlsx) ──

def create_xlsx(path: str, *, sheets=None) -> dict:
    """Создать Excel-таблицу (.xlsx). sheets: {'Лист1': [[...], [...]]} или список строк [[...]]."""
    ok, full = _validate_local_path(path)
    if not ok:
        return {"ok": False, "error": full}
    if not full.lower().endswith(".xlsx"):
        full += ".xlsx"
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError:
        return {"ok": False, "error": "Библиотека openpyxl не установлена (pip install openpyxl)."}

    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    wb = openpyxl.Workbook()
    if isinstance(sheets, list):
        sheet_map = {"Лист1": sheets}
    elif isinstance(sheets, dict) and sheets:
        sheet_map = sheets
    else:
        sheet_map = {"Лист1": []}

    first = True
    total_rows = 0
    for sname, rows in sheet_map.items():
        ws = wb.active if first else wb.create_sheet()
        ws.title = str(sname or "Лист1")[:31]
        first = False
        for r_idx, row in enumerate(rows or [], start=1):
            ws.append(list(row) if isinstance(row, (list, tuple)) else [row])
            total_rows += 1
            if r_idx == 1:
                for cell in ws[1]:
                    cell.font = Font(bold=True)
        # Автоширина столбцов
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=8)
            col_letter = col[0].column_letter
            ws.column_dimensions[col_letter].width = min(48, max(10, max_len + 3))

    wb.save(full)
    wb.close()
    return {"ok": True, "path": full, "type": "xlsx", "sheets": list(sheet_map.keys()), "rows": total_rows}


def read_xlsx(path: str, *, sheet: str = "", max_rows: int = 200) -> dict:
    """Прочитать листы и строки из Excel (.xlsx)."""
    full = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Файл не найден: {full}"}
    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "Библиотека openpyxl не установлена (pip install openpyxl)."}

    wb = openpyxl.load_workbook(full, data_only=False)
    try:
        sheet_names = list(wb.sheetnames)
        ws = wb[sheet] if (sheet and sheet in wb.sheetnames) else wb.active
        rows = []
        for idx, row in enumerate(ws.iter_rows(values_only=True)):
            if idx >= max_rows:
                break
            rows.append([("" if v is None else v) for v in row])
        return {
            "ok": True,
            "path": full,
            "sheets": sheet_names,
            "active_sheet": ws.title,
            "rows": rows,
            "row_count": len(rows),
        }
    finally:
        wb.close()


def edit_xlsx(
    path: str,
    *,
    sheet: str = "",
    set_cells: dict = None,
    append_rows: list = None,
) -> dict:
    """Отредактировать Excel (.xlsx): обновить ячейки (включая формулы) и/или дописать строки."""
    ok, full = _validate_local_path(path)
    if not ok:
        return {"ok": False, "error": full}
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Файл не найден: {full}"}
    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "Библиотека openpyxl не установлена (pip install openpyxl)."}

    wb = openpyxl.load_workbook(full)
    try:
        if sheet:
            ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(title=str(sheet)[:31])
        else:
            ws = wb.active
        updated = 0
        if isinstance(set_cells, dict):
            for coord, val in set_cells.items():
                ws[str(coord).upper().strip()] = val
                updated += 1
        appended = 0
        for row in (append_rows or []):
            ws.append(list(row) if isinstance(row, (list, tuple)) else [row])
            appended += 1
        wb.save(full)
        return {"ok": True, "path": full, "sheet": ws.title, "updated_cells": updated, "appended_rows": appended}
    finally:
        wb.close()


# ── Любые локальные текстовые файлы и PowerShell ──

def read_local_file(path: str, *, max_chars: int = 20000) -> dict:
    """Универсальное чтение файла на ПК (.docx, .xlsx, .ps1, .txt, .md, .csv, .json, код)."""
    full = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not os.path.isfile(full):
        return {"ok": False, "error": f"Файл не найден: {full}"}
    ext = os.path.splitext(full)[1].lower()
    if ext == ".docx":
        return read_docx(full, max_chars=max_chars)
    if ext == ".xlsx":
        return read_xlsx(full)
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        return {"ok": True, "path": full, "text": txt[:max_chars], "truncated": len(txt) > max_chars}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def write_local_file(
    path: str,
    content: str = "",
    *,
    mode: str = "write",
    replace_old: str = "",
    replace_new: str = "",
) -> dict:
    """Создать, дописать или точечно отредактировать локальный файл (.txt, .md, .ps1, .py, .csv, .json и т.д.)."""
    ok, full = _validate_local_path(path)
    if not ok:
        return {"ok": False, "error": full}
    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    m = str(mode or "write").strip().lower()

    if m == "replace":
        if not os.path.isfile(full):
            return {"ok": False, "error": f"Файл для правки не найден: {full}"}
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            cur = f.read()
        if not replace_old or replace_old not in cur:
            return {"ok": False, "error": "Искомый фрагмент для замены не найден в файле."}
        updated = cur.replace(replace_old, str(replace_new or ""), 1)
        with open(full, "w", encoding="utf-8") as f:
            f.write(updated)
        return {"ok": True, "path": full, "mode": "replace", "bytes": len(updated.encode("utf-8"))}

    if m == "append":
        with open(full, "a", encoding="utf-8") as f:
            f.write(str(content or ""))
        return {"ok": True, "path": full, "mode": "append"}

    encoding = "utf-8-sig" if full.lower().endswith(".ps1") else "utf-8"
    with open(full, "w", encoding=encoding) as f:
        f.write(str(content or ""))
    return {"ok": True, "path": full, "mode": "write", "bytes": len(str(content or "").encode(encoding))}


def is_dangerous_powershell(script: str) -> str:
    low = str(script or "").strip().lower()
    for pat in _DANGEROUS_PS_PATTERNS:
        if re.search(pat, low):
            return f"Команда заблокирована политикой безопасности Mike (правило: {pat})."
    return ""


def run_powershell(
    script: str,
    *,
    timeout: int = 20,
    explicit_consent: bool = False,
    cwd: str = None,
) -> dict:
    """Безопасно выполнить PowerShell-команду на Windows (требует explicit_consent=True)."""
    code = str(script or "").strip()
    if not code:
        return {"ok": False, "error": "Пустая команда PowerShell."}
    if not explicit_consent:
        return {"ok": False, "error": "Для выполнения PowerShell требуется явное подтверждение пользователя."}
    danger = is_dangerous_powershell(code)
    if danger:
        return {"ok": False, "error": danger, "blocked": True}

    exe = "powershell" if sys.platform == "win32" else "pwsh"
    try:
        proc = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", code],
            cwd=cwd or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, min(120, int(timeout or 20))), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:12000],
            "stderr": (proc.stderr or "").strip()[:4000],
        }
    except FileNotFoundError:
        return {"ok": False, "error": f"Исполняемый файл {exe} не найден в системе."}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"PowerShell превысил таймаут ({timeout} сек)."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
