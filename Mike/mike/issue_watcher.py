"""Проактивный наблюдатель недочётов Mike (Issue Watcher): замечает проблемы и предлагает решения."""

from __future__ import annotations

import json
import os
import shutil

import catalog_presets
import config
import performance


def _check_settings_overrides(settings_file: str = None) -> list:
    issues = []
    path = settings_file or os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
    if not os.path.isfile(path):
        return issues
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as exc:
        issues.append({
            "id": "settings_json_broken",
            "severity": "error",
            "title": "Повреждён файл settings.json",
            "detail": f"Не удалось прочитать настройки: {type(exc).__name__}",
            "solution": "Проверьте синтаксис JSON или сбросьте повреждённый файл настроек.",
            "action": "open_settings",
        })
        return issues

    if not isinstance(raw, dict):
        return issues
    if raw.get("WAKE_ENABLED") is True:
        issues.append({
            "id": "wake_enabled_heavy",
            "severity": "info",
            "title": "Фоновое прослушивание микрофона (WAKE_ENABLED) включено",
            "detail": "Постоянный захват микрофона и VAD дополнительно нагружают CPU в простое.",
            "solution": "Нажмите «Применить эко-профиль» для отключения WAKE_ENABLED и снижения нагрузки.",
            "action": "fix:apply_eco_settings",
        })
    if str(raw.get("PERFORMANCE_PROFILE") or "").lower() == "max":
        issues.append({
            "id": "perf_profile_max",
            "severity": "info",
            "title": "Выбран максимальный профиль нагрузки (max)",
            "detail": "Профиль max держит модель в VRAM дольше (5 мин) и разрешает больше параллельных задач.",
            "solution": "Нажмите «Применить эко-профиль», чтобы переключить Mike в режим eco (keep_alive 60s).",
            "action": "fix:apply_eco_settings",
        })
    return issues


def detect_issues(
    *,
    ollama_info: dict = None,
    resources_info: dict = None,
    recent_tasks: list = None,
    chrome_info: dict = None,
    catalog_info: dict = None,
    settings_file: str = None,
) -> dict:
    """Собрать список реальных недочётов и предложить конкретные решения (без тяжёлых вызовов)."""
    issues = []

    # 1. Ollama и модели
    if isinstance(ollama_info, dict):
        reachable = bool(ollama_info.get("reachable") or ollama_info.get("available"))
        models = ollama_info.get("models") or []
        if not reachable:
            issues.append({
                "id": "ollama_offline",
                "severity": "error",
                "title": "Локальная Ollama не запущена",
                "detail": str(ollama_info.get("error") or "Не удалось подключиться к http://127.0.0.1:11434."),
                "solution": "Нажмите «Запустить Ollama» или откройте приложение Ollama в Windows.",
                "action": "fix:start_ollama",
                "action_label": "Запустить Ollama",
            })
        elif not models:
            issues.append({
                "id": "ollama_no_models",
                "severity": "warn",
                "title": "В Ollama не найдено установленных моделей",
                "detail": "Mike никогда не скачивает модели сам, но сейчас список моделей пуст.",
                "solution": "Установите модель вручную через терминал (например: ollama pull qwen3.5:4b-q4km).",
                "action": "diagnostics",
            })
        else:
            names = {str(m.get("name") or "") for m in models if isinstance(m, dict)}
            cur_default = str(getattr(config, "OLLAMA_MODEL", "") or "")
            if cur_default and cur_default not in names:
                issues.append({
                    "id": "ollama_default_missing",
                    "severity": "warn",
                    "title": f"Модель по умолчанию «{cur_default}» не найдена в Ollama",
                    "detail": f"Доступны: {', '.join(sorted(n for n in names if n)[:4])}.",
                    "solution": "Выберите одну из установленных моделей в селекторе внизу окна или в Настройках.",
                    "action": "open_settings",
                })

    # 2. Ресурсы ПК (RAM / VRAM / батарея)
    res = resources_info if isinstance(resources_info, dict) else performance.sample_resources()
    ram_pct = float(res.get("ram_pct") or 0.0)
    if ram_pct >= 85.0:
        issues.append({
            "id": "high_ram",
            "severity": "warn",
            "title": f"Высокая загрузка RAM ({ram_pct:.0f}%)",
            "detail": f"Свободно {res.get('ram_available_gb', 0):.1f} ГБ из {res.get('ram_total_gb', 0):.1f} ГБ.",
            "solution": "Выгрузите модель из VRAM или закройте лишние приложения (можно включить «Режим работы»).",
            "action": "unload_vram",
        })
    vram_pct = res.get("vram_pct")
    if vram_pct is not None and float(vram_pct) >= 85.0:
        issues.append({
            "id": "high_vram",
            "severity": "warn",
            "title": f"Видеопамять VRAM почти заполнена ({float(vram_pct):.0f}%)",
            "detail": f"Занято {res.get('vram_used_mb', 0)} из {res.get('vram_total_mb', 0)} МБ.",
            "solution": "Нажмите «Выгрузить модель из VRAM» или переключитесь на более лёгкую модель (4b-q4km).",
            "action": "unload_vram",
        })
    if performance.is_on_battery():
        issues.append({
            "id": "on_battery",
            "severity": "info",
            "title": "Ноутбук работает от батареи",
            "detail": "Mike автоматически перевёл лимиты в режим экономии (1 агент, контекст 4096, keep_alive 60s).",
            "solution": "Подключите питание для тяжёлых задач или оставьте эко-режим.",
            "action": "",
        })

    # 3. Упавшие задачи в ActivityCenter
    if isinstance(recent_tasks, list):
        failed = [t for t in recent_tasks if isinstance(t, dict) and str(t.get("status") or "").lower() == "failed"]
        if failed:
            last = failed[0]
            issues.append({
                "id": "recent_failed_task",
                "severity": "warn",
                "title": f"Последняя задача завершилась с ошибкой: {last.get('title') or 'без названия'}",
                "detail": str(last.get("error") or last.get("summary") or "Подробности в журнале активности."),
                "solution": "Откройте вкладку Routines/Активность, проверьте причину и запустите задачу повторно.",
                "action": "open_activity",
            })

    # 4. Включённые MCP-коннекторы без нужной среды запуска
    cat = catalog_info if isinstance(catalog_info, dict) else catalog_presets.get_catalog()
    for m in cat.get("mcp", []):
        if m.get("enabled") and not m.get("runtime_available"):
            issues.append({
                "id": f"mcp_runtime_{m['id']}",
                "severity": "warn",
                "title": f"Коннектор «{m['name']}» включён, но среда {m['runtime']} не найдена",
                "detail": m.get("install_hint", ""),
                "solution": f"Установите {m['runtime']} или отключите коннектор в разделе Customize → Коннекторы.",
                "action": "open_customize",
            })

    # 5. Chrome CDP (если Chrome установлен, но CDP выключен — только подсказка info)
    if isinstance(chrome_info, dict) and chrome_info.get("installed") and not chrome_info.get("cdp_running"):
        issues.append({
            "id": "chrome_cdp_off",
            "severity": "info",
            "title": "Chrome CDP не активен",
            "detail": "Без CDP браузерные задачи работают ограниченно (нет прямого управления вкладками в фоне).",
            "solution": "Нажмите «Запустить фоновый Chrome CDP», чтобы Mike мог искать в браузере в фоне.",
            "action": "fix:launch_chrome_cdp",
        })

    # 5b. Проверка оптимизаций Ollama под RTX 4050 6 ГБ (Flash Attention + KV-cache q8_0)
    fa = str(os.environ.get("OLLAMA_FLASH_ATTENTION") or "").strip().lower()
    kv = str(os.environ.get("OLLAMA_KV_CACHE_TYPE") or "").strip().lower()
    if fa not in ("1", "true") or kv not in ("q8_0", "q4_0"):
        issues.append({
            "id": "ollama_kv_cache_unoptimized",
            "severity": "info",
            "title": "Не включены OLLAMA_FLASH_ATTENTION и квантование KV-кеша (q8_0)",
            "detail": "На RTX 4050 (6 ГБ VRAM) эти флаги уменьшают расход видеопамяти на контекст в 2–4 раза и ускоряют 9B-модель.",
            "solution": "Нажмите «Оптимизировать Ollama VRAM» (задаст переменные среды), затем один раз перезапустите Ollama.",
            "action": "fix:optimize_ollama_env",
        })

    # 6. Переопределения в settings.json
    issues.extend(_check_settings_overrides(settings_file=settings_file))

    sev_rank = {"error": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda x: sev_rank.get(x.get("severity", "info"), 9))

    return {
        "ok": not any(i["severity"] == "error" for i in issues),
        "count": len(issues),
        "errors": sum(1 for i in issues if i["severity"] == "error"),
        "warnings": sum(1 for i in issues if i["severity"] == "warn"),
        "has_node": bool(shutil.which("node")),
        "issues": issues,
    }


def apply_fix(fix_id: str, *, explicit_consent: bool = False, settings_file: str = None) -> dict:
    """Выполнить безопасное авто-исправление найденной проблемы в один клик."""
    fid = str(fix_id or "").strip().lower()
    if fid.startswith("fix:"):
        fid = fid[4:]

    if fid == "start_ollama":
        import subprocess
        import time as _t
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        launched = False
        for cmd in (["ollama", "serve"],):
            try:
                subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    creationflags=flags,
                )
                launched = True
                break
            except Exception:
                pass
        if launched:
            _t.sleep(1.2)
            return {"ok": True, "fix_id": fid, "message": "Ollama запущена в фоне. Нажмите «Проверить заново»."}
        return {"ok": False, "fix_id": fid, "error": "Не найден исполняемый файл ollama в PATH. Запустите Ollama через меню «Пуск»."}

    if fid == "unload_vram":
        import local_llm
        res = local_llm.unload_model()
        return {"ok": bool(res.get("ok")), "fix_id": fid, "message": "Модель выгружена из VRAM." if res.get("ok") else str(res.get("error") or "Не удалось выгрузить.")}

    if fid == "apply_eco_settings":
        if not explicit_consent:
            return {"ok": False, "fix_id": fid, "error": "Изменение settings.json требует подтверждения."}
        path = settings_file or os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
        data = {}
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        data["WAKE_ENABLED"] = False
        data["PERFORMANCE_PROFILE"] = "eco"
        data["OLLAMA_KEEP_ALIVE"] = "60s"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        config.WAKE_ENABLED = False
        config.PERFORMANCE_PROFILE = "eco"
        config.OLLAMA_KEEP_ALIVE = "60s"
        return {"ok": True, "fix_id": fid, "message": "Применён эко-профиль (WAKE_ENABLED=False, eco, keep_alive=60s)."}

    if fid == "launch_chrome_cdp":
        if not explicit_consent:
            return {"ok": False, "fix_id": fid, "error": "Запуск фонового Chrome CDP требует подтверждения."}
        import chrome_control
        res = chrome_control.launch_chrome_with_cdp(url="about:blank", port=9222, use_existing_session=False, explicit_consent=True)
        return {"ok": bool(res.get("ok")), "fix_id": fid, "message": "Фоновый Chrome CDP запущен." if res.get("ok") else str(res.get("error") or "Не удалось запустить Chrome CDP.")}

    if fid == "optimize_ollama_env":
        if not explicit_consent:
            return {"ok": False, "fix_id": fid, "error": "Запись переменных среды Ollama требует подтверждения."}
        os.environ["OLLAMA_FLASH_ATTENTION"] = "1"
        os.environ["OLLAMA_KV_CACHE_TYPE"] = "q8_0"
        if os.name == "nt":
            import subprocess
            try:
                subprocess.run(["setx", "OLLAMA_FLASH_ATTENTION", "1"], check=True, capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                subprocess.run(["setx", "OLLAMA_KV_CACHE_TYPE", "q8_0"], check=True, capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception as exc:
                return {"ok": False, "fix_id": fid, "error": f"Не удалось записать setx: {type(exc).__name__}: {exc}"}
        return {
            "ok": True,
            "fix_id": fid,
            "message": "Заданы OLLAMA_FLASH_ATTENTION=1 и OLLAMA_KV_CACHE_TYPE=q8_0. Перезапустите Ollama один раз.",
        }

    if fid == "clean_temp_cache":
        tmp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "tmp")
        removed = 0
        if os.path.isdir(tmp_dir):
            for name in os.listdir(tmp_dir):
                full = os.path.join(tmp_dir, name)
                if os.path.isfile(full):
                    try:
                        os.remove(full)
                        removed += 1
                    except Exception:
                        pass
        return {"ok": True, "fix_id": fid, "removed": removed, "message": f"Очищено временных файлов: {removed}."}

    return {"ok": False, "fix_id": fid, "error": f"Неизвестное авто-исправление: {fid}"}
