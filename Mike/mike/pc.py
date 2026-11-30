"""Компьютер: поиск файлов, тяжёлые программы, место на дисках, зависшие окна. Всё без ИИ."""
import ctypes
import math
import os
import re
import time

HOME = os.path.expanduser("~")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin", "cache", ".cache",
             "site-packages", "dist", "build", ".idea", ".vscode", "models", "voices"}
MAX_DEPTH = 6

PROTECTED_PROCESSES = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe", "wininit.exe",
    "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe",
    "explorer.exe", "fontdrvhost.exe",
}


def _is_link_or_junction(path: str) -> bool:
    """Не обходить ссылки и junctions из пользовательских каталогов."""
    try:
        if os.path.islink(path):
            return True
        isjunction = getattr(os.path, "isjunction", None)
        return bool(isjunction and isjunction(path))
    except OSError:
        return True

def _has_link_component(path: str) -> bool:
    """Отклонить путь, если любой компонент от корня до цели является ссылкой/junction."""
    try:
        absolute = os.path.abspath(os.path.normpath(os.fspath(path)))
        drive, tail = os.path.splitdrive(absolute)
        current = drive + os.sep if drive else os.path.abspath(os.sep)
        for part in tail.strip("\\/").split(os.sep):
            if not part:
                continue
            current = os.path.join(current, part)
            if _is_link_or_junction(current):
                return True
        return _is_link_or_junction(current)
    except (OSError, TypeError, ValueError):
        return True


STOP = {"файл", "файлы", "папку", "папка", "про", "под", "для", "из", "на", "по", "с", "со", "в", "во", "и", "названием"}
FOLDER_NAMES = {
    "загрузки": "Downloads", "скачанное": "Downloads", "закачки": "Downloads",
    "документы": "Documents", "рабочий стол": "Desktop", "рабочем столе": "Desktop",
    "изображения": "Pictures", "картинки": "Pictures", "фото": "Pictures", "фотографии": "Pictures",
    "видео": "Videos", "музыка": "Music", "музыку": "Music",
}


def known_folder(name: str):
    """Путь к «Загрузкам», «Документам»… — с учётом переноса в OneDrive (Dokumente, Desktop в OneDrive)."""
    sub = FOLDER_NAMES.get(name.strip().lower())
    if not sub:
        return None
    guid = {"Downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
            "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
            "Videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}", "Music": "{4BD8D571-6D19-48D3-BE97-422220080E43}"}[sub]
    try:
        buf = ctypes.c_wchar_p()
        g = (ctypes.c_byte * 16)()
        ctypes.oledll.ole32.CLSIDFromString(guid, ctypes.byref(g))
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(buf))
        path = buf.value
        ctypes.windll.ole32.CoTaskMemFree(buf)
        if path and os.path.isdir(path) and not _has_link_component(path):
            return path
    except Exception:
        pass
    path = os.path.join(HOME, sub)
    return path if os.path.isdir(path) and not _has_link_component(path) else None


def search_roots() -> list:
    roots = [known_folder(n) for n in ("рабочий стол", "документы", "загрузки", "изображения", "видео", "музыка")]
    out = []
    for r in roots:
        if r and os.path.isdir(r) and not _has_link_component(r) and not any(os.path.normcase(r).startswith(os.path.normcase(o) + os.sep) for o in out):
            out = [o for o in out if not os.path.normcase(o).startswith(os.path.normcase(r) + os.sep)] + [r]
    return out


def _stems(q: str) -> list:
    words = [w for w in re.findall(r"[\wё]+", q.lower().replace("ё", "е")) if len(w) > 1 and w not in STOP]
    return [w[:max(3, len(w) - 2)] if len(w) > 4 else w for w in words]   # «договора» найдёт «Договор»


def find_files(query: str, limit: int = 8, budget: float = 4.0) -> list:
    """Найти имена в известных пользовательских папках, не заходя в ссылки и junctions."""
    if not isinstance(query, str) or not query.strip():
        return []
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return []
    limit = min(limit, 50)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        return []
    if budget <= 0:
        return []
    try:
        budget = float(budget)
    except (OverflowError, TypeError, ValueError):
        return []
    if not math.isfinite(budget):
        return []
    budget = min(budget, 30.0)
    stems = _stems(query)
    if not stems:
        return []
    hits, t0 = [], time.monotonic()
    for root in search_roots():
        if not os.path.isdir(root) or _has_link_component(root):
            continue
        base = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            if dirpath.count(os.sep) - base >= MAX_DEPTH:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames
                           if d.lower() not in SKIP_DIRS and not d.startswith(".")
                           and not _is_link_or_junction(os.path.join(dirpath, d))]
            for name in dirnames + filenames:
                path = os.path.join(dirpath, name)
                if _is_link_or_junction(path):
                    continue
                low = name.lower().replace("ё", "е")
                if all(stem in low for stem in stems):
                    try:
                        hits.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
            if time.monotonic() - t0 > budget:
                break
        if time.monotonic() - t0 > budget:
            break
    hits.sort(reverse=True)
    return [path for _, path in hits[:limit]]


def latest_download():
    d = known_folder("загрузки")
    if not d or _has_link_component(d):
        return None
    try:
        names = os.listdir(d)
    except OSError:
        return None
    files = []
    for name in names:
        path = os.path.join(d, name)
        if name.casefold().endswith((".crdownload", ".part", ".tmp")) or _is_link_or_junction(path):
            continue
        try:
            if os.path.isfile(path):
                files.append(path)
        except OSError:
            continue
    try:
        return max(files, key=os.path.getmtime) if files else None
    except OSError:
        return None




# ---------- нагрузка ----------
def top_processes(n: int = 5) -> list:
    """[(имя, процессор %, память МБ)] — по программам (вкладки браузера складываются в одну строку)."""
    import psutil
    procs = list(psutil.process_iter(["name", "memory_info"]))
    for p in procs:
        try:
            p.cpu_percent(None)
        except Exception:
            pass
    time.sleep(0.7)
    agg = {}
    cores = psutil.cpu_count() or 1
    for p in procs:
        try:
            name = (p.info["name"] or "?").replace(".exe", "")
            if name.lower() in ("system idle process", "idle"):
                continue
            cpu = p.cpu_percent(None) / cores
            mem = (p.info["memory_info"].rss if p.info["memory_info"] else 0) / 2**20
        except Exception:
            continue
        a = agg.setdefault(name, [0.0, 0.0])
        a[0] += cpu
        a[1] += mem
    rows = sorted(agg.items(), key=lambda kv: (kv[1][0] * 40 + kv[1][1] / 10), reverse=True)[:n]
    return [(k, round(v[0]), round(v[1])) for k, v in rows]


def disks() -> list:
    """[(диск, свободно ГБ, всего ГБ)]."""
    import psutil
    out = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        out.append((part.mountpoint.rstrip("\\:"), round(u.free / 2**30), round(u.total / 2**30)))
    return out


def hung_windows() -> list:
    """Зависшие окна с отпечатком процесса, чтобы безопасно проверить его перед завершением."""
    import desktop
    import psutil
    u32 = ctypes.windll.user32
    out = []
    for window in desktop.windows():
        try:
            if not u32.IsHungAppWindow(window["hwnd"]):
                continue
            process = psutil.Process(window["pid"])
            name = (process.name() or "").casefold()
            if name in PROTECTED_PROCESSES:
                continue
            exe = process.exe()
            reported_exe = str(window.get("exe") or "")
            if not exe or not reported_exe:
                continue
            if os.path.normcase(os.path.abspath(exe)) != os.path.normcase(os.path.abspath(reported_exe)):
                continue  # HWND мог успеть закрыться, а Windows — повторно выдать его PID
            item = dict(window)
            item["exe"] = exe
            item["_create_time"] = process.create_time()
            out.append(item)
        except (psutil.Error, OSError, KeyError, TypeError, ValueError):
            continue
    return out


def kill(pid: int, expected_exe: str = "", expected_create_time=None) -> bool:
    """Завершить только тот же процесс, который пользователь видел в списке зависших."""
    import psutil
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if not isinstance(expected_exe, str) or not expected_exe or expected_create_time is None:
        return False
    try:
        process = psutil.Process(pid)
        name = (process.name() or "").casefold()
        if name in PROTECTED_PROCESSES:
            return False
        actual_exe = process.exe()
        if not actual_exe:
            return False
        if expected_exe and os.path.normcase(os.path.abspath(actual_exe)) != os.path.normcase(
                os.path.abspath(expected_exe)):
            return False
        if expected_create_time is not None:
            current_create_time = process.create_time()
            if (isinstance(expected_create_time, bool)
                    or not isinstance(expected_create_time, (int, float))
                    or not math.isfinite(expected_create_time)
                    or abs(current_create_time - expected_create_time) > 0.01):
                return False
        process.kill()
        return True
    except (psutil.Error, OSError, TypeError, ValueError, OverflowError):
        return False
