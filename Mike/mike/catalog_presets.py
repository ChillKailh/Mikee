"""Каталог проверенных навыков (SKILL.md), правил (MIKE.md) и MCP-коннекторов для Mike (Windows 11 + Ollama)."""

from __future__ import annotations

import re
import time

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
        "id": "skill_author_skills_and_rules",
        "name": "Создание навыков и правил (Skill & Rule Author)",
        "description": "Обучает Mike самостоятельно проектировать, оформлять и добавлять новые навыки (SKILL.md) и правила (MIKE.md).",
        "default_enabled": True,
        "triggers": ["создай навык", "добавь навык", "новое правило", "создай правило", "skill.md", "mike.md"],
        "prompt": (
            "Когда пользователь просит создать новый навык или правило для Mike: "
            "1) Сформулируй короткое понятное имя, 1 предложение описания, 3–6 триггерных слов (для навыка) "
            "и компактную пошаговую инструкцию (до 120 слов, без воды, чтобы экономить контекст 4B/9B модели). "
            "2) Для правил используй чёткие буллиты с проверяемыми ограничениями. "
            "3) Сохраняй через catalog_presets.add_custom_skill(...) / add_custom_rule(...) или в формате Markdown с YAML-шапкой (name, description)."
        ),
    },
    {
        "id": "skill_git_workflow",
        "name": "Git Workflow & Branch Finish",
        "description": "Проверка git diff, прогон тестов, чистый commit message, защита ветки main.",
        "default_enabled": False,
        "triggers": ["коммит", "commit", "git", "ветка", "pr"],
        "prompt": "Перед коммитом проверь git diff, убедись что тесты зелёные, не трогай ветку main и пиши ясные сообщения коммитов.",
    },
    {
        "id": "skill_office_and_powershell",
        "name": "Word, Excel, PowerShell и локальные файлы",
        "title": "Word, Excel, PowerShell и локальные файлы",
        "description": "Документация и правила создания/редактирования .docx, .xlsx, .ps1 и любых локальных файлов через office_tools.",
        "default_enabled": True,
        "triggers": ["word", "docx", "excel", "xlsx", "таблиц", "документ", "powershell", "ps1", "создай файл", "отредактируй файл"],
        "prompt": (
            "Для работы с файлами на ПК используй встроенные инструменты office_tools: "
            "office_read_file (чтение .docx/.xlsx/.ps1/текста), office_create_docx / office_edit_docx (Word), "
            "office_create_xlsx / office_edit_xlsx (Excel — используй настоящие формулы =SUM, =AVERAGE, =IF вместо ручных чисел), "
            "office_write_file (создание/правка .ps1/.md/.txt/.csv/.json — .ps1 сохраняется в UTF-8 BOM), "
            "run_powershell (только с явным разрешением пользователя, без деструктивных команд). "
            "Перед правкой существующего документа сначала прочитай его через office_read_file."
        ),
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
        "id": "rule_self_authoring_skills",
        "name": "Как Mike создаёт и добавляет навыки и правила",
        "description": "Стандарт создания собственных навыков (SKILL.md) и правил (MIKE.md) без раздувания промпта.",
        "default_enabled": True,
        "content": (
            "- Новые навыки Mike должны содержать: короткое имя, описание, 3–6 триггеров и конкретный алгоритм действий до 120 слов.\n"
            "- Новые правила Mike должны быть короткими, проверяемыми буллитами без общих фраз и дублей.\n"
            "- Пользовательские навыки и правила добавляются через Customize («+ Создать» / импорт .md/.mdc) или catalog_presets.add_custom_skill / add_custom_rule."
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
    {
        "id": "rule_office_file_safety",
        "name": "Безопасность файлов, Word/Excel и PowerShell",
        "title": "Безопасность файлов, Word/Excel и PowerShell",
        "description": "Никогда не писать в системные папки, всегда читать файл перед правкой и использовать формулы в Excel.",
        "default_enabled": True,
        "content": (
            "При создании или редактировании файлов (Word, Excel, PowerShell, текст): "
            "1) Никогда не изменяй системные каталоги Windows; "
            "2) Перед редактированием существующего файла обязательно прочитай его; "
            "3) В Excel всегда пиши живые формулы (=SUM, =AVERAGE); "
            "4) Для PowerShell-скриптов используй безопасные неразрушающие команды и кодировку UTF-8."
        ),
    },
]


def _default_state() -> dict:
    return {
        "skills": {s["id"]: bool(s["default_enabled"]) for s in SKILL_PRESETS},
        "rules": {r["id"]: bool(r["default_enabled"]) for r in RULE_PRESETS},
        "mcp": {m["id"]: bool(m["default_enabled"]) for m in MCP_PRESETS},
        "custom_skills": [],
        "custom_rules": [],
        "custom_connectors": [],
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
                            base[section][k] = bool(v)
                for csec in ("custom_skills", "custom_rules", "custom_connectors"):
                    if isinstance(data.get(csec), list):
                        base[csec] = [x for x in data[csec] if isinstance(x, dict) and x.get("id")]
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
            "custom": False,
        })
    for c in state.get("custom_connectors", []):
        mcp_items.append({
            "id": c["id"],
            "name": c.get("name", c["id"]),
            "description": c.get("description", ""),
            "runtime": "local",
            "runtime_available": True,
            "install_hint": "",
            "requires_token": False,
            "enabled": state["mcp"].get(c["id"], True),
            "keywords": [],
            "command": c.get("command", ""),
            "args": list(c.get("args") or []),
            "custom": True,
        })

    skill_items = [
        {
            "id": s["id"],
            "name": s["name"],
            "description": s["description"],
            "triggers": list(s["triggers"]),
            "enabled": state["skills"].get(s["id"], False),
            "custom": False,
        }
        for s in SKILL_PRESETS
    ] + [
        {
            "id": s["id"],
            "name": s.get("name", s["id"]),
            "description": s.get("description", ""),
            "triggers": list(s.get("triggers") or []),
            "enabled": state["skills"].get(s["id"], True),
            "custom": True,
        }
        for s in state.get("custom_skills", [])
    ]

    rule_items = [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "content": r["content"],
            "enabled": state["rules"].get(r["id"], False),
            "custom": False,
        }
        for r in RULE_PRESETS
    ] + [
        {
            "id": r["id"],
            "name": r.get("name", r["id"]),
            "description": r.get("description", ""),
            "content": r.get("content", ""),
            "enabled": state["rules"].get(r["id"], True),
            "custom": True,
        }
        for r in state.get("custom_rules", [])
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
    custom_preset_ids = {c["id"] for c in state.get("custom_connectors", []) if isinstance(c, dict) and c.get("id")}
    custom = [s for s in custom if s.get("name") not in custom_preset_ids and not str(s.get("name", "")).startswith("custom_conn_")]
    enabled_custom_conns = []
    for c in state.get("custom_connectors", []):
        if not (isinstance(c, dict) and c.get("id") and state["mcp"].get(c["id"], True) and c.get("command")):
            continue
        raw_kw = [w.strip(".,;:!?()[]{}'").lower() for w in f"{c.get('name', '')} {c.get('description', '')}".split()]
        kws = []
        for w in raw_kw:
            if len(w) >= 3 and w not in kws:
                kws.append(w[:80])
            if len(kws) >= 8:
                break
        if not kws:
            kws = [str(c["id"])[:80]]
        enabled_custom_conns.append({
            "name": str(c["id"]),
            "transport": "stdio",
            "command": str(c.get("command", "")),
            "args": [str(a) for a in (c.get("args") or [])],
            "keywords": kws,
        })
    config.MCP_SERVERS = {"servers": custom + enabled_presets + enabled_custom_conns}


def sync_active_connectors(state_file: str = None) -> None:
    """Синхронизировать сохранённые включённые MCP-коннекторы в config.MCP_SERVERS (вызывается при старте Mike)."""
    with _LOCK:
        state = _load_state(state_file)
    _sync_mcp_config_from_state(state)


def get_active_rules_prompt(state_file: str = None) -> str:
    """Сформировать компактный блок активных правил и навыков для системного промпта Mike."""
    with _LOCK:
        state = _load_state(state_file)
    parts = []
    all_rules = list(RULE_PRESETS) + list(state.get("custom_rules", []))
    all_skills = list(SKILL_PRESETS) + list(state.get("custom_skills", []))
    active_rules = [r.get("content", "") for r in all_rules if state["rules"].get(r["id"]) and r.get("content")]
    if active_rules:
        parts.append("Активные правила Mike:\n" + "\n".join(active_rules))
    active_skills = [f"- {s.get('name', s['id'])}: {s.get('prompt', '')}" for s in all_skills if state["skills"].get(s["id"]) and s.get("prompt")]
    if active_skills:
        parts.append("Активные навыки:\n" + "\n".join(active_skills))
    return "\n\n".join(parts)


def _slug(prefix: str, text: str) -> str:
    raw = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in str(text or "").strip().lower()).strip("_")
    return f"{prefix}_{raw[:32] or 'custom'}"


def add_custom_skill(name: str, description: str, prompt: str, *, triggers: list = None, state_file: str = None) -> dict:
    """Добавить пользовательский навык Mike (сохраняется и сразу включается)."""
    nm = str(name or "").strip()[:80]
    pr = str(prompt or "").strip()[:2000]
    if not nm or not pr:
        return {"ok": False, "error": "Укажите название и инструкцию навыка."}
    item_id = _slug("cskill", nm)
    tr = [str(x).strip() for x in (triggers or []) if str(x).strip()][:12]
    item = {
        "id": item_id,
        "name": nm,
        "description": str(description or nm).strip()[:200],
        "triggers": tr,
        "prompt": pr,
    }
    with _LOCK:
        state = _load_state(state_file)
        state["custom_skills"] = [x for x in state["custom_skills"] if x.get("id") != item_id]
        state["custom_skills"].append(item)
        state["skills"][item_id] = True
        _save_state(state, state_file)
    return {"ok": True, "item": item}


def add_custom_rule(name: str, description: str, content: str, *, state_file: str = None) -> dict:
    """Добавить пользовательское правило MIKE.md (сохраняется и сразу включается)."""
    nm = str(name or "").strip()[:80]
    ct = str(content or "").strip()[:2000]
    if not nm or not ct:
        return {"ok": False, "error": "Укажите название и текст правила."}
    item_id = _slug("crule", nm)
    item = {
        "id": item_id,
        "name": nm,
        "description": str(description or nm).strip()[:200],
        "content": ct,
    }
    with _LOCK:
        state = _load_state(state_file)
        state["custom_rules"] = [x for x in state["custom_rules"] if x.get("id") != item_id]
        state["custom_rules"].append(item)
        state["rules"][item_id] = True
        _save_state(state, state_file)
    return {"ok": True, "item": item}


def delete_custom_item(category: str, item_id: str, *, state_file: str = None) -> dict:
    """Удалить пользовательский навык или правило."""
    cat = str(category or "").strip().lower()
    if cat not in ("skills", "rules", "mcp"):
        return {"ok": False, "error": "Удалять можно только пользовательские навыки, правила или коннекторы."}
    csec = {"skills": "custom_skills", "rules": "custom_rules", "mcp": "custom_connectors"}[cat]
    with _LOCK:
        state = _load_state(state_file)
        before = len(state[csec])
        state[csec] = [x for x in state[csec] if x.get("id") != item_id]
        state[cat].pop(item_id, None)
        if len(state[csec]) == before:
            return {"ok": False, "error": "Пользовательская запись не найдена."}
        _save_state(state, state_file)
    if cat == "mcp":
        _sync_mcp_config_from_state(state)
    return {"ok": True, "deleted": item_id}


def import_markdown_file(category: str, file_path: str, *, state_file: str = None) -> dict:
    """Импортировать навык (SKILL.md) или правило (.md/.mdc/MIKE.md) с диска."""
    cat = str(category or "").strip().lower()
    if cat not in ("skills", "rules"):
        return {"ok": False, "error": "Категория импорта должна быть skills или rules."}
    p = os.path.abspath(str(file_path or "").strip())
    if not os.path.isfile(p):
        return {"ok": False, "error": f"Файл не найден: {file_path}"}
    if os.path.getsize(p) > 65536:
        return {"ok": False, "error": "Файл превышает лимит 64 КБ."}
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read().strip()
    name = os.path.splitext(os.path.basename(p))[0]
    desc = f"Импортировано из {os.path.basename(p)}"
    body = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            fm, body = parts[1], parts[2].strip()
            for line in fm.splitlines():
                if line.lower().startswith("name:"):
                    name = line.split(":", 1)[1].strip().strip('"').strip("'") or name
                elif line.lower().startswith("description:"):
                    desc = line.split(":", 1)[1].strip().strip('"').strip("'") or desc
    if cat == "skills":
        return add_custom_skill(name, desc, body, state_file=state_file)
    return add_custom_rule(name, desc, body, state_file=state_file)


def add_custom_connector(
    name: str,
    description: str,
    command: str,
    *,
    args: list = None,
    state_file: str = None,
) -> dict:
    """Создать и добавить пользовательский MCP-коннектор (локальная команда) в каталог Mike."""
    title = str(name or "").strip()[:80]
    cmd = str(command or "").strip()
    if not title or not cmd:
        return {"ok": False, "error": "Нужно указать название коннектора и команду запуска."}
    cid = "custom_conn_" + re.sub(r"[^a-zA-Z0-9_]+", "_", title.lower()).strip("_")[:32]
    if not cid or cid == "custom_conn_":
        cid = f"custom_conn_{int(time.time())}"
    item = {
        "id": cid,
        "name": title,
        "description": str(description or "").strip()[:200] or f"Коннектор: {cmd}",
        "command": cmd,
        "args": [str(a) for a in (args or [])],
        "enabled": True,
        "custom": True,
    }
    path = state_file or _STATE_FILE
    with _LOCK:
        st = _load_state(path)
        custom_conns = st.setdefault("custom_connectors", [])
        custom_conns = [c for c in custom_conns if isinstance(c, dict) and c.get("id") != cid]
        custom_conns.append(item)
        st["custom_connectors"] = custom_conns
        st.setdefault("mcp", {})[cid] = True
        _save_state(st, path)
    _sync_mcp_config_from_state(st)
    return {"ok": True, "connector": item}


def propose_smart_extensions(
    *,
    project_root: str = "",
    recent_tasks: list = None,
    use_llm: bool = True,
    state_file: str = None,
) -> dict:
    """Майк сам анализирует проект и недавние задачи и пишет черновики 1 правила, 1 навыка и 1 коннектора."""
    cat = get_catalog(state_file=state_file)
    existing_names = set()
    for sec in ("rules", "skills", "mcp"):
        for it in (cat.get(sec) or []):
            if isinstance(it, dict) and it.get("name"):
                existing_names.add(str(it["name"]).lower())

    tasks_text = "; ".join(str(t.get("title") or t.get("goal") or t)[:80] for t in (recent_tasks or [])[:6] if t)
    has_py = bool(project_root and any(
        f.endswith(".py") for f in (os.listdir(project_root) if os.path.isdir(project_root) else [])
    ))

    proposals = []
    # Попытка сгенерировать через локальную Ollama (если доступна и включена)
    if use_llm:
        try:
            import local_llm
            st_oll = local_llm.check_ollama_status(timeout=1.5)
            if st_oll.get("available"):
                prompt = (
                    "Ты Mike — локальный ИИ-ассистент на Windows 11. Придумай 3 полезных расширения для пользователя: "
                    "1 правило (kind='rule'), 1 навык (kind='skill') и 1 локальный коннектор (kind='connector'). "
                    f"Недавние задачи: {tasks_text or 'кодинг на Python, учёба, календарь, Word/Excel'}. "
                    "Верни СТРОГО JSON-массив из 3 объектов с полями: kind, name, description, content, triggers (список для skill), command (для connector)."
                )
                raw = local_llm.chat(
                    prompt,
                    "Отвечай строго валидным JSON-массивом без Markdown-обёрток.",
                    model=local_llm.resolve_model("fast"),
                    profile="tool",
                )
                m_arr = re.search(r"\[[\s\S]*\]", str(raw or ""))
                if m_arr:
                    parsed = json.loads(m_arr.group(0))
                    if isinstance(parsed, list):
                        for p in parsed[:3]:
                            if isinstance(p, dict) and p.get("kind") in ("rule", "skill", "connector") and p.get("name"):
                                proposals.append({
                                    "kind": str(p["kind"]),
                                    "name": str(p["name"])[:80],
                                    "description": str(p.get("description") or "")[:180],
                                    "content": str(p.get("content") or p.get("description") or "")[:800],
                                    "triggers": p.get("triggers") if isinstance(p.get("triggers"), list) else [],
                                    "command": str(p.get("command") or "npx"),
                                    "args": p.get("args") if isinstance(p.get("args"), list) else [],
                                    "source": "ollama",
                                })
        except Exception:
            pass

    # Умный детерминированный фоллбэк (гарантирует качественные предложения даже без LLM)
    if len(proposals) < 3:
        fallback = [
            {
                "kind": "rule",
                "name": "Стиль кода и авто-тесты" if has_py else "Краткость и конкретика ответов",
                "description": "После каждой правки кода проверять синтаксис и запускать тесты без лишних объяснений.",
                "content": "- Всегда делай минимальные точечные правки через patch_file.\n- После изменения кода проверяй синтаксис и прогоняй тесты.\n- Не выдумывай пути и имена функций — сначала читай файл.",
                "source": "smart_heuristic",
            },
            {
                "kind": "skill",
                "name": "Утренний планёр и разбор задач",
                "description": "Собирает события календаря, карточки SM-2 и 3 главных приоритета на день в один список.",
                "content": "Проанализируй события на сегодня, карточки к повторению и открытые задачи. Выдай 3 главных приоритета на день с оценкой времени.",
                "triggers": ["план на день", "что сегодня", "приоритеты"],
                "source": "smart_heuristic",
            },
            {
                "kind": "connector",
                "name": "Локальный Git-инспектор (MCP)",
                "description": "Даёт Mike прямой доступ к истории коммитов, веткам и diff репозитория.",
                "content": "Локальный MCP-коннектор для работы с Git-репозиториями.",
                "command": "uvx",
                "args": ["mcp-server-git"],
                "source": "smart_heuristic",
            },
        ]
        have_kinds = {p["kind"] for p in proposals}
        for fb in fallback:
            if fb["kind"] not in have_kinds and fb["name"].lower() not in existing_names:
                proposals.append(fb)

    return {"ok": True, "proposals": proposals[:3]}


def apply_proposed_extension(proposal: dict, *, state_file: str = None) -> dict:
    """Записать и активировать предложенное Mike правило, навык или коннектор в 1 клик."""
    if not isinstance(proposal, dict):
        return {"ok": False, "error": "Некорректный формат предложения."}
    kind = str(proposal.get("kind") or "").strip().lower()
    name = str(proposal.get("name") or "").strip()
    desc = str(proposal.get("description") or "").strip()
    content = str(proposal.get("content") or desc).strip()
    if kind == "rule":
        return add_custom_rule(name, desc, content, state_file=state_file)
    if kind == "skill":
        return add_custom_skill(name, desc, content, triggers=proposal.get("triggers") or [], state_file=state_file)
    if kind == "connector":
        return add_custom_connector(
            name, desc, str(proposal.get("command") or "npx"), args=proposal.get("args") or [], state_file=state_file
        )
    return {"ok": False, "error": f"Неизвестный тип расширения: {kind}"}
