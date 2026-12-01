"""Ключи и токены Mike — в зашифрованном виде (Windows DPAPI).

Расшифровать может только ваша учётная запись Windows на этом компьютере: копия файла из OneDrive,
с другого ПК или под другим пользователем бесполезна. Старые открытые файлы (*.txt) при первом чтении
шифруются в *.secret, а открытый файл удаляется.
"""
import base64
import ctypes
import ctypes.wintypes as wt
import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "dpapi:"
_ENTROPY = b"Mike voice assistant"
_NAME = re.compile(r"[A-Za-z0-9_-]{1,80}")


def _safe_name(name: str) -> str:
    name = str(name or "")
    if not _NAME.fullmatch(name):
        raise ValueError("Недопустимое имя секрета.")
    return name



class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    b = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    b._buf = buf    # не даём буферу исчезнуть раньше времени
    return b


def _take(out: _Blob) -> bytes:
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect(text: str) -> str:
    if not text:
        return ""
    out = _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(ctypes.byref(_blob(text.encode("utf-8"))), "Mike", ctypes.byref(_blob(_ENTROPY)),
                                                None, None, 0x1, ctypes.byref(out))   # 0x1 — без окон Windows
    if not ok:
        raise OSError("не получилось зашифровать")
    return PREFIX + base64.b64encode(_take(out)).decode("ascii")


def unprotect(value: str) -> str:
    """Расшифровать. Значение без префикса dpapi: — старое открытое, отдаём как есть."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value or ""
    out = _Blob()
    data = base64.b64decode(value[len(PREFIX):])
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(_ENTROPY)),
                                                    None, None, 0x1, ctypes.byref(out)):
        return ""      # чужой пользователь или другой ПК
    return _take(out).decode("utf-8")


def read(name: str) -> str:
    """Ключ из name.secret; если есть старый открытый name.txt — переносим в зашифрованный и удаляем."""
    name = _safe_name(name)
    enc, plain = os.path.join(HERE, name + ".secret"), os.path.join(HERE, name + ".txt")
    if os.path.exists(plain):
        try:
            with open(plain, encoding="utf-8") as f:
                value = f.read().strip()
            if value:
                try:
                    write(name, value)
                except (OSError, ValueError, AttributeError, ctypes.ArgumentError):
                    return value  # Не терять доступ к старому ключу, если DPAPI временно недоступен.
                if read_encrypted(enc) == value:
                    os.remove(plain)
            return value
        except (OSError, UnicodeError):
            pass
    return read_encrypted(enc)


def read_encrypted(path: str) -> str:
    try:
        with open(path, encoding="ascii") as f:
            return unprotect(f.read().strip())
    except (OSError, ValueError, AttributeError, ctypes.ArgumentError):
        return ""


def write(name: str, value: str):
    name = _safe_name(name)
    path = os.path.join(HERE, name + ".secret")
    if not value:
        if os.path.exists(path):
            os.remove(path)
        return
    # Protect before creating a destination file: DPAPI failure must not leave
    # an empty or partially written .secret file beside the legacy plaintext.
    protected = protect(value)
    fd, temporary = tempfile.mkstemp(prefix=f".{name}-", suffix=".tmp", dir=HERE)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as file:
            file.write(protected)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        temporary = ""
    finally:
        if temporary and os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def exists(name: str) -> bool:
    name = _safe_name(name)
    return any(os.path.exists(os.path.join(HERE, name + ext)) for ext in (".secret", ".txt"))
