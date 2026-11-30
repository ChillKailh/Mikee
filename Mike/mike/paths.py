"""Где Mike хранит файлы.

• Данные (эксперты, исследования, лекции, заметки) — в настоящей папке Windows «Документы» (у вас она может быть
  в OneDrive, например OneDrive\\Dokumente), а не всегда в C:\\Users\\<имя>\\Documents. Подпапка — «Mike»; если там
  лежит сам проект Mike (код), то «Mike данные», чтобы личные файлы не смешивались с кодом и не попали в git.
  Свою папку можно задать в config.DOCS_DIR.
• Журнал mike.log — в %LOCALAPPDATA%\\Mike: он не синхронизируется с облаком.
"""
import json
import os
import shutil

import config
import pc

HOME = os.path.expanduser("~")
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY_ROOT = os.path.dirname(PROJECT_ROOT)
BUNDLED_DATA_DIR = os.path.join(REPOSITORY_ROOT, "Mike данные")
OLD_DOCS_MIKE = os.path.join(HOME, "Documents", "Mike")   # где Mike хранил файлы раньше


def _is_link_or_junction(path: str) -> bool:
    """Не проходить через symlink и Windows junction при переносе пользовательских данных."""
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _has_link_component(path: str) -> bool:
    """Check existing path components for symlinks/junctions, including ancestors."""
    absolute = os.path.abspath(path)
    drive, tail = os.path.splitdrive(absolute)
    current = drive + os.sep
    for part in tail.strip(os.sep).split(os.sep):
        if not part:
            continue
        current = os.path.join(current, part)
        if os.path.lexists(current) and _is_link_or_junction(current):
            return True
    return False


def _safe_destination(root: str, relative: str):
    """Создать безопасный путь внутри папки данных, не проходя через link/junction."""
    root = os.path.abspath(root)
    if _has_link_component(root):
        return None
    os.makedirs(root, exist_ok=True)
    parts = os.path.normpath(relative).split(os.sep)
    if not parts or any(part in ("", ".", "..") for part in parts) or os.path.isabs(relative):
        return None
    current = root
    for part in parts[:-1]:
        current = os.path.join(current, part)
        if os.path.lexists(current) and _is_link_or_junction(current):
            return None
        os.makedirs(current, exist_ok=True)
    target = os.path.join(current, parts[-1])
    if os.path.lexists(target) and _is_link_or_junction(target):
        return None
    return target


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
    if _same(new, old) or not os.path.isdir(old) or _has_link_component(old):
        return 0
    stamp = stamp or os.path.join(local_dir(), "documents_copied.txt")
    try:
        with open(stamp, encoding="utf-8") as f:
            if _same(f.readline().strip(), new):
                return 0                      # в эту папку уже копировали
    except (OSError, UnicodeError):
        pass
    copied = 0
    for root, dirs, files in os.walk(old, followlinks=False):
        dirs[:] = [name for name in dirs if not _is_link_or_junction(os.path.join(root, name))]
        for f in files:
            src = os.path.join(root, f)
            dst = _safe_destination(new, os.path.join(os.path.relpath(root, old), f))
            if dst and not os.path.exists(dst) and not _is_link_or_junction(src):
                shutil.copy2(src, dst)
                copied += 1
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(f"{new}\nСкопировано {copied} файлов из {old}. Старую папку можно удалить вручную.\n")
    print(f"[папки] скопировал {copied} файлов из {old} в {new} (старая папка не тронута)")
    return copied



def _merge_bundled_experts(source: str, destination: str) -> bool:
    """Добавить новые стартовые записи экспертов, сохраняя существующий пользовательский реестр."""
    try:
        with open(source, encoding="utf-8") as f:
            bundled = json.load(f)
        with open(destination, encoding="utf-8") as f:
            current = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"не удалось прочитать реестр экспертов: {exc}") from exc
    if not isinstance(bundled, list) or not isinstance(current, list):
        raise ValueError("реестр экспертов должен содержать JSON-список")

    known = set()
    for item in current:
        if isinstance(item, dict):
            for key in ("id", "slug"):
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    known.add(value.strip())

    additions = []
    for item in bundled:
        if not isinstance(item, dict):
            continue
        if not all(isinstance(item.get(key), str) and item[key].strip()
                   for key in ("id", "slug", "topic")):
            continue
        identifiers = {item["id"].strip(), item["slug"].strip()}
        if identifiers & known:
            continue
        additions.append(item)
        known.update(identifiers)

    if not additions:
        return False

    current.extend(additions)
    tmp = destination + f".{os.getpid()}.seed.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(current, f, ensure_ascii=False, indent=1)
        os.replace(tmp, destination)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
    return True


def seed_bundled_data(new: str = None, source: str = None, stamp: str = None) -> int:
    """Импортировать стартовые данные из комплекта проекта, не перезаписывая данные пользователя.

    Копируются файлы внутри обычных подпапок «Mike данные»; скрытые служебные каталоги
    (включая .mike-ai) и файлы из корня пакета не переносятся. Метка в %LOCALAPPDATA%
    делает импорт однократным для каждого целевого каталога. При сбое метка не создаётся,
    поэтому следующий запуск повторит попытку и скопирует только недостающие файлы.
    """
    new = os.path.abspath(new or docs_mike())
    source = os.path.abspath(source or BUNDLED_DATA_DIR)
    if _is_link_or_junction(new) or _is_link_or_junction(source):
        return 0
    if not os.path.isdir(source) or _same(new, source):
        return 0
    try:
        if os.path.commonpath((new, source)) == source:
            return 0  # нельзя импортировать папку внутрь самой себя
    except ValueError:
        pass

    stamp = stamp or os.path.join(local_dir(), "bundled_data_seeded.txt")
    try:
        with open(stamp, encoding="utf-8") as f:
            if _same(f.readline().strip(), new):
                return 0
    except (OSError, UnicodeError):
        pass

    copied = 0
    for root, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = [name for name in dirs if not name.startswith(".") and name != "__pycache__" and
                    not _is_link_or_junction(os.path.join(root, name))]
        if _same(root, source):
            continue  # корневые README и служебные файлы описывают пакет, а не пользовательские данные
        for name in files:
            if name.startswith(".") or name.lower().endswith((".secret", ".key", ".pem")):
                continue
            src = os.path.join(root, name)
            if _is_link_or_junction(src):
                continue
            rel = os.path.relpath(src, source)
            dst = os.path.join(new, rel)
            if os.path.exists(dst):
                experts_index = os.path.normcase(os.path.normpath(
                    os.path.join("Эксперты", "experts.json")))
                safe_dst = _safe_destination(new, rel)
                if (safe_dst and os.path.normcase(os.path.normpath(rel)) == experts_index):
                    copied += int(_merge_bundled_experts(src, safe_dst))
                continue
            dst = _safe_destination(new, rel)
            if dst:
                shutil.copy2(src, dst)
                copied += 1

    stamp_dir = os.path.dirname(stamp)
    if stamp_dir:
        os.makedirs(stamp_dir, exist_ok=True)
    tmp = stamp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new + "\n")
        f.write(f"Импортировано файлов: {copied}\n")
    os.replace(tmp, stamp)
    return copied
