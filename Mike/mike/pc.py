"""Компьютер: поиск файлов, тяжёлые программы, место на дисках, зависшие окна. Всё без ИИ."""
import ctypes
import os
import re
import time

HOME = os.path.expanduser("~")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin", "cache", ".cache",
             "site-packages", "dist", "build", ".idea", ".vscode", "models", "voices"}
MAX_DEPTH = 6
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
        if path and os.path.isdir(path):
            return path
    except Exception:
        pass
    path = os.path.join(HOME, sub)
    return path if os.path.isdir(path) else None


def search_roots() -> list:
    roots = [known_folder(n) for n in ("рабочий стол", "документы", "загрузки", "изображения", "видео", "музыка")]
    out = []
    for r in roots:
        if r and os.path.isdir(r) and not any(os.path.normcase(r).startswith(os.path.normcase(o) + os.sep) for o in out):
            out = [o for o in out if not os.path.normcase(o).startswith(os.path.normcase(r) + os.sep)] + [r]
    return out


def _stems(q: str) -> list:
    words = [w for w in re.findall(r"[\wё]+", q.lower().replace("ё", "е")) if len(w) > 1 and w not in STOP]
    return [w[:max(3, len(w) - 2)] if len(w) > 4 else w for w in words]   # «договора» найдёт «Договор»


def find_files(query: str, limit: int = 8, budget: float = 4.0) -> list:
    """Файлы и папки, в имени которых есть все слова запроса (с учётом окончаний). Свежие — первыми."""
    stems = _stems(query)
    if not stems:
        return []
    hits, t0, seen = [], time.time(), 0
    for root in search_roots():
        base = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count(os.sep) - base >= MAX_DEPTH:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for name in dirnames + filenames:
                low = name.lower().replace("ё", "е")
                if all(s in low for s in stems):
                    path = os.path.join(dirpath, name)
                    try:
                        hits.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
            seen += 1
            if time.time() - t0 > budget:
                break
        if time.time() - t0 > budget:
            break
    hits.sort(reverse=True)
    return [p for _, p in hits[:limit]]


def latest_download():
    d = known_folder("загрузки")
    if not d:
        return None
    files = [os.path.join(d, f) for f in os.listdir(d)
             if not f.endswith((".crdownload", ".part", ".tmp")) and os.path.isfile(os.path.join(d, f))]
    return max(files, key=os.path.getmtime) if files else None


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
    """Окна, которые Windows считает зависшими (не отвечают)."""
    import desktop
    u32 = ctypes.windll.user32
    return [w for w in desktop.windows() if u32.IsHungAppWindow(w["hwnd"])]


def kill(pid: int) -> bool:
    import psutil
    try:
        psutil.Process(pid).kill()
        return True
    except Exception:
        return False
