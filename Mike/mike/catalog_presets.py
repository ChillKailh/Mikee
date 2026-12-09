"""Каталог проверенных навыков (SKILL.md), правил (MIKE.md) и MCP-коннекторов для Mike (Windows 11 + Ollama)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading

import config

_LOCK = threading.Lock()
_STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "customize_state.json")


def _detect_runtimes() -> dict:
    return {
        "python": bool(sys.executable),
        "node": bool(shutil.which("node")),
        "npx": bool(shutil.which("npx")),
        "uvx": bool(shutil.which("uvx")),
        "git": bool(shutil.which("git")),
        "windows": os.name == "nt",
    }


# Проверенные MCP-коннекторы (Windows-совместимые, ленивое подключение по keywords)
MCP_PRESETS = [
    {
        "id": "mcp_git",
        "name": "Git MCP",
        "description": "Логи, диффы, ветки и анализ локальных Git-репозиториев.",
        "runtime": "python",
        "install_hint": "pip install mcp-server-git",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "git",
            "transport": "stdio",
            "command": sys.executable or "python",
            "args": ["-m", "mcp_server_git"],
            "keywords": ["git", "коммит", "ветк", "дифф", "репозитор", "branch", "commit", "diff"],
            "readonly_tools": ["git_status", "git_diff_unstaged", "git_diff_staged", "git_log", "git_show"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_fetch",
        "name": "Fetch MCP",
        "description": "Загружает веб-страницы и очищает их в компактный Markdown для локальной модели.",
        "runtime": "python",
        "install_hint": "pip install mcp-server-fetch",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "fetch",
            "transport": "stdio",
            "command": sys.executable or "python",
            "args": ["-m", "mcp_server_fetch"],
            "keywords": ["сайт", "страниц", "ссылк", "url", "http", "документац", "fetch"],
            "readonly_tools": ["fetch"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_context7",
        "name": "Context7 (Документация)",
        "description": "Подтягивает актуальную документацию библиотек под точную версию, чтобы модель не выдумывала API.",
        "runtime": "npx",
        "install_hint": "Требуется Node.js (npx -y @upstash/context7-mcp)",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "context7",
            "transport": "stdio",
            "command": "cmd" if os.name == "nt" else "npx",
            "args": (["/c", "npx", "-y", "@upstash/context7-mcp"] if os.name == "nt" else ["-y", "@upstash/context7-mcp"]),
            "keywords": ["документац", "docs", "api", "библиотек", "верси", "context7", "пример"],
            "readonly_tools": ["resolve-library-id", "get-library-docs"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_sequential_thinking",
        "name": "Sequential Thinking",
        "description": "Пошаговое структурированное рассуждение для сложной отладки на 4B/9B моделях.",
        "runtime": "npx",
        "install_hint": "Требуется Node.js (npx -y @modelcontextprotocol/server-sequential-thinking)",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "sequential-thinking",
            "transport": "stdio",
            "command": "cmd" if os.name == "nt" else "npx",
            "args": (
                ["/c", "npx", "-y", "@modelcontextprotocol/server-sequential-thinking"]
                if os.name == "nt"
                else ["-y", "@modelcontextprotocol/server-sequential-thinking"]
            ),
            "keywords": ["архитектур", "сложн", "подумай", "разбери", "пошагов", "отлад"],
            "readonly_tools": ["sequentialthinking"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_playwright",
        "name": "Playwright Browser MCP",
        "description": "Надёжная автоматизация браузера и UI-тесты через accessibility-дерево.",
        "runtime": "npx",
        "install_hint": "Требуется Node.js (npx -y @playwright/mcp)",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "playwright",
            "transport": "stdio",
            "command": "cmd" if os.name == "nt" else "npx",
            "args": (["/c", "npx", "-y", "@playwright/mcp"] if os.name == "nt" else ["-y", "@playwright/mcp"]),
            "keywords": ["браузер", "playwright", "сайт", "кликн", "заполн", "страниц"],
            "readonly_tools": ["browser_snapshot", "browser_console_messages"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_everything",
        "name": "Everything Search (Windows)",
        "description": "Мгновенный поиск файлов по всему диску Windows через Everything SDK.",
        "runtime": "windows",
        "install_hint": "pip install mcp-everything-search (требуется запущенный Everything на Windows)",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "everything",
            "transport": "stdio",
            "command": sys.executable or "python",
            "args": ["-m", "mcp_everything_search"],
            "keywords": ["найди файл", "где файл", "поиск файла", "everything"],
            "readonly_tools": ["search"],
            "include_tools": [],
        },
    },
    {
        "id": "mcp_sqlite",
        "name": "SQLite Inspector",
        "description": "Инспекция таблиц и безопасные read-only SQL-запросы к локальным базам.",
        "runtime": "python",
        "install_hint": "pip install mcp-server-sqlite",
        "requires_token": False,
        "default_enabled": False,
        "server_config": {
            "name": "sqlite",
            "transport": "stdio",
            "command": sys.executable or "python",
            "args": ["-m", "mcp_server_sqlite"],
            "keywords": ["sqlite", "база данных", "sql", "таблиц"],
            "readonly_tools": ["read_query", "list_tables", "describe_table"],
            "include_tools": [],
        },
    },
]


# Проверенные навыки (SKILL.md-сценарии) для локального агента Mike
SKILL_PRESETS = [
    {
        "id": "skill_issue_watcher",
        "name": "Наблюдатель недочётов (Issue Watcher)",
        "description": "Замечает реальные ошибки, риски и узкие места в коде, настройках или окружении и сразу предлагает фикс.",
        "default_enabled": True,
        "triggers": ["проверь", "ошибк", "баг", "недочет", "проблем", "аудит"],
        "prompt": (
            "Если в процессе работы ты видишь реальный недочёт (баг, утечку ресурсов, незакрытый файл/SQLite, "
            "небезопасный путь, лишнюю нагрузку или конфликт настроек), обязательно явно назови проблему, "
            "объясни причину в 1–2 предложениях и предложи конкретное решение."
        ),
    },
    {
        "id": "skill_systematic_debugging",
        "name": "Systematic Debugging",
        "description": "Пошаговая отладка: воспроизведение → 1–2 гипотезы → проверка фактами → минимальный фикс → тест.",
        "default_enabled": True,
        "triggers": ["баг", "падает", "traceback", "исключение", "ошибка", "debug", "почини"],
        "prompt": (
            "При отладке действуй строго по циклу: 1) воспроизведи проблему или прочитай точный стектрейс, "
            "2) выдвини 1–2 проверяемые гипотезы, 3) проверь код/логи перед правкой, 4) внеси минимальный фикс "
            "и проверь тестом."
        ),
    },
    {
        "id": "skill_python_win_review",
        "name": "Python & Windows Code Review",
        "description": "Проверка Python-кода на баги, кодировку UTF-8, пути pathlib, блокировки файлов WinError 32 и безопасность.",
        "default_enabled": True,
        "triggers": ["ревью", "review", "проверь код", "дифф", "diff", "python"],
        "prompt": (
            "Проверяя Python-код для Windows 11, обращай внимание на: явный encoding='utf-8', закрытие файлов и "
            "SQLite-соединений (защита от WinError 32), pathlib вместо ручной склейки путей, отсутствие секретов "
            "в коде и корректную обработку ошибок."
        ),
    },
    {
        "id": "skill_context_hygiene",
        "name": "Context Hygiene (/compact)",
        "description": "Краткие ответы и сжатие контекста для быстрой работы 4B/9B моделей на 6 ГБ VRAM.",
        "default_enabled": True,
        "triggers": ["сжатие", "compact", "итог", "резюме"],
        "prompt": (
            "Экономь контекст: не пересказывай длинные файлы целиком, цитируй только нужные строки и формулируй "
            "конкретные шаги без воды."
        ),
    },
    {
        "id": "skill_tdd",
        "name": "TDD / Test-First",
        "description": "Сначала минимальный падающий тест, затем реализация, затем прогон и очистка.",
        "default_enabled": False,
        "triggers": ["tdd", "тест", "unittest", "pytest"],
        "prompt": "Сначала напиши короткий тест, фиксирующий ожидаемое поведение, затем минимальную реализацию и прогони тесты.",
    },
    {
        "id": "skill_git_workflow",
        "name": "Git Workflow & Branch Finish",
        "description": "Проверка git diff, прогон тестов, чистый commit message, защита ветки main.",
        "default_enabled": False,
        "triggers": ["коммит", "commit", "git", "ветка", "pr"],
        "prompt": "Перед коммитом проверь git diff, убедись что тесты зелёные, не трогай ветку main и пиши ясные сообщения коммитов.",
    },
]


# Проверенные правила (MIKE.md / CLAUDE.md)
RULE_PRESETS = [
    {
        "id": "rule_core_engineering",
        "name": "Базовые инженерные правила",
        "description": "Сначала читай код, делай минимальные диффы, не выдумывай несуществующие API и проверяй результат.",
        "default_enabled": True,
        "content": (
            "- Всегда читай целевой файл перед редактированием; не угадывай имена функций и пути.\n"
            "- Вноси минимальные, точечные изменения без лишнего рефакторинга.\n"
            "- Не читай и не выводи секреты (.env, ключи, пароли); не изменяй ветку main."
        ),
    },
    {
        "id": "rule_python_windows11",
        "name": "Python + Windows 11",
        "description": "UTF-8 по умолчанию, pathlib, закрытие SQLite-соединений, безопасный PowerShell/subprocess.",
        "default_enabled": True,
        "content": (
            "- Для Windows 11 всегда указывай encoding='utf-8' при чтении/записи файлов.\n"
            "- Всегда закрывай соединения SQLite в finally (contextlib.contextmanager), чтобы избегать WinError 32.\n"
            "- Используй pathlib.Path и аккуратные аргументы subprocess без shell=True при работе с пользовательским вводом."
        ),
    },
    {
        "id": "rule_proactive_issues",
        "name": "Проактивный контроль проблем",
        "description": "Mike явно сообщает о замеченных багах, рисках и неоптимальностях и предлагает решение.",
        "default_enabled": True,
        "content": (
            "- Если замечаешь недочёт в коде, команде, конфигурации или ресурсах ПК — обязательно сообщи о нём кратко: "
            "что именно не так и как это исправить."
        ),
    },
    {
        "id": "rule_voice_pc_assistant",
        "name": "Голосовой ассистент и управление ПК",
        "description": "Короткие естественные ответы голосом, подтверждение перед закрытием окон и деструктивными действиями.",
        "default_enabled": True,
        "content": (
            "- При голосовом управлении ПК отвечай коротко (1–2 фразы) и подтверждай действие.\n"
            "- Перед закрытием пользовательских приложений или изменением системных настроек проверяй разрешение."
        ),
    },
    {
        "id": "rule_web_frontend",
        "name": "Web / Frontend (HTML/JS/TS)",
        "description": "Чистый валидный JS, экранирование HTML (защита от XSS), адаптивная вёрстка.",
        "default_enabled": False,
        "content": (
            "- Экранируй пользовательские строки перед вставкой в innerHTML.\n"
            "- Проверяй синтаксис JS и не допускай лишних перерисовок DOM в циклах."
        ),
    },
]


def _default_state() -> dict:
    return {
        "skills": {s["id"]: bool(s["default_enabled"]) for s in SKILL_PRESETS},
        "rules": {r["id"]: bool(r["default_enabled"]) for r in RULE_PRESETS},
        "mcp": {m["id"]: bool(m["default_enabled"]) for m in MCP_PRESETS},
    }


def _load_state(state_file: str = None) -> dict:
    path = state_file or _STATE_FILE
    base = _default_state()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for section in ("skills", "rules", "mcp"):
                    if isinstance(data.get(section), dict):
                        for k, v in data[section].items():
                            if k in base[section]:
                                base[section][k] = bool(v)
        except Exception:
            pass
    return base


def _save_state(state: dict, state_file: str = None) -> None:
    path = state_file or _STATE_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def get_catalog(state_file: str = None) -> dict:
    """Вернуть полный каталог навыков, правил и MCP-коннекторов с текущим статусом и доступностью сред."""
    with _LOCK:
        state = _load_state(state_file)
    runtimes = _detect_runtimes()

    mcp_items = []
    for item in MCP_PRESETS:
        rt = item["runtime"]
        rt_ok = bool(runtimes.get(rt, False))
        mcp_items.append({
            "id": item["id"],
            "name": item["name"],
            "description": item["description"],
            "runtime": rt,
            "runtime_available": rt_ok,
            "install_hint": item["install_hint"],
            "requires_token": item["requires_token"],
            "enabled": state["mcp"].get(item["id"], False),
            "keywords": list(item["server_config"]["keywords"]),
        })

    skill_items = [
        {
            "id": s["id"],
            "name": s["name"],
            "description": s["description"],
            "triggers": list(s["triggers"]),
            "enabled": state["skills"].get(s["id"], False),
        }
        for s in SKILL_PRESETS
    ]

    rule_items = [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "content": r["content"],
            "enabled": state["rules"].get(r["id"], False),
        }
        for r in RULE_PRESETS
    ]

    return {
        "runtimes": runtimes,
        "skills": skill_items,
        "rules": rule_items,
        "mcp": mcp_items,
    }


def toggle_preset(category: str, preset_id: str, enabled: bool, *, state_file: str = None) -> dict:
    """Включить или выключить пресет навыка, правила или MCP-коннектора."""
    cat = str(category or "").strip().lower()
    pid = str(preset_id or "").strip()
    if cat not in ("skills", "rules", "mcp"):
        return {"ok": False, "error": f"Неизвестная категория: {cat}"}
    with _LOCK:
        state = _load_state(state_file)
        if pid not in state[cat]:
            return {"ok": False, "error": f"Пресет не найден: {pid}"}
        state[cat][pid] = bool(enabled)
        _save_state(state, state_file)

    if cat == "mcp":
        _sync_mcp_config_from_state(state)

    return {"ok": True, "category": cat, "id": pid, "enabled": bool(enabled)}


def _sync_mcp_config_from_state(state: dict) -> None:
    """Аккуратно синхронизировать включённые MCP-пресеты в config.MCP_SERVERS без потери пользовательских серверов."""
    preset_by_name = {m["server_config"]["name"]: m for m in MCP_PRESETS}
    cur = getattr(config, "MCP_SERVERS", None)
    existing = list(cur.get("servers", [])) if isinstance(cur, dict) else []
    # Сохраняем пользовательские серверы (не из каталога пресетов)
    custom = [s for s in existing if isinstance(s, dict) and s.get("name") not in preset_by_name]
    enabled_presets = [
        dict(m["server_config"])
        for m in MCP_PRESETS
        if state["mcp"].get(m["id"], False)
    ]
    config.MCP_SERVERS = {"servers": custom + enabled_presets}


def get_active_rules_prompt(state_file: str = None) -> str:
    """Сформировать компактный блок активных правил и навыков для системного промпта Mike."""
    with _LOCK:
        state = _load_state(state_file)
    parts = []
    active_rules = [r["content"] for r in RULE_PRESETS if state["rules"].get(r["id"])]
    if active_rules:
        parts.append("Активные правила Mike:\n" + "\n".join(active_rules))
    active_skills = [f"- {s['name']}: {s['prompt']}" for s in SKILL_PRESETS if state["skills"].get(s["id"])]
    if active_skills:
        parts.append("Активные навыки:\n" + "\n".join(active_skills))
    return "\n\n".join(parts)
