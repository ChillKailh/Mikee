"""Где Mike хранит файлы.

• Данные (эксперты, исследования, лекции, заметки) — в настоящей папке Windows «Документы» (у вас она может быть
  в OneDrive, например OneDrive\\Dokumente), а не всегда в C:\\Users\\<имя>\\Documents. Подпапка — «Mike»; если там
  лежит сам проект Mike (код), то «Mike данные», чтобы личные файлы не смешивались с кодом и не попали в git.
  Свою папку можно задать в config.DOCS_DIR.
• Журнал mike.log — в %LOCALAPPDATA%\\Mike: он не синхронизируется с облаком.
"""
import os
import shutil

import config
import pc

HOME = os.path.expanduser("~")
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_DOCS_MIKE = os.path.join(HOME, "Documents", "Mike")   # где Mike хранил файлы раньше


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def local_dir() -> str:
    """%LOCALAPPDATA%\\Mike — локальные служебные файлы, без синхронизации с OneDrive."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
    path = os.path.join(base, "Mike")
    os.makedirs(path, exist_ok=True)
    return path


def log_path() -> str:
    """Журнал mike.log: config.LOG_DIR или %LOCALAPPDATA%\\Mike."""
    return os.path.join(config.LOG_DIR or local_dir(), "mike.log")


def documents() -> str:
    return pc.known_folder("документы") or os.path.join(HOME, "Documents")


def docs_mike() -> str:
    """Папка данных Mike. Старые файлы туда копирует migrate_old_docs() при запуске Mike."""
    if getattr(config, "DOCS_DIR", ""):
        return config.DOCS_DIR
    path = os.path.join(documents(), "Mike")
    if _same(path, PROJECT_ROOT):        # в «Документы\Mike» лежит сам проект — данные рядом, а не внутри кода
        path = os.path.join(documents(), "Mike данные")
    return path


def migrate_old_docs(new: str, old: str = OLD_DOCS_MIKE, stamp: str = None) -> int:
    """Один раз скопировать старую папку «Documents/Mike» в папку данных. Уже существующие файлы
    не перезаписываются, старая папка остаётся как есть. Возвращает число скопированных файлов."""
    if _same(new, old) or not os.path.isdir(old):
        return 0
    stamp = stamp or os.path.join(local_dir(), "documents_copied.txt")
    try:
        with open(stamp, encoding="utf-8") as f:
            if _same(f.readline().strip(), new):
                return 0                      # в эту папку уже копировали
    except OSError:
        pass
    copied = 0
    for root, _dirs, files in os.walk(old):
        dst_root = os.path.join(new, os.path.relpath(root, old))
        os.makedirs(dst_root, exist_ok=True)
        for f in files:
            dst = os.path.join(dst_root, f)
            if not os.path.exists(dst):
                shutil.copy2(os.path.join(root, f), dst)
                copied += 1
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(f"{new}\nСкопировано {copied} файлов из {old}. Старую папку можно удалить вручную.\n")
    print(f"[папки] скопировал {copied} файлов из {old} в {new} (старая папка не тронута)")
    return copied
