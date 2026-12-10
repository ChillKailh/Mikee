"""Единый мост UI для чатов, проектов, IDE, 3-уровневой памяти, расширений, активности и резервных копий."""
import os
import subprocess

import activity
import attachments
import checkpoints
import chrome_control
import agent_orchestrator
import computer_control
import study_engine
import config
import hooks
import local_llm
import multi_agent
import performance
import plugins
import skills
import tts
import vision
import catalog_presets
import hotkey_ptt
import issue_watcher
import pc_modes
import calendar_store
import pattern_learner
import recording_studio
import telegram_bridge
from workspace_store import WorkspaceStore

_STORE = None
_ACTIVITY = None


def get_store() -> WorkspaceStore:
    global _STORE
    if _STORE is None:
        _STORE = WorkspaceStore()
    return _STORE


def get_activity() -> activity.ActivityCenter:
    global _ACTIVITY
    if _ACTIVITY is None:
        _ACTIVITY = activity.ActivityCenter()
    return _ACTIVITY


def ollama_status() -> dict:
    return local_llm.check_ollama_status(timeout=2.0)


def extensions_overview() -> dict:
    plug_list = []
    try:
        plug_list = plugins.list_all()
    except Exception:
        pass
    skill_list = []
    try:
        skill_list = skills.load_all()
    except Exception:
        pass
    return {
        "plugins": plug_list,
        "skills": [
            {
                "name": s.get("name", ""),
                "triggers": s.get("triggers", []),
                "enabled": s.get("enabled", True),
                "has_grant": bool(s.get("grant")),
            }
            for s in skill_list
        ],
        "hooks": hooks.get_manager().list_hooks(),
        "hook_logs": hooks.get_manager().list_logs(30),
        "mcp_servers": (getattr(config, "MCP_SERVERS", {}) or {}).get("servers", []),
    }


def read_project_file(project_root: str, rel_path: str) -> dict:
    root = os.path.abspath(str(project_root or ""))
    target = os.path.abspath(os.path.join(root, str(rel_path or "")))
    if not os.path.isdir(root) or os.path.commonpath([root, target]) != root or not os.path.isfile(target):
        return {"ok": False, "error": "Файл проекта не найден или выходит за пределы папки проекта."}
    try:
        with open(target, encoding="utf-8", errors="replace") as f:
            content = f.read(200_000)
        return {"ok": True, "path": rel_path, "content": content}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def save_project_file(project_root: str, rel_path: str, content: str, *, explicit_consent: bool = False) -> dict:
    if not explicit_consent:
        return {"ok": False, "error": "Сохранение файла требует подтверждения пользователя."}
    root = os.path.abspath(str(project_root or ""))
    target = os.path.abspath(os.path.join(root, str(rel_path or "")))
    if not os.path.isdir(root) or os.path.commonpath([root, target]) != root:
        return {"ok": False, "error": "Путь выходит за пределы папки проекта."}
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(str(content or ""))
        hooks.get_manager().emit("on_file_edit", {"project": root, "path": rel_path}, explicit_consent=True)
        return {"ok": True, "path": rel_path}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_terminal_command(project_root: str, command: str, *, explicit_consent: bool = False) -> dict:
    if not explicit_consent:
        return {"ok": False, "error": "Запуск команды в терминале требует подтверждения пользователя."}
    root = os.path.abspath(str(project_root or os.getcwd()))
    if not os.path.isdir(root):
        return {"ok": False, "error": "Рабочая папка не найдена."}
    cmd = str(command or "").strip()
    if not cmd:
        return {"ok": False, "error": "Пустая команда."}
    try:
        res = subprocess.run(
            cmd,
            cwd=root,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {
            "ok": res.returncode == 0,
            "returncode": res.returncode,
            "stdout": (res.stdout or "")[:16000],
            "stderr": (res.stderr or "")[:8000],
        }
    except Exception as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def system_overview() -> dict:
    return {
        "assistant_name": "Mike",
        "ollama": ollama_status(),
        "performance": performance.recommend_execution_limits(),
        "tts": tts.get_tts_status(),
        "vision": {"mode": vision.get_mode(), "capturing": vision.is_capturing()},
        "network_enabled": bool(getattr(config, "NETWORK_ENABLED", True)),
        "chrome": chrome_status(),
        "theme": getattr(config, "UI_THEME", "auto"),
        "accent": getattr(config, "UI_ACCENT", "#d97757"),
    }


def inspect_file(path: str) -> dict:
    return attachments.inspect_attachment(path)


def paste_image(data_url: str) -> dict:
    save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "clipboard")
    return attachments.inspect_clipboard_image(data_url, save_dir=save_dir)


def git_info(project_root: str) -> dict:
    return checkpoints.git_overview(project_root)


def chrome_status(port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    exe = chrome_control.find_chrome_executable()
    cdp_ok = chrome_control.cdp_is_running(port=port, timeout=0.35) if exe else False
    return {
        "installed": bool(exe),
        "executable": exe,
        "network_enabled": bool(getattr(config, "NETWORK_ENABLED", True)),
        "cdp_running": cdp_ok,
        "cdp_port": int(port),
    }


def chrome_open(url: str, *, use_existing_session: bool = False, explicit_consent: bool = False) -> dict:
    res = chrome_control.open_url_in_chrome(
        str(url or "about:blank"),
        use_existing_session=bool(use_existing_session),
        explicit_consent=bool(explicit_consent),
    )
    hooks.get_manager().emit(
        "on_chrome_open",
        {"url": str(url or ""), "ok": bool(res.get("ok")), "isolated": bool(res.get("isolated", True))},
        explicit_consent=True,
    )
    return res


def build_chat_context(
    chat_id: str = None,
    project_id: str = None,
    question: str = "",
    attachments_list: list = None,
) -> dict:
    """Собрать изолированный контекст чата: инструкции проекта, 3-уровневая память, вложения и история SQLite."""
    store = get_store()
    chat = store.get_chat(str(chat_id)) if chat_id else None
    eff_project_id = project_id or (chat.get("project_id") if chat else None)
    project = store.get_project(str(eff_project_id)) if eff_project_id else None

    system_parts = []
    uname = get_user_name()
    if uname:
        system_parts.append(f"Пользователя зовут {uname}. Всегда помни его имя и обращайся к нему по имени, когда это уместно.")
    try:
        import memory as _mem_mod
        _mem_txt = (_mem_mod.as_text() or "").strip()
        if _mem_txt:
            system_parts.append("Долговременная память о пользователе:\n" + _mem_txt[:2000])
    except Exception:
        pass
    project_overrides = {}
    if project:
        if project.get("instructions"):
            system_parts.append(f"Инструкции проекта «{project.get('name', '')}»:\n{project['instructions']}")
        docs = project.get("documents") or []
        if docs:
            doc_names = ", ".join(str(d.get("name") or d.get("path") or "") for d in docs[:10] if d)
            if doc_names:
                system_parts.append(f"Документы проекта: {doc_names}")
        for mode_key, field in (("fast", "model_fast"), ("default", "model_default"), ("deep", "model_deep")):
            if project.get(field):
                project_overrides[mode_key] = project[field]

    mem_ctx = store.get_memory_context(
        project_id=eff_project_id,
        chat_id=chat_id,
    )
    if mem_ctx:
        system_parts.append(mem_ctx)
    try:
        rules_prompt = catalog_presets.get_active_rules_prompt()
        if rules_prompt:
            system_parts.append(rules_prompt[:3000])
    except Exception:
        pass
    if question:
        try:
            pb_ctx = study_engine.get_playbook_store().format_for_context(str(question), max_chars=2000)
            if pb_ctx:
                system_parts.append(pb_ctx)
        except Exception:
            pass

    att_parts = []
    for att in (attachments_list or []):
        if isinstance(att, dict):
            name = att.get("name") or "файл"
            preview = str(att.get("text_preview") or att.get("summary") or "").strip()
            if preview:
                att_parts.append(f"[Вложение: {name}]\n{preview[:2500]}")
            else:
                att_parts.append(f"[Вложение: {name} ({att.get('kind', 'file')})]")

    history = []
    if chat_id:
        msgs = store.get_messages(str(chat_id))[-13:]
        if msgs and msgs[-1].get("role") == "user" and msgs[-1].get("content", "").strip() == str(question or "").strip():
            msgs = msgs[:-1]
        for m in msgs[-12:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                history.append({"role": m["role"], "content": str(m["content"])})

    return {
        "chat": chat,
        "project": project,
        "project_id": eff_project_id,
        "model_override": (chat.get("model_override") or "") if chat else "",
        "project_overrides": project_overrides,
        "system_extra": "\n\n".join(system_parts),
        "attachments_text": "\n\n".join(att_parts),
        "history": history,
    }


def run_multi_agent(
    task: str,
    *,
    project_id: str = None,
    model: str = "",
    profile: str = None,
    runner=None,
    project_root: str = "",
    allow_edits: bool = False,
    test_command: str = "",
) -> dict:
    """Запустить динамическую мультиагентную систему Mike с учётом контекста проекта, правок, тестов и квот ресурсов."""
    ctx_info = build_chat_context(project_id=project_id, question=task)
    eff_root = str(project_root or "").strip()
    if not eff_root and isinstance(ctx_info.get("project"), dict):
        eff_root = str(ctx_info["project"].get("folder_path") or "").strip()
    coord = multi_agent.MultiAgentCoordinator(activity=get_activity(), runner=runner)
    res = coord.run_task(
        str(task or ""),
        model=str(model or "").strip() or None,
        context=ctx_info.get("system_extra", ""),
        profile=profile,
        project_root=eff_root,
        allow_edits=bool(allow_edits),
        test_command=str(test_command or ""),
    )
    hooks.get_manager().emit(
        "on_multi_agent_done",
        {"task": str(task or "")[:120], "ok": bool(res.get("ok")), "mode": res.get("execution_mode", "")},
        explicit_consent=True,
    )
    return res


def auto_remember_from_text(text: str, *, project_id: str = None, chat_id: str = None) -> list:
    """Гибридная память: автоматически извлечь устойчивые факты/предпочтения и сохранить без дублей."""
    store = get_store()
    candidates = WorkspaceStore.extract_memory_candidates(str(text or ""))
    saved = []
    scope = "project" if project_id else "global"
    scope_id = str(project_id or "")
    for item in candidates:
        fact = str(item.get("content") or item) if isinstance(item, dict) else str(item or "")
        fact = fact.strip()
        if not fact:
            continue
        rec = store.remember(fact, scope=scope, scope_id=scope_id, source="auto")
        if rec:
            saved.append(rec)
    return saved


def add_project_document(project_id: str, file_path: str) -> dict:
    """Прикрепить локальный документ к проекту (с проверкой и предпросмотром содержимого)."""
    info = attachments.inspect_attachment(str(file_path or ""))
    if not info.get("ok"):
        return info
    store = get_store()
    proj = store.add_project_document(
        str(project_id or ""),
        info.get("path") or str(file_path),
        title=info.get("name") or os.path.basename(str(file_path)),
    )
    if not proj:
        return {"ok": False, "error": "Проект не найден."}
    return {"ok": True, "project": proj, "document": info}


def remove_project_document(project_id: str, doc_path: str) -> dict:
    store = get_store()
    proj = store.remove_project_document(str(project_id or ""), str(doc_path or ""))
    return {"ok": bool(proj), "project": proj}


def chrome_cdp_launch(
    url: str = "about:blank",
    *,
    port: int = chrome_control.DEFAULT_CDP_PORT,
    use_existing_session: bool = False,
    explicit_consent: bool = False,
) -> dict:
    res = chrome_control.launch_chrome_with_cdp(
        str(url or "about:blank"),
        port=int(port),
        use_existing_session=bool(use_existing_session),
        explicit_consent=bool(explicit_consent),
    )
    hooks.get_manager().emit(
        "on_chrome_open",
        {"url": str(url or ""), "ok": bool(res.get("ok")), "cdp_port": int(port)},
        explicit_consent=True,
    )
    return res


def chrome_list_tabs(port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    return chrome_control.list_tabs(port=int(port))


def chrome_new_tab(url: str = "about:blank", *, port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    return chrome_control.new_tab(str(url or "about:blank"), port=int(port))


def chrome_activate_tab(tab_id: str, *, port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    return chrome_control.activate_tab(str(tab_id or ""), port=int(port))


def chrome_close_tab(tab_id: str, *, port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    return chrome_control.close_tab(str(tab_id or ""), port=int(port))


def chrome_navigate(tab_id: str, url: str, *, port: int = chrome_control.DEFAULT_CDP_PORT) -> dict:
    return chrome_control.navigate_tab(str(tab_id or ""), str(url or ""), port=int(port))


def chrome_extract_text(tab_id: str = "", *, port: int = chrome_control.DEFAULT_CDP_PORT, max_chars: int = 16000) -> dict:
    return chrome_control.extract_page_text(str(tab_id or ""), port=int(port), max_chars=int(max_chars))


def chrome_fill_field(
    tab_id: str,
    selector: str,
    value: str,
    *,
    port: int = chrome_control.DEFAULT_CDP_PORT,
    submit: bool = False,
    explicit_consent: bool = False,
) -> dict:
    return chrome_control.fill_form_field(
        str(tab_id or ""),
        str(selector or ""),
        str(value or ""),
        port=int(port),
        submit=bool(submit),
        explicit_consent=bool(explicit_consent),
    )


def chrome_click(
    tab_id: str,
    selector: str,
    *,
    port: int = chrome_control.DEFAULT_CDP_PORT,
    explicit_consent: bool = False,
) -> dict:
    return chrome_control.click_element(
        str(tab_id or ""),
        str(selector or ""),
        port=int(port),
        explicit_consent=bool(explicit_consent),
    )


def uia_find_controls(window_title: str = "", *, control_name: str = "", control_type: str = "", max_results: int = 30) -> dict:
    return computer_control.uia_find_controls(
        str(window_title or ""),
        control_name=str(control_name or ""),
        control_type=str(control_type or ""),
        max_results=int(max_results or 30),
    )


def uia_click_control(
    control_name: str,
    *,
    window_title: str = "",
    control_type: str = "",
    explicit_consent: bool = False,
    work_grant: bool = False,
) -> dict:
    return computer_control.uia_click_control(
        str(control_name or ""),
        window_title=str(window_title or ""),
        control_type=str(control_type or ""),
        explicit_consent=bool(explicit_consent),
        work_grant=bool(work_grant),
    )


def uia_set_text(
    control_name: str,
    text: str,
    *,
    window_title: str = "",
    explicit_consent: bool = False,
    work_grant: bool = False,
) -> dict:
    return computer_control.uia_set_text(
        str(control_name or ""),
        str(text or ""),
        window_title=str(window_title or ""),
        explicit_consent=bool(explicit_consent),
        work_grant=bool(work_grant),
    )


def handoff_status() -> dict:
    return computer_control.get_handoff().status()


def handoff_cancel(reason: str = "Отменено пользователем") -> dict:
    return computer_control.get_handoff().cancel(str(reason or "Отменено пользователем"))


def piper_catalog() -> list:
    return tts.list_piper_catalog()


def download_piper_voice(voice_id: str, *, explicit_consent: bool = False) -> dict:
    return tts.download_piper_voice(str(voice_id or ""), explicit_consent=bool(explicit_consent))


def build_repo_map(project_root: str) -> str:
    return agent_orchestrator.build_repo_map(str(project_root or ""))


def run_orchestrator(
    goal: str,
    *,
    project_id: str = None,
    project_root: str = "",
    model: str = "",
    max_steps: int = 8,
    allow_mutations: bool = False,
    test_command: str = "",
    on_event=None,
    approval_fn=None,
    chat_fn=None,
) -> dict:
    ctx_info = build_chat_context(project_id=project_id, question=goal)
    eff_root = str(project_root or "").strip()
    if not eff_root and isinstance(ctx_info.get("project"), dict):
        eff_root = str(ctx_info["project"].get("folder_path") or "").strip()
    orch = agent_orchestrator.AgentOrchestrator(
        project_root=eff_root,
        chat_fn=chat_fn,
        on_event=on_event,
        approval_fn=approval_fn,
        playbook_store=study_engine.get_playbook_store(),
        hook_manager=hooks.get_manager(),
    )
    return orch.run(
        str(goal or ""),
        model=str(model or "").strip() or None,
        system_extra=ctx_info.get("system_extra", ""),
        max_steps=int(max_steps or 8),
        allow_mutations=bool(allow_mutations),
        test_command=str(test_command or ""),
    )


def list_playbooks(category: str = None) -> list:
    return study_engine.get_playbook_store().list_all(category=category)


def save_playbook(app_or_topic: str, title: str, **kwargs) -> dict:
    return study_engine.get_playbook_store().save_playbook(app_or_topic, title, **kwargs)


def delete_playbook(playbook_id: str) -> bool:
    return study_engine.get_playbook_store().delete(str(playbook_id or ""))


def record_lesson(app_or_topic: str, problem: str, solution: str) -> dict:
    return study_engine.record_lesson(str(app_or_topic or ""), str(problem or ""), str(solution or ""))


def study_topic(topic: str, *, urls: list = None, category: str = "topic_notes", explicit_consent: bool = False, model: str = None) -> dict:
    return study_engine.study_topic(
        str(topic or ""),
        urls=urls,
        category=category,
        explicit_consent=bool(explicit_consent),
        model=model,
    )


def run_plan_and_execute(
    goal: str,
    *,
    project_id: str = None,
    project_root: str = "",
    model: str = "",
    allow_mutations: bool = False,
    test_command: str = "",
    on_event=None,
    approval_fn=None,
    chat_fn=None,
) -> dict:
    ctx_info = build_chat_context(project_id=project_id, question=goal)
    eff_root = str(project_root or "").strip()
    if not eff_root and isinstance(ctx_info.get("project"), dict):
        eff_root = str(ctx_info["project"].get("folder_path") or "").strip()
    orch = agent_orchestrator.AgentOrchestrator(
        project_root=eff_root,
        chat_fn=chat_fn,
        on_event=on_event,
        approval_fn=approval_fn,
        playbook_store=study_engine.get_playbook_store(),
        hook_manager=hooks.get_manager(),
    )
    return orch.run_plan_and_execute(
        str(goal or ""),
        model=str(model or "").strip() or None,
        allow_mutations=bool(allow_mutations),
        test_command=str(test_command or ""),
    )


def run_diagnostics() -> dict:
    """Самодиагностика окружения Mike (mike doctor): Ollama, RAM/VRAM, Chrome/CDP, UIA, Piper TTS, SQLite."""
    checks = []

    # 1. Ollama
    oll = ollama_status()
    models = oll.get("models") or []
    oll_ok = bool(oll.get("reachable")) and len(models) > 0
    checks.append({
        "id": "ollama",
        "name": "Ollama и локальные модели",
        "ok": oll_ok,
        "detail": f"Доступно моделей: {len(models)} ({', '.join(m.get('name', '') for m in models[:5])})" if oll_ok else (oll.get("error") or "Нет установленных моделей Ollama."),
        "hint": "" if oll_ok else "Запустите Ollama и проверьте OLLAMA_MODELS (ollama list).",
    })

    # 2. RAM / VRAM ResourceGuard
    guard = performance.resource_guard_check()
    res = guard["resources"]
    mem_ok = not guard["low_memory"]
    checks.append({
        "id": "resources",
        "name": "Память (RAM / VRAM)",
        "ok": mem_ok,
        "detail": f"RAM свободно {res.get('ram_available_gb', 0):.1f} / {res.get('ram_total_gb', 0):.1f} ГБ ({res.get('ram_pct', 0):.0f}%)"
        + (f", VRAM {res['vram_used_mb']}/{res['vram_total_mb']} МБ" if res.get("vram_total_mb") else ""),
        "hint": guard.get("warning", ""),
    })

    # 3. Chrome + CDP
    ch = chrome_status()
    checks.append({
        "id": "chrome",
        "name": "Google Chrome и CDP",
        "ok": bool(ch.get("installed")),
        "detail": ("Chrome найден" + (" · CDP активен" if ch.get("cdp_running") else " · CDP не запущен")) if ch.get("installed") else "Google Chrome не найден",
        "hint": "" if ch.get("installed") else "Установите Google Chrome для браузерной автоматизации.",
    })

    # 4. Windows UI Automation
    uia_ok = os.name == "nt"
    checks.append({
        "id": "uia",
        "name": "Windows UI Automation",
        "ok": uia_ok,
        "detail": "Доступен (System.Windows.Automation)" if uia_ok else "Недоступен в не-Windows окружении",
        "hint": "" if uia_ok else "Запустите Mike на Windows 11 для управления окнами через UIA.",
    })

    # 5. TTS / Piper
    tts_st = tts.get_tts_status()
    tts_ok = bool(tts_st.get("piper_available") or tts_st.get("sapi5_available"))
    checks.append({
        "id": "tts",
        "name": "Локальный голос (Piper / SAPI5)",
        "ok": tts_ok,
        "detail": f"Движок: {tts_st.get('engine')} · Piper-голосов: {len(tts_st.get('installed_piper_voices') or [])}",
        "hint": "" if tts_st.get("piper_available") else "Установите локальный голос Piper RU/EN в настройках голоса.",
    })

    # 6. Локальные базы SQLite (WorkspaceStore, ActivityCenter, PlaybookStore)
    db_ok = True
    db_err = ""
    try:
        get_store().list_projects()
        get_activity().list_tasks(limit=1)
        study_engine.get_playbook_store().list_all(limit=1)
    except Exception as exc:
        db_ok = False
        db_err = f"{type(exc).__name__}: {exc}"
    checks.append({
        "id": "sqlite",
        "name": "Локальные хранилища SQLite",
        "ok": db_ok,
        "detail": "Workspace, Activity и Playbooks в порядке" if db_ok else f"Ошибка SQLite: {db_err}",
        "hint": "" if db_ok else "Проверьте права записи в папку Mike/mike/cache.",
    })

    return {
        "ok": all(c["ok"] for c in checks if c["id"] in ("sqlite", "resources")),
        "all_green": all(c["ok"] for c in checks),
        "checks": checks,
        "isolation": probe_isolation(),
        "network_enabled": bool(getattr(config, "NETWORK_ENABLED", True)),
    }


def unload_model(model: str = None) -> dict:
    """Выгрузить текущую или указанную модель Ollama из VRAM (keep_alive=0)."""
    target = str(model or "").strip() or None
    return local_llm.unload_model(model=target)


def get_usage_stats(days: int = None) -> dict:
    d = int(days) if days not in (None, "", 0, "all") else None
    return get_store().get_usage_stats(days=d)


def get_customize_catalog() -> dict:
    return catalog_presets.get_catalog()


def toggle_preset(category: str, preset_id: str, enabled: bool) -> dict:
    return catalog_presets.toggle_preset(category, preset_id, bool(enabled))


def detect_issues() -> dict:
    return issue_watcher.detect_issues(
        ollama_info=ollama_status(),
        resources_info=performance.sample_resources(),
        recent_tasks=get_activity().list_tasks(limit=10),
        chrome_info=chrome_status(),
        catalog_info=catalog_presets.get_catalog(),
    )


def list_pc_modes() -> list:
    return pc_modes.list_modes()


def apply_pc_mode(mode_id: str, *, explicit_consent: bool = False) -> dict:
    return pc_modes.apply_mode(str(mode_id or ""), explicit_consent=bool(explicit_consent))


def virtual_desktop_action(action: str) -> dict:
    return pc_modes.virtual_desktop_action(str(action or ""))


_PTT = None


def get_ptt(on_trigger=None) -> hotkey_ptt.PushToTalkHotkey:
    global _PTT
    if _PTT is None:
        _PTT = hotkey_ptt.PushToTalkHotkey(
            hotkey=str(getattr(config, "PTT_HOTKEY", "Alt+M") or "Alt+M"),
            on_trigger=on_trigger,
        )
    elif on_trigger is not None:
        _PTT.on_trigger = on_trigger
    return _PTT


def ptt_status() -> dict:
    return get_ptt().status()


def ptt_toggle(enabled: bool, hotkey: str = None, *, on_trigger=None) -> dict:
    p = get_ptt(on_trigger=on_trigger)
    return p.start(hotkey=hotkey) if enabled else p.stop()


def save_pc_mode(mode_data: dict) -> dict:
    return pc_modes.save_mode(mode_data)


def delete_pc_mode(mode_id: str) -> dict:
    return pc_modes.delete_mode(str(mode_id or ""))


def game_trigger_status() -> dict:
    return pc_modes.get_game_trigger().status()


def game_trigger_toggle(enabled: bool, watched_exes: list = None) -> dict:
    return pc_modes.get_game_trigger().set_enabled(bool(enabled), watched_exes=watched_exes)


def bg_browser_search(query: str, *, explicit_consent: bool = False) -> dict:
    return chrome_control.background_browser_search(str(query or ""), explicit_consent=bool(explicit_consent))


def apply_issue_fix(fix_id: str, *, explicit_consent: bool = False) -> dict:
    return issue_watcher.apply_fix(str(fix_id or ""), explicit_consent=bool(explicit_consent))


def add_custom_preset(category: str, name: str, description: str, body: str, *, triggers: list = None) -> dict:
    cat = str(category or "").strip().lower()
    if cat == "skills":
        return catalog_presets.add_custom_skill(name, description, body, triggers=triggers)
    if cat == "rules":
        return catalog_presets.add_custom_rule(name, description, body)
    return {"ok": False, "error": f"Неизвестная категория: {category}"}


def delete_custom_preset(category: str, item_id: str) -> dict:
    return catalog_presets.delete_custom_item(category, item_id)


def import_preset_file(category: str, file_path: str) -> dict:
    return catalog_presets.import_markdown_file(category, file_path)


def get_effort_level() -> str:
    return local_llm.get_effort_level()


def set_effort_level(level: str) -> dict:
    return local_llm.set_effort_level(str(level or "normal"))


def run_architect_coder(
    goal: str,
    *,
    project_id: str = None,
    project_root: str = "",
    architect_model: str = "",
    coder_model: str = "",
    allow_mutations: bool = False,
    test_command: str = "",
    on_event=None,
    approval_fn=None,
    chat_fn=None,
) -> dict:
    ctx_info = build_chat_context(project_id=project_id, question=goal)
    eff_root = str(project_root or "").strip()
    if not eff_root and isinstance(ctx_info.get("project"), dict):
        eff_root = str(ctx_info["project"].get("folder_path") or "").strip()
    orch = agent_orchestrator.AgentOrchestrator(
        project_root=eff_root,
        chat_fn=chat_fn,
        on_event=on_event,
        approval_fn=approval_fn,
        playbook_store=study_engine.get_playbook_store(),
        hook_manager=hooks.get_manager(),
    )
    return orch.run_architect_coder_pipeline(
        str(goal or ""),
        architect_model=str(architect_model or "").strip() or None,
        coder_model=str(coder_model or "").strip() or None,
        allow_mutations=bool(allow_mutations),
        test_command=str(test_command or ""),
    )


# ── Календарь Mike ──────────────────────────────────────────────────────────

def calendar_list(month: str = "", event_date: str = "") -> dict:
    store = calendar_store.get_calendar_store()
    return {
        "events": store.list_events(
            month=str(month or "").strip() or None,
            event_date=str(event_date or "").strip() or None,
        ),
        "pending": store.list_pending_events(),
    }


def calendar_add(payload: dict) -> dict:
    data = payload if isinstance(payload, dict) else {}
    store = calendar_store.get_calendar_store()
    remind_val = data.get("remind_minutes_before", data.get("remind_before_min", 15))
    return store.add_event(
        title=str(data.get("title") or ""),
        event_date=str(data.get("event_date") or ""),
        start_time=str(data.get("start_time") or ""),
        end_time=str(data.get("end_time") or ""),
        description=str(data.get("description") or ""),
        category=str(data.get("category") or "general"),
        remind_minutes_before=int(remind_val or 15),
        source=str(data.get("source") or "manual"),
        recurrence_rule=str(data.get("recurrence_rule") or "none"),
    )


def calendar_delete(event_id) -> dict:
    return calendar_store.get_calendar_store().delete_event(str(event_id or ""))


def calendar_pending() -> list:
    return calendar_store.get_calendar_store().list_pending_events()


def calendar_approve_pending(pending_id) -> dict:
    return calendar_store.get_calendar_store().approve_pending_event(str(pending_id or ""))


def calendar_dismiss_pending(pending_id) -> dict:
    return calendar_store.get_calendar_store().dismiss_pending_event(str(pending_id or ""))


def calendar_digest(date_str: str = "") -> str:
    return calendar_store.get_calendar_store().get_day_digest(str(date_str or "").strip() or None)


def calendar_briefing(date_str: str = "") -> dict:
    return calendar_store.get_calendar_store().build_morning_briefing(str(date_str or "").strip() or None)


def calendar_export_ics() -> dict:
    ics = calendar_store.get_calendar_store().export_ics()
    return {"ok": True, "ics": ics, "filename": "mike_calendar.ics"}


def calendar_import_ics(ics_text: str) -> dict:
    return calendar_store.get_calendar_store().import_ics(str(ics_text or ""))


# ── Студия записи («Пары / Лекции» и «Мысли вслух») ────────────────────────

def rec_status() -> dict:
    return recording_studio.get_recording_studio().status()


def rec_start(mode: str = "lecture", include_system_audio: bool = False) -> dict:
    return recording_studio.get_recording_studio().start(
        mode=str(mode or "lecture"),
        include_system_audio=bool(include_system_audio),
    )


def rec_marker(label: str = "") -> dict:
    return recording_studio.get_recording_studio().add_marker(str(label or ""))


def rec_stop() -> dict:
    return recording_studio.get_recording_studio().stop()


def rec_process(
    audio_path: str = "",
    mode: str = "lecture",
    *,
    transcript: str = "",
    delete_audio: bool = True,
    send_to_telegram: bool = True,
    model_override: str = "",
) -> dict:
    """Расшифровать аудио (или взять готовый текст), разобрать через 9B, сохранить конспект, удалить WAV и отправить в Telegram."""
    import json

    raw_text = str(transcript or "").strip()
    markers = []
    if audio_path and os.path.isfile(audio_path):
        meta_json = os.path.splitext(audio_path)[0] + ".json"
        if os.path.isfile(meta_json):
            try:
                with open(meta_json, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                markers = meta.get("markers") or []
                if not mode:
                    mode = meta.get("mode") or "lecture"
            except Exception:
                pass
        if not raw_text:
            try:
                import lecture as _lec
                raw_text = str(_lec.transcribe_file(audio_path) or "").strip()
            except Exception as exc:
                return {"ok": False, "error": f"Не удалось расшифровать аудио: {exc}"}

    if not raw_text:
        return {"ok": False, "error": "Нет текста или аудио для разбора."}

    analysis = recording_studio.analyze_transcript(
        raw_text,
        mode=str(mode or "lecture"),
        markers=markers,
        model=str(model_override or "").strip() or None,
    )
    if not analysis.get("ok"):
        return analysis

    saved = recording_studio.save_conspect_and_cleanup(
        analysis,
        source_audio_path=audio_path,
        delete_source_after_extract=bool(delete_audio),
    )
    if not saved.get("ok"):
        return saved

    # Сохраняем важные факты в долгосрочную память Mike
    store = get_store()
    for fact in saved.get("memory_facts") or []:
        try:
            store.remember(fact, scope="global")
        except Exception:
            pass

    # Опционально отправляем готовый конспект и предложенные события в Telegram
    tg_res = {"ok": False, "skipped": True}
    if send_to_telegram:
        st = telegram_bridge.status()
        if st.get("token_configured") and st.get("paired"):
            tg_res = telegram_bridge.send_conspect_summary(
                saved["title"],
                saved["summary_md"],
                pending_events=saved.get("pending_events") or [],
            )
    saved["telegram"] = tg_res
    return saved


# ── Детектор повторяющихся задач (авто-навыки/правила) ──────────────────────

def pattern_record(text: str) -> dict:
    return pattern_learner.record_task(str(text or ""))


def pattern_suggestions() -> list:
    return pattern_learner.list_suggestions()


def pattern_promote(signature: str, name: str = "", kind: str = "skills") -> dict:
    return pattern_learner.promote_to_skill(
        str(signature or ""),
        name=str(name or ""),
        kind=str(kind or "skills"),
    )


def pattern_dismiss(signature: str) -> dict:
    return pattern_learner.dismiss_suggestion(str(signature or ""))


# ── Telegram-бот (настройка и отправка) ─────────────────────────────────────

def tg_status() -> dict:
    return telegram_bridge.status()


def tg_save_token(token: str) -> dict:
    return telegram_bridge.save_token(str(token or ""))


def tg_pair_code() -> dict:
    return telegram_bridge.generate_pair_code()


def tg_send_digest(date_str: str = "") -> dict:
    return telegram_bridge.send_daily_digest(str(date_str or "").strip() or None)


def tg_test_message() -> dict:
    return telegram_bridge.send_text("👋 Mike на связи! Уведомления, календарь и конспекты подключены.")


# ── Учёба (карточки SM-2 и рукописные заметки) ──

def study_list(deck: str = "", due_only: bool = False) -> dict:
    import study_cards
    st = study_cards.get_study_cards_store()
    return {
        "cards": st.list_cards(deck=str(deck or ""), due_only=bool(due_only)),
        "stats": st.stats(),
    }


def study_add(payload: dict) -> dict:
    import study_cards
    d = payload if isinstance(payload, dict) else {}
    return study_cards.get_study_cards_store().add_card(
        str(d.get("question") or ""),
        str(d.get("answer") or ""),
        deck=str(d.get("deck") or "Общее"),
        source_file=str(d.get("source_file") or ""),
    )


def study_review(card_id: str, quality: int) -> dict:
    import study_cards
    return study_cards.get_study_cards_store().review_card(str(card_id or ""), int(quality))


def study_delete(card_id: str) -> dict:
    import study_cards
    return study_cards.get_study_cards_store().delete_card(str(card_id or ""))


def study_generate_from_text(text: str, deck: str = "Конспект", use_llm: bool = True) -> dict:
    import study_cards
    return study_cards.generate_cards_from_text(str(text or ""), deck=str(deck or "Конспект"), use_llm=bool(use_llm))


def study_generate_from_file(path: str, deck: str = "", use_llm: bool = True) -> dict:
    import study_cards
    return study_cards.generate_cards_from_file(str(path or ""), deck=str(deck or ""), use_llm=bool(use_llm))


def study_handnotes_scan() -> dict:
    try:
        import handnotes
        cands = handnotes.find_candidates()
        return {"ok": True, "folder": handnotes.folder(), "candidates": cands}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "candidates": []}


# ── Git Worktree для изолированных правок ──

def worktree_list(project_root: str) -> dict:
    import git_worktree
    return git_worktree.list_worktrees(str(project_root or ""))


def worktree_create(project_root: str, task_slug: str = "task", base_ref: str = "HEAD") -> dict:
    import git_worktree
    return git_worktree.create_worktree(str(project_root or ""), task_slug=str(task_slug or "task"), base_ref=str(base_ref or "HEAD"))


def worktree_diff(worktree_path: str) -> dict:
    import git_worktree
    return git_worktree.worktree_diff(str(worktree_path or ""))


def worktree_discard(project_root: str, worktree_path: str) -> dict:
    import git_worktree
    return git_worktree.discard_worktree(str(project_root or ""), str(worktree_path or ""))


def worktree_merge(project_root: str, worktree_path: str, explicit_consent: bool = False) -> dict:
    import git_worktree
    return git_worktree.merge_worktree(str(project_root or ""), str(worktree_path or ""), explicit_consent=bool(explicit_consent))


# ── Офисные документы (Word, Excel, PowerShell, локальные файлы) ──

def office_read(path: str, sheet: str = "") -> dict:
    import office_tools
    p = str(path or "")
    if p.lower().endswith(".xlsx") and sheet:
        return office_tools.read_xlsx(p, sheet=str(sheet))
    return office_tools.read_local_file(p)


def office_create_docx(path: str, title: str = "", paragraphs=None, tables=None) -> dict:
    import office_tools
    return office_tools.create_docx(str(path or ""), title=str(title or ""), paragraphs=paragraphs or [], tables=tables or [])


def office_edit_docx(path: str, replace_map=None, append_paragraphs=None, append_table=None) -> dict:
    import office_tools
    return office_tools.edit_docx(str(path or ""), replace_map=replace_map, append_paragraphs=append_paragraphs, append_table=append_table)


def office_create_xlsx(path: str, sheets=None) -> dict:
    import office_tools
    return office_tools.create_xlsx(str(path or ""), sheets=sheets or {})


def office_edit_xlsx(path: str, sheet: str = "", set_cells=None, append_rows=None) -> dict:
    import office_tools
    return office_tools.edit_xlsx(str(path or ""), sheet=str(sheet or ""), set_cells=set_cells, append_rows=append_rows)


def office_write_file(path: str, content: str = "", mode: str = "write", replace_old: str = "", replace_new: str = "") -> dict:
    import office_tools
    return office_tools.write_local_file(str(path or ""), content=str(content or ""), mode=str(mode or "write"), replace_old=str(replace_old or ""), replace_new=str(replace_new or ""))


def office_run_powershell(script: str, timeout: int = 20, explicit_consent: bool = False, cwd: str = "") -> dict:
    import office_tools
    return office_tools.run_powershell(str(script or ""), timeout=int(timeout or 20), explicit_consent=bool(explicit_consent), cwd=str(cwd or "") or None)


# === v16: Словарик без ИИ, Repo Map, Фикс крашей, Экран/OCR, Выделение, VRAM HUD, Итоги дня ===

def no_ai_list() -> list:
    import no_ai_dict
    return no_ai_dict.list_entries()


def no_ai_add(trigger: str, response: str, source: str = "manual") -> dict:
    import no_ai_dict
    return no_ai_dict.add_entry(str(trigger or ""), str(response or ""), source=str(source or "manual"))


def no_ai_remove(trigger_or_key: str) -> dict:
    import no_ai_dict
    return no_ai_dict.remove_entry(str(trigger_or_key or ""))


def no_ai_stats() -> dict:
    import no_ai_dict
    return no_ai_dict.get_stats()


def pattern_promote_no_ai(signature: str, response: str = None) -> dict:
    return pattern_learner.promote_to_no_ai(str(signature or ""), response=response)


def get_repo_map(project_root: str) -> dict:
    import repo_map
    return repo_map.build_repo_map(str(project_root or ""))


def create_mike_md(project_root: str) -> dict:
    import repo_map
    return repo_map.create_default_mike_md(str(project_root or ""))


def run_project_cmd(project_root: str, command: str, timeout: int = 60) -> dict:
    import crash_fixer
    return crash_fixer.run_project_command(str(project_root or ""), str(command or ""), timeout=int(timeout or 60))


def get_last_crash(project_root: str) -> dict:
    import crash_fixer
    c = crash_fixer.get_last_crash(str(project_root or ""))
    return {"ok": bool(c), "crash": c}


def build_crash_fix_prompt(project_root: str) -> dict:
    import crash_fixer
    prompt = crash_fixer.build_fix_prompt(str(project_root or ""))
    return {"ok": bool(prompt), "prompt": prompt}


def understand_screen(prompt: str = "", capture: bool = True) -> dict:
    import vision
    return vision.understand_screen(str(prompt or ""), capture=bool(capture))


def run_selection_action(action: str, selected_text: str) -> dict:
    import selection_actions
    return selection_actions.execute_selection_action(str(action or ""), str(selected_text or ""))


def vram_snapshot(force: bool = False) -> dict:
    import vram_guard
    return vram_guard.get_resource_snapshot(force=bool(force))


def vram_unload_now() -> dict:
    import local_llm
    return local_llm.unload_model()


def vram_auto_unload_config(enabled: bool = None, idle_minutes: int = None) -> dict:
    import vram_guard
    return vram_guard.get_idle_guard().configure(enabled=enabled, idle_minutes=idle_minutes)


def get_daily_review(date_str: str = "") -> dict:
    import daily_review
    return daily_review.build_evening_review(str(date_str or "") or None)


def carry_over_events(event_ids=None, to_date: str = "") -> dict:
    import daily_review
    return daily_review.carry_over_events(event_ids or [], to_date=str(to_date or "") or None)


def get_user_name() -> str:
    return str(getattr(config, "USER_NAME", "Leon") or "Leon").strip() or "Leon"


def set_user_name(name: str) -> dict:
    clean = str(name or "").strip()[:60]
    if not clean:
        return {"ok": False, "error": "Имя не может быть пустым."}
    config.USER_NAME = clean
    try:
        import settings
        settings.save({"USER_NAME": clean})
    except Exception:
        pass
    try:
        import memory
        memory.remember(f"Пользователя зовут {clean}")
    except Exception:
        pass
    try:
        get_store().add_memory("global", f"Пользователя зовут {clean}", tags="profile,name")
    except Exception:
        pass
    return {"ok": True, "name": clean}


def suggest_extensions(project_root: str = "", use_llm: bool = True) -> dict:
    recent = []
    try:
        recent = get_activity().list_tasks(limit=8)
    except Exception:
        pass
    return catalog_presets.propose_smart_extensions(
        project_root=str(project_root or ""),
        recent_tasks=recent,
        use_llm=bool(use_llm),
    )


def apply_proposed_extension(proposal: dict) -> dict:
    return catalog_presets.apply_proposed_extension(proposal if isinstance(proposal, dict) else {})


def test_voice(sample_text: str = "") -> dict:
    """Очистить кэш TTS и сразу произнести тестовую фразу локальным голосом Джарвиса."""
    try:
        import tts
        tts.clear_cache()
        phrase = str(sample_text or "").strip() or (
            f"Системы в норме, {get_user_name()}. Локальный голос Джарвиса активен."
        )
        try:
            import voice
            voice.speak(phrase)
            return {"ok": True, "spoken": phrase, "voice_fx": bool(getattr(config, "VOICE_FX", False)), "engine": getattr(config, "TTS_ENGINE", "piper")}
        except Exception:
            chunks = list(tts.synth_chunks(phrase))
            return {"ok": bool(chunks), "spoken": phrase, "chunks": len(chunks), "voice_fx": bool(getattr(config, "VOICE_FX", False))}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def install_piper_voice(voice_id: str = "ru_RU-ruslan-medium") -> dict:
    """Скачать и активировать выбранный локальный голос Piper (только по явному нажатию пользователя)."""
    try:
        import tts
        res = tts.download_piper_voice(str(voice_id or "ru_RU-ruslan-medium"), explicit_consent=True)
        if res.get("ok"):
            short = "ruslan" if "ruslan" in str(voice_id) else ("irina" if "irina" in str(voice_id) else "dmitri")
            config.VOICE = short
            try:
                import settings
                settings.save({"VOICE": short, "VOICE_FX": True})
            except Exception:
                pass
            tts.clear_cache()
        return res
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_local_benchmark(models: list = None) -> dict:
    """Запустить локальный замер оборудования (CPU/RAM/GPU/VRAM) и установленных моделей Ollama."""
    try:
        import local_benchmark
        return local_benchmark.run_full_benchmark(models=models)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_vscode_practice(practice_dir: str, *, repeat_count: int = 1, export_skills_root: str = "", explicit_consent: bool = False) -> dict:
    """Запустить практический курс освоения VS Code/Python-проекта в разрешённой папке с объективной проверкой."""
    if not explicit_consent:
        return {"ok": False, "error": "Для запуска практического курса требуется явное подтверждение пользователя."}
    try:
        import execution_runtime
        import learning_engine

        abs_dir = os.path.abspath(str(practice_dir or "").strip())
        ctx = execution_runtime.ExecutionContext(
            mode="code",
            agent_id="learning",
            workspace_root=abs_dir,
            allowed_dirs=(abs_dir,),
            permission_scope="B",
        )
        curriculum = learning_engine.build_vscode_curriculum()
        engine = learning_engine.LearningEngine()
        report = engine.run_practice(
            curriculum,
            practice_dir=abs_dir,
            ctx=ctx,
            repeat_count=repeat_count,
            explicit_consent=True,
        )
        if report.get("ok") and export_skills_root:
            report["exported_skill"] = engine.export_skill_package(
                curriculum, report, skills_root=export_skills_root
            )
        return report
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def probe_isolation() -> dict:
    """Проверить доступные на ПК механизмы OS-изоляции (Windows Sandbox, Job Objects, AppContainer)."""
    try:
        import sandbox_probe
        return sandbox_probe.probe_isolation_capabilities()
    except Exception as exc:
        return {"subprocess_is_sandbox": False, "strong_isolation_available": False, "error": f"{type(exc).__name__}: {exc}"}


def run_local_doctor(*, include_benchmark: bool = False) -> dict:
    """Собрать полный локальный отчёт готовности устройства (железо, Ollama, голос, изоляция, БД)."""
    try:
        import local_doctor
        return local_doctor.run_doctor_report(include_benchmark=bool(include_benchmark))
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_evaluation_suite(model: str = None, *, label: str = "local_ollama") -> dict:
    """Запустить объективный набор эталонных проверок качества на выбранной установленной модели."""
    try:
        import evaluation_engine
        import local_llm

        chosen = model or local_llm.resolve_model("default")
        if not model:
            try:
                import local_benchmark
                tags = local_benchmark.list_installed_ollama_models(timeout=3.0)
                installed = tags.get("models") or []
                if installed and chosen not in installed:
                    chosen = installed[0]
            except Exception:
                pass
        eng = evaluation_engine.EvaluationEngine()

        def _ask(prompt_text: str) -> str:
            if prompt_text.startswith("INTERNAL:"):
                return "INTERNAL"
            res = local_llm.chat(
                [{"role": "user", "content": prompt_text}],
                model=chosen,
                options={"temperature": 0.1, "num_predict": 300},
                timeout=30,
            )
            return str((res.get("message") or {}).get("content") or "")

        return eng.run_suite(_ask, label=f"{label}:{chosen}")
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def run_browser_action(action: str, params: dict = None, *, explicit_consent: bool = False) -> dict:
    """Выполнить действие Browser Agent (Chrome CDP) через единый ToolRuntime и EgressManager."""
    try:
        import chrome_control
        return chrome_control.execute_browser_action(
            str(action or ""),
            params=params if isinstance(params, dict) else {},
            explicit_consent=bool(explicit_consent),
        )
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def assess_research_sources(sources: list, *, reference_year: int = None) -> dict:
    """Проверить свежесть и противоречия между найденными веб-источниками."""
    try:
        import web_tools
        return web_tools.assess_research_sources(
            sources if isinstance(sources, list) else [],
            reference_year=reference_year,
        )
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def export_audit_snapshot(out_path: str = "", *, limit: int = 100) -> dict:
    """Собрать и при указании пути экспортировать санитизированный аудит безопасности."""
    try:
        import telemetry_audit
        return telemetry_audit.export_audit_snapshot(str(out_path or ""), limit=int(limit or 100))
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def route_with_resources(
    text: str,
    *,
    text_mode: bool = True,
    manual: str = None,
    vram_free_mb: int = None,
    installed_models: list = None,
    benchmark_hint: dict = None,
) -> dict:
    """Подобрать локальный профиль модели и размер контекста с учётом VRAM и замеров (без автоскачивания)."""
    try:
        import router
        return router.route_with_resources(
            str(text or ""),
            text_mode=bool(text_mode),
            manual=manual,
            vram_free_mb=vram_free_mb,
            installed_models=installed_models,
            benchmark_hint=benchmark_hint,
        )
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def rollback_learning_skill(
    app_id: str,
    target_version: int,
    *,
    skills_root: str,
    explicit_consent: bool = False,
) -> dict:
    """Откатить экспортированный SKILL.md к указанной версии (fail-closed без явного согласия)."""
    if not explicit_consent:
        return {"ok": False, "error": "Для отката версии SKILL.md требуется явное подтверждение пользователя."}
    if not str(skills_root or "").strip():
        return {"ok": False, "error": "Не указан каталог skills_root."}
    try:
        import learning_engine
        engine = learning_engine.LearningEngine()
        return engine.rollback_skill_version(
            str(app_id or "").strip(),
            int(target_version),
            skills_root=os.path.abspath(str(skills_root).strip()),
        )
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _get_self_improvement_engine(repo_root: str = "", state_dir: str = ""):
    import self_improvement
    import paths

    root = os.path.abspath(str(repo_root).strip()) if str(repo_root or "").strip() else os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..")
    )
    sdir = os.path.abspath(str(state_dir).strip()) if str(state_dir or "").strip() else os.path.join(
        paths.DATA_DIR, "self_improvement"
    )
    return self_improvement.SelfImprovementEngine(root, state_dir=sdir)


def list_self_improvement_proposals(repo_root: str = "", *, state_dir: str = "") -> dict:
    """Вернуть список предложений безопасного самоулучшения."""
    try:
        eng = _get_self_improvement_engine(repo_root=repo_root, state_dir=state_dir)
        return {"ok": True, "repo_root": eng.repo_root, "proposals": eng.list_proposals()}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def create_self_improvement_proposal(
    title: str,
    defect_summary: str,
    target_files: list,
    *,
    rationale: str = "",
    repo_root: str = "",
    state_dir: str = "",
) -> dict:
    """Создать предложение самоулучшения (защищённые файлы безопасности отклоняются fail-closed)."""
    try:
        eng = _get_self_improvement_engine(repo_root=repo_root, state_dir=state_dir)
        files = [str(f).strip() for f in (target_files or []) if str(f).strip()]
        return eng.create_proposal(
            title=str(title or "").strip(),
            defect_summary=str(defect_summary or "").strip(),
            target_files=files,
            rationale=str(rationale or "").strip(),
        )
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def apply_self_improvement_proposal(
    proposal_id: str,
    *,
    repo_root: str = "",
    state_dir: str = "",
    explicit_consent: bool = False,
) -> dict:
    """Применить проверенное предложение самоулучшения (только с явным согласием)."""
    if not explicit_consent:
        return {"ok": False, "error": "Для применения предложения самоулучшения требуется явное согласие пользователя."}
    try:
        eng = _get_self_improvement_engine(repo_root=repo_root, state_dir=state_dir)
        return eng.apply_proposal(str(proposal_id or "").strip(), explicit_consent=True)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def rollback_self_improvement_proposal(
    proposal_id: str,
    *,
    repo_root: str = "",
    state_dir: str = "",
    explicit_consent: bool = False,
) -> dict:
    """Откатить применённое предложение самоулучшения из резервной копии (только с явным согласием)."""
    if not explicit_consent:
        return {"ok": False, "error": "Для отката предложения самоулучшения требуется явное согласие пользователя."}
    try:
        eng = _get_self_improvement_engine(repo_root=repo_root, state_dir=state_dir)
        return eng.rollback_proposal(str(proposal_id or "").strip())
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def get_acceptance_status(report_json_path: str = "", *, requirements_path: str = "") -> dict:
    """Собрать честную сводку статусов матрицы требований и (при наличии) валидацию windows_acceptance_report.json."""
    try:
        import json
        import re
        import importlib.util

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        req_file = os.path.abspath(requirements_path) if str(requirements_path or "").strip() else os.path.join(
            repo_root, "docs", "MIkee-requirements.md"
        )
        rep_file = os.path.abspath(report_json_path) if str(report_json_path or "").strip() else os.path.join(
            repo_root, "windows_acceptance_report.json"
        )

        status_counts = {
            "Integration Tested": 0,
            "Ready for Local Verification": 0,
            "Windows Verified": 0,
            "Hardware Verified": 0,
            "Completed": 0,
        }
        requirements = []
        if os.path.isfile(req_file):
            with open(req_file, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"^\|\s*\*\*([A-Z0-9_-]+)\*\*\s*\|", line)
                    if not m:
                        continue
                    cols = [c.strip() for c in line.strip().strip("|").split("|")]
                    if len(cols) >= 7:
                        req_id = m.group(1)
                        raw_status = cols[6]
                        matched = "Other"
                        for key in status_counts:
                            if f"**{key}**" in raw_status or raw_status.startswith(key):
                                status_counts[key] += 1
                                matched = key
                                break
                        requirements.append({"id": req_id, "status": matched})

        report_validation = {"present": False, "path": rep_file}
        if os.path.isfile(rep_file):
            apply_mod_path = os.path.join(repo_root, "Mike", "tests", "apply_acceptance_report.py")
            spec = importlib.util.spec_from_file_location("apply_acceptance_report", apply_mod_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with open(rep_file, encoding="utf-8") as f:
                payload = json.load(f)
            val = mod.validate_acceptance_report(payload)
            err_msg = str(val.get("error") or "").strip()
            verdict_lbl = (
                "Hardware Verified" if val.get("hardware_verified")
                else ("Windows Verified" if val.get("ok") else "")
            )
            report_validation = {
                "present": True,
                "path": rep_file,
                "valid": bool(val.get("ok")),
                "verdict": verdict_lbl,
                "errors": [err_msg] if err_msg else [],
                "updates": val.get("eligible_updates") or {},
            }

        return {
            "ok": True,
            "requirements_file": req_file,
            "total_requirements": len(requirements),
            "status_counts": status_counts,
            "requirements": requirements,
            "report_validation": report_validation,
            "windows_command": r".\Mike\installer\verify_windows.ps1",
        }
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
