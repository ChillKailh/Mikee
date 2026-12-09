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
            "solution": "Отключите WAKE_ENABLED в Настройках, если пользуетесь кнопкой микрофона вручную.",
            "action": "open_settings",
        })
    if str(raw.get("PERFORMANCE_PROFILE") or "").lower() == "max":
        issues.append({
            "id": "perf_profile_max",
            "severity": "info",
            "title": "Выбран максимальный профиль нагрузки (max)",
            "detail": "Профиль max держит модель в VRAM дольше (5 мин) и разрешает больше параллельных задач.",
            "solution": "Для снижения шума и нагрузки на 16 ГБ RAM переключитесь на профиль eco или balanced.",
            "action": "open_settings",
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
        reachable = bool(ollama_info.get("reachable"))
        models = ollama_info.get("models") or []
        if not reachable:
            issues.append({
                "id": "ollama_offline",
                "severity": "error",
                "title": "Локальная Ollama не запущена",
                "detail": str(ollama_info.get("error") or "Не удалось подключиться к http://127.0.0.1:11434."),
                "solution": "Запустите приложение Ollama в Windows, чтобы Mike мог отвечать через локальные модели.",
                "action": "diagnostics",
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
            "solution": "Запустите Chrome с флагом --remote-debugging-port=9222 или через кнопку фонового браузера Mike.",
            "action": "open_customize",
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
