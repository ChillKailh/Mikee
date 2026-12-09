"""Модульная обработка вложений и документов (PDF, DOCX, XLSX, CSV, текст/код, архивы, изображения)."""
import base64
import csv
import io
import os
import xml.etree.ElementTree as ET
import zipfile

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TEXT_PREVIEW = 12000

TEXT_EXTS = {
    ".txt", ".md", ".py", ".pyw", ".js", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".html", ".htm", ".css", ".scss", ".sql", ".ps1", ".bat", ".cmd",
    ".sh", ".c", ".cpp", ".cc", ".h", ".hpp", ".rs", ".go", ".java", ".xml", ".log", ".env.example",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def _read_text_bounded(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    with open(path, "rb") as f:
        raw = f.read(min(MAX_FILE_BYTES, limit * 4))
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(enc)[:limit]
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")[:limit]


def _extract_pdf(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    import pypdf

    reader = pypdf.PdfReader(path)
    parts = []
    total = 0
    for idx, page in enumerate(reader.pages[:30], 1):
        txt = (page.extract_text() or "").strip()
        if txt:
            chunk = f"[Страница {idx}]\n{txt}"
            parts.append(chunk)
            total += len(chunk)
            if total >= limit:
                break
    return "\n\n".join(parts)[:limit]


def _extract_docx(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    import docx

    doc = docx.Document(path)
    parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
    return "\n".join(parts)[:limit]


def _extract_xlsx(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    try:
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        lines = []
        for sheet in wb.sheetnames[:5]:
            ws = wb[sheet]
            lines.append(f"[Лист: {sheet}]")
            for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if row_idx >= 50:
                    break
                vals = ["" if v is None else str(v) for v in row]
                if any(vals):
                    lines.append(" | ".join(vals))
        wb.close()
        return "\n".join(lines)[:limit]
    except ImportError:
        # Встроенный безопасный разбор XLSX (ZIP + XML) без тяжёлых зависимостей
        with zipfile.ZipFile(path, "r") as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if (t.tag.endswith("}t") or t.tag == "t")))
            sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            lines = []
            for sname in sheets[:5]:
                lines.append(f"[{os.path.basename(sname)}]")
                root = ET.fromstring(zf.read(sname))
                for r_idx, row in enumerate(n for n in root.iter() if n.tag.endswith("}row") or n.tag == "row"):
                    if r_idx >= 50:
                        break
                    cells = []
                    for c in row:
                        ctype = c.attrib.get("t", "")
                        val = ""
                        for child in c:
                            if child.tag.endswith("}v") or child.tag == "v":
                                val = child.text or ""
                                if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                    val = shared[int(val)]
                            elif child.tag.endswith("}is") or child.tag == "is":
                                val = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                        cells.append(val)
                    if any(cells):
                        lines.append(" | ".join(cells))
            return "\n".join(lines)[:limit]


def _extract_csv(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    txt = _read_text_bounded(path, limit=limit * 2)
    reader = csv.reader(io.StringIO(txt))
    lines = []
    for idx, row in enumerate(reader):
        if idx >= 80:
            break
        lines.append(" | ".join(row))
    return "\n".join(lines)[:limit]


def _extract_zip(path: str, limit: int = MAX_TEXT_PREVIEW) -> str:
    with zipfile.ZipFile(path, "r") as zf:
        infos = zf.infolist()[:150]
        lines = [f"{info.filename} ({info.file_size} Б)" for info in infos]
        if len(zf.infolist()) > 150:
            lines.append(f"... всего файлов: {len(zf.infolist())}")
        return "\n".join(lines)[:limit]


def _inspect_image(path: str, size_bytes: int) -> dict:
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    width = height = None
    try:
        from PIL import Image

        with Image.open(path) as im:
            width, height = im.size
    except Exception:
        pass
    data_url = ""
    if size_bytes <= 4 * 1024 * 1024:
        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        data_url = f"data:{mime};base64,{b64}"
    dims = f"{width}x{height}" if width and height else "размер не определён"
    return {
        "kind": "image",
        "preview_text": f"[Изображение {os.path.basename(path)}, {dims}, {size_bytes} Б]",
        "data_url": data_url,
        "width": width,
        "height": height,
    }


def inspect_attachment(path: str) -> dict:
    """Разобрать локальный файл вложения и вернуть безопасное описание и превью."""
    abspath = os.path.abspath(str(path or ""))
    name = os.path.basename(abspath)
    ext = os.path.splitext(name)[1].lower()
    if not abspath or not os.path.isfile(abspath):
        return {"ok": False, "name": name, "path": abspath, "ext": ext, "kind": "missing", "error": "Файл не найден."}
    size_bytes = os.path.getsize(abspath)
    if size_bytes > MAX_FILE_BYTES:
        return {
            "ok": False, "name": name, "path": abspath, "ext": ext, "kind": "oversized",
            "size_bytes": size_bytes, "error": f"Файл превышает лимит {MAX_FILE_BYTES // (1024 * 1024)} МБ.",
        }
    try:
        if ext in IMAGE_EXTS:
            info = _inspect_image(abspath, size_bytes)
            return {"ok": True, "name": name, "path": abspath, "ext": ext, "size_bytes": size_bytes, **info}
        if ext == ".pdf":
            preview = _extract_pdf(abspath)
            kind = "pdf"
        elif ext == ".docx":
            preview = _extract_docx(abspath)
            kind = "docx"
        elif ext == ".xlsx":
            preview = _extract_xlsx(abspath)
            kind = "xlsx"
        elif ext == ".csv":
            preview = _extract_csv(abspath)
            kind = "csv"
        elif ext == ".zip":
            preview = _extract_zip(abspath)
            kind = "archive"
        elif ext in TEXT_EXTS or ext == "":
            preview = _read_text_bounded(abspath)
            kind = "text"
        else:
            return {
                "ok": False, "name": name, "path": abspath, "ext": ext,
                "kind": "unsupported", "size_bytes": size_bytes,
                "error": f"Формат {ext} пока не поддерживается для автоматического разбора.",
            }
        return {
            "ok": True, "name": name, "path": abspath, "ext": ext,
            "kind": kind, "size_bytes": size_bytes, "preview_text": preview, "data_url": "",
        }
    except Exception as exc:
        return {
            "ok": False, "name": name, "path": abspath, "ext": ext,
            "kind": "error", "size_bytes": size_bytes, "error": f"{type(exc).__name__}: {str(exc)[:200]}",
        }


def inspect_clipboard_image(data_url_or_b64: str, *, save_dir: str = None, filename: str = "clipboard.png") -> dict:
    """Сохранить и подготовить изображение из буфера обмена (data URL или base64)."""
    raw_str = str(data_url_or_b64 or "").strip()
    if not raw_str:
        return {"ok": False, "error": "Пустое изображение из буфера обмена."}
    mime = "image/png"
    b64 = raw_str
    if raw_str.startswith("data:") and "," in raw_str:
        header, b64 = raw_str.split(",", 1)
        if "image/jpeg" in header:
            mime = "image/jpeg"
        elif "image/webp" in header:
            mime = "image/webp"
    try:
        blob = base64.b64decode(b64, validate=True)
    except Exception:
        return {"ok": False, "error": "Некорректные данные изображения."}
    if len(blob) > 10 * 1024 * 1024:
        return {"ok": False, "error": "Изображение из буфера превышает 10 МБ."}
    ext = ".jpg" if mime == "image/jpeg" else (".webp" if mime == "image/webp" else ".png")
    safe_name = os.path.splitext(os.path.basename(filename or "clipboard"))[0] + ext
    out_path = ""
    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        out_path = os.path.join(save_dir, safe_name)
        with open(out_path, "wb") as f:
            f.write(blob)
    return {
        "ok": True,
        "name": safe_name,
        "path": out_path,
        "ext": ext,
        "kind": "image",
        "size_bytes": len(blob),
        "preview_text": f"[Изображение из буфера {safe_name}, {len(blob)} Б]",
        "data_url": f"data:{mime};base64,{base64.b64encode(blob).decode('ascii')}",
    }
