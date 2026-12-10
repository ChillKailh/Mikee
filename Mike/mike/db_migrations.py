"""Безопасные версионируемые миграции SQLite с проверкой целостности, бэкапом и откатом (ЧАСТЬ 18.2, UPDATE-001)."""
import os
import shutil
import sqlite3
import time


def check_integrity(db_path: str) -> dict:
    """Проверить PRAGMA integrity_check и PRAGMA user_version для существующего файла SQLite."""
    abs_path = os.path.abspath(db_path)
    if not os.path.isfile(abs_path):
        return {"exists": False, "ok": False, "version": 0, "detail": "файл БД не найден"}
    conn = sqlite3.connect(abs_path, timeout=10.0)
    try:
        ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
        row = conn.execute("PRAGMA integrity_check").fetchone()
        res_text = str(row[0] if row else "")
        ok = res_text.lower() == "ok"
        return {"exists": True, "ok": ok, "version": ver, "detail": res_text}
    except Exception as exc:
        return {"exists": True, "ok": False, "version": 0, "detail": f"{type(exc).__name__}: {exc}"}
    finally:
        conn.close()


def backup_database(db_path: str, *, backup_dir: str = None) -> str:
    """Создать согласованную резервную копию SQLite БД перед миграцией."""
    abs_path = os.path.abspath(db_path)
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"БД не найдена: {abs_path}")
    bdir = os.path.abspath(backup_dir) if backup_dir else os.path.dirname(abs_path)
    os.makedirs(bdir, exist_ok=True)
    ts = int(time.time() * 1000)
    base = os.path.basename(abs_path)
    dst = os.path.join(bdir, f"{base}.bak.{ts}")
    src_conn = sqlite3.connect(abs_path, timeout=10.0)
    dst_conn = sqlite3.connect(dst, timeout=10.0)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return dst


def restore_database(backup_path: str, target_db_path: str) -> None:
    """Восстановить файл БД из резервной копии при ошибке миграции."""
    abs_bak = os.path.abspath(backup_path)
    abs_dst = os.path.abspath(target_db_path)
    if not os.path.isfile(abs_bak):
        raise FileNotFoundError(f"Резервная копия не найдена: {abs_bak}")
    for sidecar in (abs_dst + "-wal", abs_dst + "-shm"):
        if os.path.isfile(sidecar):
            try:
                os.remove(sidecar)
            except OSError:
                pass
    shutil.copy2(abs_bak, abs_dst)


def run_migrations(
    db_path: str,
    migrations: list,
    *,
    backup_dir: str = None,
) -> dict:
    """Контролируемо применить версионируемые миграции SQLite (с бэкапом, проверкой целостности и откатом при сбое).

    migrations: список кортежей (target_version: int, sql_or_callable)
    """
    abs_path = os.path.abspath(db_path)
    if not os.path.isfile(abs_path):
        return {"ok": False, "error": f"БД не найдена: {abs_path}", "rolled_back": False}

    pre = check_integrity(abs_path)
    if not pre["ok"]:
        return {
            "ok": False,
            "error": f"предварительная проверка целостности провалена: {pre['detail']}",
            "rolled_back": False,
            "before_version": pre["version"],
        }

    current_ver = pre["version"]
    ordered = sorted(migrations or [], key=lambda item: int(item[0]))
    pending = [(int(v), step) for v, step in ordered if int(v) > current_ver]
    if not pending:
        return {
            "ok": True,
            "before_version": current_ver,
            "after_version": current_ver,
            "applied": [],
            "backup_path": "",
            "rolled_back": False,
        }

    bak_path = backup_database(abs_path, backup_dir=backup_dir)
    applied = []
    conn = sqlite3.connect(abs_path, timeout=10.0)
    try:
        for ver, step in pending:
            with conn:
                if callable(step):
                    step(conn)
                else:
                    conn.executescript(str(step))
                conn.execute(f"PRAGMA user_version = {int(ver)}")
            applied.append(int(ver))
    except Exception as exc:
        conn.close()
        restore_database(bak_path, abs_path)
        return {
            "ok": False,
            "error": f"ошибка миграции: {type(exc).__name__}: {exc}",
            "before_version": current_ver,
            "after_version": current_ver,
            "applied": [],
            "backup_path": bak_path,
            "rolled_back": True,
        }
    conn.close()

    post = check_integrity(abs_path)
    if not post["ok"]:
        restore_database(bak_path, abs_path)
        return {
            "ok": False,
            "error": f"проверка целостности после миграции провалена: {post['detail']}",
            "before_version": current_ver,
            "after_version": current_ver,
            "applied": [],
            "backup_path": bak_path,
            "rolled_back": True,
        }

    return {
        "ok": True,
        "before_version": current_ver,
        "after_version": post["version"],
        "applied": applied,
        "backup_path": bak_path,
        "rolled_back": False,
    }
