"""Мастер первоначальной настройки Mike (GUI Tkinter / CLI) без автоскачивания моделей Ollama."""
import argparse
import os
import shutil
import sys

MIKE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "mike"))
if MIKE_DIR not in sys.path:
    sys.path.insert(0, MIKE_DIR)

import config  # noqa: E402
import local_llm  # noqa: E402
import settings  # noqa: E402
import tts  # noqa: E402

OLLAMA_DOWNLOAD_URL = "https://ollama.com/download"


def diagnose_environment() -> dict:
    """Проверить наличие Ollama, установленных моделей и локального голоса."""
    ollama_bin = shutil.which("ollama") or ""
    status = local_llm.check_ollama_status(timeout=2.0)
    tts_info = tts.get_tts_status()
    return {
        "ollama_installed": bool(ollama_bin) or status["available"],
        "ollama_binary": ollama_bin,
        "ollama_running": status["available"],
        "ollama_error": status["error"],
        "ollama_download_url": OLLAMA_DOWNLOAD_URL,
        "installed_models": status["model_names"],
        "tts": tts_info,
        "auto_download_models": False,
    }


def apply_wizard_choices(
    *,
    fast_model: str = "",
    default_model: str = "",
    deep_model: str = "",
    tts_engine: str = "piper",
    voice_activation: str = "wake",
    voice_lang: str = "auto",
    settings_file: str = None,
) -> dict:
    """Сохранить выбранные пользователем параметры (без скачивания моделей)."""
    old_file = settings.SETTINGS_FILE
    if settings_file:
        settings.SETTINGS_FILE = settings_file
    try:
        current = settings._load()
        if fast_model:
            config.OLLAMA_MODELS["fast"] = fast_model
            current["OLLAMA_FAST_MODEL"] = fast_model
        if default_model:
            config.OLLAMA_MODELS["default"] = default_model
            config.OLLAMA_MODEL = default_model
            current["OLLAMA_DEFAULT_MODEL"] = default_model
        if deep_model:
            config.OLLAMA_MODELS["deep"] = deep_model
            current["OLLAMA_DEEP_MODEL"] = deep_model
        current["TTS_ENGINE"] = tts_engine if tts_engine in ("piper", "sapi5") else "piper"
        current["VOICE_ACTIVATION_MODE"] = voice_activation if voice_activation in ("button", "wake", "continuous") else "wake"
        current["VOICE_LANG"] = voice_lang if voice_lang in ("auto", "ru", "en") else "auto"
        current["SILENT_STARTUP"] = True
        settings._atomic_save(current)
        return {"ok": True, "settings_file": settings.SETTINGS_FILE, "saved": current}
    finally:
        settings.SETTINGS_FILE = old_file


def run_gui():
    """Запустить графический мастер первоначальной настройки на Windows."""
    import tkinter as tk
    from tkinter import messagebox, ttk
    import webbrowser

    diag = diagnose_environment()
    root = tk.Tk()
    root.title("Mike — Мастер настройки")
    root.geometry("540x430")
    root.resizable(False, False)

    frm = ttk.Frame(root, padding=16)
    frm.pack(fill="both", expand=True)

    ttk.Label(frm, text="Первоначальная настройка Mike", font=("Segoe UI", 13, "bold")).pack(anchor="w")
    if diag["ollama_running"]:
        oll_txt = f"Ollama подключён. Найдено моделей: {len(diag['installed_models'])}"
    elif diag["ollama_installed"]:
        oll_txt = "Ollama найден, но сервер не запущен. Запустите Ollama перед работой."
    else:
        oll_txt = "Ollama не обнаружен. Установите Ollama вручную (модели не скачиваются автоматически)."
    ttk.Label(frm, text=oll_txt, wraplength=500).pack(anchor="w", pady=(6, 6))
    if not diag["ollama_installed"]:
        ttk.Button(frm, text="Открыть страницу загрузки Ollama", command=lambda: webbrowser.open(OLLAMA_DOWNLOAD_URL)).pack(anchor="w", pady=(0, 8))

    models = diag["installed_models"] or [
        config.OLLAMA_MODELS["fast"],
        config.OLLAMA_MODELS["default"],
        config.OLLAMA_MODELS["deep"],
    ]
    fast_var = tk.StringVar(value=models[0])
    def_var = tk.StringVar(value=models[min(1, len(models) - 1)])
    deep_var = tk.StringVar(value=models[-1])
    tts_var = tk.StringVar(value="piper" if diag["tts"]["piper_available"] else "sapi5")
    wake_var = tk.StringVar(value="wake")

    for label, var, vals in [
        ("Модель · Быстрый режим:", fast_var, models),
        ("Модель · Средний режим:", def_var, models),
        ("Модель · Умный режим:", deep_var, models),
        ("Локальный синтез речи:", tts_var, ["piper", "sapi5"]),
        ("Активация голоса:", wake_var, ["wake", "button", "continuous"]),
    ]:
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, width=26).pack(side="left")
        ttk.Combobox(row, textvariable=var, values=vals, state="readonly").pack(side="right", fill="x", expand=True)

    def on_save():
        apply_wizard_choices(
            fast_model=fast_var.get(),
            default_model=def_var.get(),
            deep_model=deep_var.get(),
            tts_engine=tts_var.get(),
            voice_activation=wake_var.get(),
        )
        messagebox.showinfo("Mike", "Настройки сохранены. Mike готов к тихому запуску.")
        root.destroy()

    ttk.Button(frm, text="Сохранить и завершить", command=on_save).pack(side="right", pady=16)
    root.mainloop()



USER_SQLITE_DBS = ("mike_activity.db", "mike_workspace.db", "playbooks.db", "knowledge.db")
USER_CONFIG_FILES = ("settings.json", "memory.json", "notes.md", "history.json", "integrations_allow.json")


def backup_user_data(data_dir: str, backup_root: str = None) -> dict:
    """Сделать безопасный бэкап пользовательских SQLite БД и настроек перед обновлением Mikee."""
    import json
    import time
    import db_migrations

    src_dir = os.path.abspath(str(data_dir or MIKE_DIR))
    if not os.path.isdir(src_dir):
        return {"ok": False, "error": f"Каталог пользовательских данных не найден: {src_dir}"}

    ts = int(time.time() * 1000)
    root = os.path.abspath(backup_root) if backup_root else os.path.join(src_dir, "backups")
    dest_dir = os.path.join(root, f"pre_update_{ts}")
    os.makedirs(dest_dir, exist_ok=True)

    backed_up_dbs = []
    backed_up_files = []
    errors = []

    for db_name in USER_SQLITE_DBS:
        db_path = os.path.join(src_dir, db_name)
        if not os.path.isfile(db_path):
            continue
        int_res = db_migrations.check_integrity(db_path)
        if not int_res.get("ok"):
            errors.append(f"{db_name}: integrity_check failed ({int_res.get('detail') or int_res.get('error')})")
            continue
        try:
            bpath = db_migrations.backup_database(db_path, backup_dir=dest_dir)
            backed_up_dbs.append({"name": db_name, "backup_path": bpath})
        except Exception as exc:
            errors.append(f"{db_name}: {type(exc).__name__}: {exc}")

    for fn in USER_CONFIG_FILES:
        fp = os.path.join(src_dir, fn)
        if not os.path.isfile(fp):
            continue
        try:
            dst = os.path.join(dest_dir, fn)
            shutil.copy2(fp, dst)
            backed_up_files.append({"name": fn, "backup_path": dst})
        except Exception as exc:
            errors.append(f"{fn}: {type(exc).__name__}: {exc}")

    manifest = {
        "timestamp_ms": ts,
        "source_dir": src_dir,
        "backed_up_dbs": backed_up_dbs,
        "backed_up_files": backed_up_files,
        "errors": errors,
    }
    manifest_path = os.path.join(dest_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    return {
        "ok": len(errors) == 0,
        "backup_dir": dest_dir,
        "manifest_path": manifest_path,
        "backed_up_dbs": backed_up_dbs,
        "backed_up_files": backed_up_files,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description="Мастер настройки Mike")
    parser.add_argument("--cli", action="store_true", help="Вывести диагностику в консоль без GUI")
    parser.add_argument("--backup", nargs="?", const="", default=None, help="Сделать бэкап пользовательских БД и настроек перед обновлением")
    args = parser.parse_args()
    if args.backup is not None:
        import json
        target = args.backup or MIKE_DIR
        print(json.dumps(backup_user_data(target), ensure_ascii=False, indent=2))
        return
    if args.cli:
        import json
        print(json.dumps(diagnose_environment(), ensure_ascii=False, indent=2))
        return
    run_gui()


if __name__ == "__main__":
    main()
