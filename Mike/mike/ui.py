"""Окно Mike на pywebview. Окно скрыто, пока его не попросят открыть."""
import ctypes
import json
import os
import shutil
import subprocess
import threading
import webbrowser

import webview

import config
import workspace_bridge

HERE = os.path.dirname(os.path.abspath(__file__))

OVERLAY_W, OVERLAY_H = 440, 78
OFFSCREEN_X = -10000
OVERLAY_STATES = config.OVERLAY_STATES
OVERLAY_BG = "#20201f"
# цвет тонкой рамки плашки (Windows 11 рисует её сама, со сглаженными скруглёнными углами)
OVERLAY_BORDER = {"listening": (217, 119, 87), "thinking": (212, 163, 98), "speaking": (120, 184, 138)}
DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND, DWMWA_BORDER_COLOR = 33, 2, 34
GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
HWND_TOPMOST = -1
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040


def _user32():
    """user32 с явными типами аргументов (иначе 64-битные дескрипторы теряются)."""
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.SetWindowPos.restype = wintypes.BOOL
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetDpiForWindow.argtypes = [wintypes.HWND]
    return u


def _dwm_set(hwnd: int, attr: int, value: int):
    """Атрибут окна DWM (скругление углов, цвет рамки). На Windows 10 просто ничего не делает."""
    try:
        from ctypes import wintypes
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        v = ctypes.c_uint(value)
        dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
    except Exception:
        pass


RUNNABLE_EXT = {".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
                ".msi", ".msp", ".lnk", ".url", ".scr", ".hta", ".cpl", ".jar", ".reg", ".pif", ".appref-ms", ".py", ".pyw"}
HISTORY_FILE = os.path.join(HERE, "history.json")
GEOMETRY_FILE = os.path.join(HERE, "cache", "window.json")
HISTORY_KEEP = 500  # сколько последних сообщений хранить


class Api:
    """Функции, которые окно приложения вызывает из JavaScript (window.pywebview.api.*)."""

    def __init__(self, ui):
        self._ui = ui

    def _authorize_action(self, kind, arg=None):
        return bool(self._ui.on_action and self._ui.on_action(str(kind), arg))

    def send_text(self, text):
        if self._ui.on_text:
            threading.Thread(target=self._ui.on_text, args=(str(text),), daemon=True).start()
        return True

    def dictate(self):
        if not self._authorize_action("voice_dictate"):
            return False
        if self._ui.on_dictate:
            threading.Thread(target=self._ui.on_dictate, daemon=True).start()
        return True

    def ptt_hold_start(self):
        if self._ui.on_ptt_start:
            return self._ui.on_ptt_start()
        return {"ok": False, "error": "Голосовой ввод недоступен"}

    def ptt_hold_stop(self):
        if self._ui.on_ptt_stop:
            return self._ui.on_ptt_stop()
        return {"ok": False, "text": "", "error": "Голосовой ввод недоступен"}

    def ws_hotkey_status(self):
        if self._ui.on_hotkey_status:
            return self._ui.on_hotkey_status()
        return {"ok": True, "hotkeys": {}}

    def clear_history(self):
        if not self._authorize_action("clear_history"):
            return False
        self._ui.clear_history()
        if self._ui.on_clear_history:
            self._ui.on_clear_history()
        return True

    def stop(self):
        """Кнопка на плашке и в окне: «стоп» — Mike замолкает, «отмена» — перестаёт слушать и возвращает контроль."""
        try:
            workspace_bridge.handoff_cancel("Остановлено пользователем")
        except Exception:
            pass
        if self._ui.on_stop:
            self._ui.on_stop()
        return True

    def quick_ask(self, text):
        """Быстрый чат (Ctrl+Alt+Q): вопрос текстом — ответ прямо в маленьком окне."""
        text = str(text or "").strip()
        if not text or not self._ui.on_quick:
            return ""
        return self._ui.on_quick(text) or ""

    def quick_hide(self):
        self._ui.quick_hide()
        return True

    def quick_open_main(self):
        self._ui.quick_hide()
        self._ui.show()
        return True

    def set_effort(self, level):
        """Усилие модели для обычных вопросов: auto / low / medium / high / xhigh / max."""
        if self._ui.on_effort:
            self._ui.on_effort(str(level))
        return True

    def set_mode(self, mode):
        """auto / fast / default / deep — переключатель модели в окне."""
        if self._ui.on_mode and mode in ("auto", "fast", "default", "deep"):
            self._ui.on_mode(None if mode == "auto" else mode)
        return True

    def get_settings(self):
        return self._ui.on_get_settings() if self._ui.on_get_settings else []

    def save_settings(self, changes):
        """Возвращает {"restart": bool} — нужен ли перезапуск для применения."""
        if not self._ui.on_save_settings or not isinstance(changes, dict):
            return {"restart": False}
        if not self._authorize_action("settings_save", sorted(str(key) for key in changes)):
            return {"restart": False, "error": "Настройки не сохранены: требуется разрешение пользователя."}
        try:
            result = self._ui.on_save_settings(changes)
        except (ValueError, TypeError) as exc:
            return {"restart": False, "error": str(exc)[:300]}
        if isinstance(result, dict):
            return result
        return {"restart": bool(result)}

    def home(self):
        """Главный экран: данные всех виджетов."""
        return self._ui.on_home() if self._ui.on_home else {}

    def overview(self):
        """Данные для панели «Возможности»: команды, навыки, напоминания, память, заметки."""
        return self._ui.on_overview() if self._ui.on_overview else {}

    def action(self, kind, arg=None):
        """Действия из панели: удалить навык, отменить напоминание, забыть факт."""
        if self._ui.on_action:
            return self._ui.on_action(str(kind), arg)
        return False

    def code_info(self):
        return self._ui.on_code_info() if self._ui.on_code_info else {}

    def open_url(self, url):
        """Ссылка из ответа — в браузере (только http/https)."""
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            if not self._authorize_action("open_url", url):
                return False
            webbrowser.open(url)
        return True

    def open_path(self, path):
        """Файл или папка проекта: в VS Code, если он установлен, иначе — программой Windows."""
        if not isinstance(path, str) or not os.path.exists(path):
            return False
        if not self._authorize_action("open_path", path):
            return False
        code_cli = shutil.which("code")
        # исполняемое не запускаем: окно только показывает файлы (защита, если в окно попадёт чужой код)
        if os.path.isfile(path) and os.path.splitext(path)[1].lower() in RUNNABLE_EXT:
            if not code_cli:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
                return True
            subprocess.Popen([code_cli, "-g", path], creationflags=subprocess.CREATE_NO_WINDOW)
            return True
        try:
            if code_cli:
                subprocess.Popen([code_cli, "-g", path] if os.path.isfile(path) else [code_cli, path],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.startfile(path)
            return True
        except OSError as e:
            print("открыть:", e)
            return False

    def code_action(self, kind, arg=None):
        """Режим «Код»: send, stop, new_session, project, pick_folder, mode, model, approve, dictate."""
        if not self._ui.on_code_action:
            return {}
        if kind in ("send", "dictate", "pick_folder"):   # долгие действия — в фоне, окно не подвисает
            threading.Thread(target=self._ui.on_code_action, args=(str(kind), arg), daemon=True).start()
            return self._ui.on_code_info() if self._ui.on_code_info else {}
        return self._ui.on_code_action(str(kind), arg)

    def restart(self):
        if not self._authorize_action("app_restart"):
            return False
        if self._ui.on_restart:
            threading.Thread(target=self._ui.on_restart, daemon=True).start()
        return True

    # ---------- Расширенный мост рабочего пространства Mike ----------

    def ws_system_overview(self):
        return workspace_bridge.system_overview()

    def ws_list_chats(self, category=None, project_id=None, include_archived=False, search=""):
        return workspace_bridge.get_store().list_chats(
            category=category, project_id=project_id, include_archived=bool(include_archived), search=search or ""
        )

    def ws_create_chat(self, title="Новый чат", category="normal", project_id=None, model_override="", mode="auto"):
        return workspace_bridge.get_store().create_chat(
            title=title, category=category, project_id=project_id, model_override=model_override, mode=mode
        )

    def ws_get_chat(self, chat_id):
        store = workspace_bridge.get_store()
        chat = store.get_chat(str(chat_id))
        if not chat:
            return None
        chat["messages"] = store.get_messages(str(chat_id))
        return chat

    def ws_update_chat(self, chat_id, fields):
        if not isinstance(fields, dict):
            return None
        return workspace_bridge.get_store().update_chat(str(chat_id), **fields)

    def ws_delete_chat(self, chat_id):
        return workspace_bridge.get_store().delete_chat(str(chat_id))

    def ws_add_message(self, chat_id, role, content, attachments_list=None, model_used="", stopped=False):
        return workspace_bridge.get_store().add_message(
            str(chat_id), str(role), str(content or ""),
            attachments=attachments_list or [], model_used=str(model_used or ""), stopped=bool(stopped),
        )

    def ws_edit_message(self, message_id, new_content):
        return workspace_bridge.get_store().edit_message(str(message_id), str(new_content or ""))

    def ws_branch_chat(self, chat_id, message_id):
        return workspace_bridge.get_store().branch_chat_from(str(chat_id), str(message_id))

    def ws_search_messages(self, query, project_id=None, category=None):
        return workspace_bridge.get_store().search_messages(str(query or ""), project_id=project_id, category=category)

    def ws_export_chat(self, chat_id, fmt="markdown"):
        return workspace_bridge.get_store().export_chat(str(chat_id), fmt=str(fmt or "markdown"))

    def ws_list_projects(self, include_archived=False):
        return workspace_bridge.get_store().list_projects(include_archived=bool(include_archived))

    def ws_create_project(self, payload):
        data = payload if isinstance(payload, dict) else {}
        return workspace_bridge.get_store().create_project(
            data.get("name", "Проект"),
            description=data.get("description", ""),
            folder_path=data.get("folder_path", ""),
            instructions=data.get("instructions", ""),
            model_fast=data.get("model_fast", ""),
            model_default=data.get("model_default", ""),
            model_deep=data.get("model_deep", ""),
        )

    def ws_get_project(self, project_id):
        return workspace_bridge.get_store().get_project(str(project_id))

    def ws_update_project(self, project_id, fields):
        if not isinstance(fields, dict):
            return None
        return workspace_bridge.get_store().update_project(str(project_id), **fields)

    def ws_delete_project(self, project_id):
        return workspace_bridge.get_store().delete_project(str(project_id))

    def ws_project_tree(self, project_id):
        return workspace_bridge.get_store().get_project_tree(str(project_id))

    def ws_list_memory(self, scope=None, scope_id=None, query=""):
        return workspace_bridge.get_store().list_memory(scope=scope, scope_id=scope_id, query=query or "")

    def ws_remember(self, content, scope="global", scope_id=""):
        return workspace_bridge.get_store().remember(str(content or ""), scope=scope, scope_id=scope_id or "")

    def ws_update_memory(self, item_id, content):
        return workspace_bridge.get_store().update_memory(str(item_id), str(content or ""))

    def ws_delete_memory(self, item_id):
        return workspace_bridge.get_store().delete_memory(str(item_id))

    def ws_clear_memory(self, scope=None, scope_id=None):
        if not self._authorize_action("clear_history"):
            return 0
        return workspace_bridge.get_store().clear_memory(scope=scope, scope_id=scope_id)

    def ws_inspect_attachment(self, path):
        return workspace_bridge.inspect_file(str(path or ""))

    def ws_paste_image(self, data_url):
        return workspace_bridge.paste_image(str(data_url or ""))

    def ws_capture_screenshot(self, region=None):
        import vision as _vision
        shot = _vision.capture_screenshot_file(region=region)
        if not shot.get("ok"):
            return shot
        att = workspace_bridge.inspect_file(str(shot.get("path") or ""))
        if isinstance(att, dict) and not att.get("error"):
            att["ok"] = True
            att["active_window"] = shot.get("active_window", "")
            return att
        return shot

    def ws_read_project_file(self, project_root, rel_path):
        return workspace_bridge.read_project_file(str(project_root or ""), str(rel_path or ""))

    def ws_save_project_file(self, project_root, rel_path, content):
        ok = self._authorize_action("settings_save", [str(rel_path or "")])
        return workspace_bridge.save_project_file(str(project_root or ""), str(rel_path or ""), str(content or ""), explicit_consent=ok)

    def ws_run_terminal(self, project_root, command):
        ok = self._authorize_action("code_terminal", str(command or ""))
        return workspace_bridge.run_terminal_command(str(project_root or ""), str(command or ""), explicit_consent=ok)

    def ws_git_overview(self, project_root):
        return workspace_bridge.git_info(str(project_root or ""))

    def ws_checkpoints(self, project_root):
        return workspace_bridge.checkpoints.list_checkpoints(str(project_root or ""))

    def ws_create_checkpoint(self, project_root, label="Контрольная точка"):
        return workspace_bridge.checkpoints.create_checkpoint(str(project_root or ""), str(label or "Контрольная точка"))

    def ws_diff_checkpoint(self, checkpoint_id):
        return workspace_bridge.checkpoints.diff_checkpoint(str(checkpoint_id or ""))

    def ws_restore_checkpoint(self, checkpoint_id):
        ok = self._authorize_action("settings_save", [str(checkpoint_id or "")])
        return workspace_bridge.checkpoints.restore_checkpoint(str(checkpoint_id or ""), explicit_consent=ok)

    def ws_extensions_overview(self):
        return workspace_bridge.extensions_overview()

    def ws_toggle_plugin(self, name, enabled):
        return workspace_bridge.plugins.set_enabled(str(name or ""), bool(enabled))

    def ws_toggle_hook(self, hook_id, enabled):
        return workspace_bridge.hooks.get_manager().set_enabled(str(hook_id or ""), bool(enabled))

    def ws_activity_list(self, status=None):
        return workspace_bridge.get_activity().list_tasks(status=status)

    def ws_activity_action(self, task_id, action):
        act = workspace_bridge.get_activity()
        tid = str(task_id or "")
        if action == "pause":
            return act.pause_task(tid)
        if action == "resume":
            return act.resume_task(tid)
        if action == "cancel":
            return act.cancel_task(tid)
        if action == "confirm":
            return act.confirm_task(tid, approved=True)
        if action == "reject":
            return act.confirm_task(tid, approved=False)
        return None

    def ws_export_backup(self, path):
        return workspace_bridge.get_store().export_bundle(str(path or ""))

    def ws_import_backup(self, path):
        ok = self._authorize_action("settings_save", [str(path or "")])
        if not ok:
            return {"ok": False, "error": "Требуется подтверждение пользователя."}
        return workspace_bridge.get_store().import_bundle(str(path or ""))

    def ws_vision_toggle(self, start=False):
        if start:
            return workspace_bridge.vision.start_capture("continuous", manual_consent=True)
        return workspace_bridge.vision.stop_capture()

    def ws_send_chat(self, chat_id, text, project_id=None, model_override="", attachments_list=None):
        """Отправить сообщение в конкретный чат с учётом проекта, 3-уровневой памяти, вложений и модели."""
        try:
            workspace_bridge.pattern_record(str(text or ""))
        except Exception:
            pass
        payload = {
            "chat_id": str(chat_id or ""),
            "text": str(text or ""),
            "project_id": str(project_id) if project_id else None,
            "model_override": str(model_override or ""),
            "attachments": attachments_list if isinstance(attachments_list, list) else [],
        }
        if self._ui.on_ws_chat:
            threading.Thread(target=self._ui.on_ws_chat, args=(payload,), daemon=True).start()
            return {"ok": True, "queued": True}
        if self._ui.on_text:
            threading.Thread(target=self._ui.on_text, args=(payload["text"],), daemon=True).start()
            return {"ok": True, "queued": True}
        return {"ok": False, "error": "Обработчик чата не подключён."}

    def ws_run_multi_agent(self, task, project_id=None, model=""):
        """Запустить динамическую мультиагентную систему Mike."""
        return workspace_bridge.run_multi_agent(
            str(task or ""),
            project_id=str(project_id) if project_id else None,
            model=str(model or ""),
        )

    def ws_chrome_status(self):
        return workspace_bridge.chrome_status()

    def ws_chrome_open(self, url, use_existing_session=False):
        consent = self._authorize_action("settings_save", [str(url or "")]) if use_existing_session else False
        return workspace_bridge.chrome_open(
            str(url or "about:blank"),
            use_existing_session=bool(use_existing_session),
            explicit_consent=consent,
        )

    def ws_chrome_cdp_launch(self, url="about:blank", port=9222, use_existing_session=False):
        consent = self._authorize_action("settings_save", [str(url or "")]) if use_existing_session else False
        return workspace_bridge.chrome_cdp_launch(
            str(url or "about:blank"),
            port=int(port or 9222),
            use_existing_session=bool(use_existing_session),
            explicit_consent=consent,
        )

    def ws_chrome_tabs(self, port=9222):
        return workspace_bridge.chrome_list_tabs(port=int(port or 9222))

    def ws_chrome_new_tab(self, url="about:blank", port=9222):
        return workspace_bridge.chrome_new_tab(str(url or "about:blank"), port=int(port or 9222))

    def ws_chrome_activate_tab(self, tab_id, port=9222):
        return workspace_bridge.chrome_activate_tab(str(tab_id or ""), port=int(port or 9222))

    def ws_chrome_close_tab(self, tab_id, port=9222):
        return workspace_bridge.chrome_close_tab(str(tab_id or ""), port=int(port or 9222))

    def ws_chrome_navigate(self, tab_id, url, port=9222):
        return workspace_bridge.chrome_navigate(str(tab_id or ""), str(url or ""), port=int(port or 9222))

    def ws_chrome_extract_text(self, tab_id="", port=9222):
        return workspace_bridge.chrome_extract_text(str(tab_id or ""), port=int(port or 9222))

    def ws_chrome_fill_field(self, tab_id, selector, value, port=9222, submit=False):
        consent = self._authorize_action("settings_save", [str(selector or "")])
        return workspace_bridge.chrome_fill_field(
            str(tab_id or ""),
            str(selector or ""),
            str(value or ""),
            port=int(port or 9222),
            submit=bool(submit),
            explicit_consent=consent,
        )

    def ws_chrome_click(self, tab_id, selector, port=9222):
        consent = self._authorize_action("settings_save", [str(selector or "")])
        return workspace_bridge.chrome_click(
            str(tab_id or ""),
            str(selector or ""),
            port=int(port or 9222),
            explicit_consent=consent,
        )


    def ws_uia_find(self, window_title="", control_name="", control_type="", max_results=30):
        return workspace_bridge.uia_find_controls(
            str(window_title or ""),
            control_name=str(control_name or ""),
            control_type=str(control_type or ""),
            max_results=int(max_results or 30),
        )

    def ws_uia_click(self, control_name, window_title="", control_type=""):
        consent = self._authorize_action("settings_save", [str(control_name or "")])
        return workspace_bridge.uia_click_control(
            str(control_name or ""),
            window_title=str(window_title or ""),
            control_type=str(control_type or ""),
            explicit_consent=consent,
        )

    def ws_uia_set_text(self, control_name, text, window_title=""):
        consent = self._authorize_action("settings_save", [str(control_name or "")])
        return workspace_bridge.uia_set_text(
            str(control_name or ""),
            str(text or ""),
            window_title=str(window_title or ""),
            explicit_consent=consent,
        )

    def ws_handoff_status(self):
        return workspace_bridge.handoff_status()

    def ws_handoff_cancel(self, reason="Отменено пользователем"):
        return workspace_bridge.handoff_cancel(str(reason or "Отменено пользователем"))

    def ws_piper_catalog(self):
        return workspace_bridge.piper_catalog()

    def ws_download_piper_voice(self, voice_id):
        consent = self._authorize_action("settings_save", [str(voice_id or "")])
        return workspace_bridge.download_piper_voice(str(voice_id or ""), explicit_consent=consent)

    def ws_repo_map(self, project_root):
        return workspace_bridge.build_repo_map(str(project_root or ""))

    def ws_run_orchestrator(self, goal, project_id=None, project_root="", model="", allow_mutations=False, test_command=""):
        consent = self._authorize_action("settings_save", [str(goal or "")[:120]]) if allow_mutations else False
        return workspace_bridge.run_orchestrator(
            str(goal or ""),
            project_id=project_id,
            project_root=str(project_root or ""),
            model=str(model or ""),
            allow_mutations=bool(consent),
            test_command=str(test_command or ""),
            on_event=self._ui.code_event,
        )

    def ws_playbooks(self, category=None):
        return workspace_bridge.list_playbooks(category=category)

    def ws_save_playbook(self, app_or_topic, title, summary="", steps=None, shortcuts=None, pitfalls=None, category="app_playbook"):
        return workspace_bridge.save_playbook(
            str(app_or_topic or ""),
            str(title or ""),
            summary=str(summary or ""),
            steps=list(steps or []),
            shortcuts=list(shortcuts or []),
            pitfalls=list(pitfalls or []),
            category=str(category or "app_playbook"),
        )

    def ws_delete_playbook(self, playbook_id):
        return workspace_bridge.delete_playbook(str(playbook_id or ""))

    def ws_record_lesson(self, app_or_topic, problem, solution):
        return workspace_bridge.record_lesson(str(app_or_topic or ""), str(problem or ""), str(solution or ""))

    def ws_study_topic(self, topic, urls=None, category="topic_notes"):
        consent = self._authorize_action("settings_save", [str(topic or "")[:120]])
        return workspace_bridge.study_topic(
            str(topic or ""),
            urls=list(urls or []),
            category=str(category or "topic_notes"),
            explicit_consent=consent,
        )

    def ws_run_vscode_practice(self, practice_dir, repeat_count=1, export_skills_root="", explicit_consent=False):
        """Запустить практический курс VS Code в разрешённой папке с объективной проверкой."""
        import workspace_bridge as _wb
        return _wb.run_vscode_practice(
            practice_dir,
            repeat_count=repeat_count,
            export_skills_root=export_skills_root,
            explicit_consent=bool(explicit_consent),
        )

    def ws_run_local_benchmark(self, models=None):
        """Запустить локальный benchmark оборудования и установленных моделей Ollama."""
        import workspace_bridge as _wb
        return _wb.run_local_benchmark(models=models)

    def ws_probe_isolation(self):
        """Проверить доступные механизмы OS-изоляции для недоверенного кода."""
        import workspace_bridge as _wb
        return _wb.probe_isolation()

    def ws_run_evaluation_suite(self, model=None, label="local_ollama"):
        """Запустить объективный набор эталонных проверок качества."""
        import workspace_bridge as _wb
        return _wb.run_evaluation_suite(model=model, label=label)

    def ws_run_local_doctor(self, include_benchmark=False):
        """Собрать полный локальный отчёт готовности устройства."""
        import workspace_bridge as _wb
        return _wb.run_local_doctor(include_benchmark=bool(include_benchmark))

    def ws_diagnostics(self):
        return workspace_bridge.run_diagnostics()

    def ws_unload_model(self, model=None):
        return workspace_bridge.unload_model(model=model)

    def ws_usage_stats(self, days=None):
        return workspace_bridge.get_usage_stats(days=days)

    def ws_get_issues(self):
        return workspace_bridge.detect_issues()

    def ws_get_customize_catalog(self):
        return workspace_bridge.get_customize_catalog()

    def ws_toggle_preset(self, category, preset_id, enabled):
        return workspace_bridge.toggle_preset(str(category or ""), str(preset_id or ""), bool(enabled))

    def ws_list_pc_modes(self):
        return workspace_bridge.list_pc_modes()

    def ws_apply_pc_mode(self, mode_id):
        consent = self._authorize_action("settings_save", [str(mode_id or "")])
        return workspace_bridge.apply_pc_mode(str(mode_id or ""), explicit_consent=bool(consent))

    def ws_virtual_desktop(self, action):
        return workspace_bridge.virtual_desktop_action(str(action or ""))

    def ws_save_pc_mode(self, mode_data):
        return workspace_bridge.save_pc_mode(dict(mode_data or {}))

    def ws_delete_pc_mode(self, mode_id):
        return workspace_bridge.delete_pc_mode(str(mode_id or ""))

    def ws_game_trigger_status(self):
        return workspace_bridge.game_trigger_status()

    def ws_game_trigger_toggle(self, enabled, watched_exes=None):
        return workspace_bridge.game_trigger_toggle(bool(enabled), watched_exes=watched_exes)

    def ws_ptt_status(self):
        return workspace_bridge.ptt_status()

    def ws_ptt_toggle(self, enabled, hotkey=None):
        return workspace_bridge.ptt_toggle(bool(enabled), hotkey=hotkey, on_trigger=self._ui.on_dictate)

    def ws_bg_browser_search(self, query):
        consent = self._authorize_action("settings_save", [str(query or "")[:120]])
        return workspace_bridge.bg_browser_search(str(query or ""), explicit_consent=bool(consent))

    def ws_apply_issue_fix(self, fix_id):
        consent = self._authorize_action("settings_save", [str(fix_id or "")[:80]])
        return workspace_bridge.apply_issue_fix(str(fix_id or ""), explicit_consent=bool(consent))

    def ws_add_custom_preset(self, category, name, description, body, triggers=None):
        return workspace_bridge.add_custom_preset(category, name, description, body, triggers=triggers)

    def ws_delete_custom_preset(self, category, item_id):
        return workspace_bridge.delete_custom_preset(category, item_id)

    def ws_import_preset_file(self, category, file_path):
        return workspace_bridge.import_preset_file(category, file_path)

    def ws_get_effort(self):
        return {"effort": workspace_bridge.get_effort_level()}

    def ws_set_effort(self, level):
        return workspace_bridge.set_effort_level(str(level or "normal"))

    def ws_run_architect_coder(self, goal, project_id=None, project_root="", architect_model="", coder_model="", allow_mutations=False, test_command=""):
        consent = self._authorize_action("settings_save", [str(goal or "")[:120]]) if allow_mutations else False
        return workspace_bridge.run_architect_coder(
            str(goal or ""),
            project_id=project_id,
            project_root=str(project_root or ""),
            architect_model=str(architect_model or ""),
            coder_model=str(coder_model or ""),
            allow_mutations=bool(consent),
            test_command=str(test_command or ""),
            on_event=self._ui.code_event,
        )

    def ws_run_plan_and_execute(self, goal, project_id=None, project_root="", model="", allow_mutations=False, test_command=""):
        consent = self._authorize_action("settings_save", [str(goal or "")[:120]]) if allow_mutations else False
        return workspace_bridge.run_plan_and_execute(
            str(goal or ""),
            project_id=project_id,
            project_root=str(project_root or ""),
            model=str(model or ""),
            allow_mutations=bool(consent),
            test_command=str(test_command or ""),
            on_event=self._ui.code_event,
        )
    def ws_set_code_mode(self, mode):
        m = str(mode or "autonomous").lower()
        if m not in ("plan", "autonomous", "review"):
            return {"ok": False, "error": f"Неизвестный режим: {m}"}
        if self._ui.on_code_action:
            res = self._ui.on_code_action("mode", m)
            return {"ok": True, "mode": m, "info": res}
        return {"ok": True, "mode": m}

    def ws_add_project_document(self, project_id, file_path):
        return workspace_bridge.add_project_document(str(project_id or ""), str(file_path or ""))

    def ws_remove_project_document(self, project_id, doc_path):
        return workspace_bridge.remove_project_document(str(project_id or ""), str(doc_path or ""))

    def ws_extract_memory(self, text, project_id=None, chat_id=None):
        return workspace_bridge.auto_remember_from_text(
            str(text or ""),
            project_id=str(project_id) if project_id else None,
            chat_id=str(chat_id) if chat_id else None,
        )

    def ws_calendar_list(self, month="", event_date=""):
        return workspace_bridge.calendar_list(str(month or ""), str(event_date or ""))

    def ws_calendar_add(self, payload):
        return workspace_bridge.calendar_add(payload if isinstance(payload, dict) else {})

    def ws_calendar_delete(self, event_id):
        return workspace_bridge.calendar_delete(str(event_id or ""))

    def ws_calendar_pending(self):
        return workspace_bridge.calendar_pending()

    def ws_calendar_approve_pending(self, pending_id):
        return workspace_bridge.calendar_approve_pending(str(pending_id or ""))

    def ws_calendar_dismiss_pending(self, pending_id):
        return workspace_bridge.calendar_dismiss_pending(str(pending_id or ""))

    def ws_calendar_digest(self, date_str=""):
        return {"digest": workspace_bridge.calendar_digest(str(date_str or ""))}

    def ws_calendar_briefing(self, date_str=""):
        return workspace_bridge.calendar_briefing(str(date_str or ""))

    def ws_calendar_export_ics(self):
        return workspace_bridge.calendar_export_ics()

    def ws_calendar_import_ics(self, ics_text):
        return workspace_bridge.calendar_import_ics(str(ics_text or ""))

    def ws_study_list(self, deck="", due_only=False):
        return workspace_bridge.study_list(str(deck or ""), bool(due_only))

    def ws_study_add(self, payload):
        return workspace_bridge.study_add(payload if isinstance(payload, dict) else {})

    def ws_study_review(self, card_id, quality):
        return workspace_bridge.study_review(str(card_id or ""), int(quality))

    def ws_study_delete(self, card_id):
        return workspace_bridge.study_delete(str(card_id or ""))

    def ws_study_generate_from_text(self, text, deck="Конспект"):
        return workspace_bridge.study_generate_from_text(str(text or ""), deck=str(deck or "Конспект"))

    def ws_study_generate_from_file(self, path, deck=""):
        return workspace_bridge.study_generate_from_file(str(path or ""), deck=str(deck or ""))

    def ws_study_handnotes_scan(self):
        return workspace_bridge.study_handnotes_scan()

    def ws_worktree_list(self, project_root):
        return workspace_bridge.worktree_list(str(project_root or ""))

    def ws_worktree_create(self, project_root, task_slug="task", base_ref="HEAD"):
        return workspace_bridge.worktree_create(str(project_root or ""), str(task_slug or "task"), str(base_ref or "HEAD"))

    def ws_worktree_diff(self, worktree_path):
        return workspace_bridge.worktree_diff(str(worktree_path or ""))

    def ws_worktree_discard(self, project_root, worktree_path):
        return workspace_bridge.worktree_discard(str(project_root or ""), str(worktree_path or ""))

    def ws_worktree_merge(self, project_root, worktree_path):
        ok = self._authorize_action("settings_save", [str(worktree_path or "")])
        return workspace_bridge.worktree_merge(str(project_root or ""), str(worktree_path or ""), explicit_consent=ok)

    def ws_office_read(self, path, sheet=""):
        return workspace_bridge.office_read(str(path or ""), str(sheet or ""))

    def ws_office_create_docx(self, path, title="", paragraphs=None, tables=None):
        return workspace_bridge.office_create_docx(str(path or ""), str(title or ""), paragraphs, tables)

    def ws_office_edit_docx(self, path, replace_map=None, append_paragraphs=None, append_table=None):
        return workspace_bridge.office_edit_docx(str(path or ""), replace_map, append_paragraphs, append_table)

    def ws_office_create_xlsx(self, path, sheets=None):
        return workspace_bridge.office_create_xlsx(str(path or ""), sheets)

    def ws_office_edit_xlsx(self, path, sheet="", set_cells=None, append_rows=None):
        return workspace_bridge.office_edit_xlsx(str(path or ""), str(sheet or ""), set_cells, append_rows)

    def ws_office_write_file(self, path, content="", mode="write", replace_old="", replace_new=""):
        return workspace_bridge.office_write_file(str(path or ""), str(content or ""), str(mode or "write"), str(replace_old or ""), str(replace_new or ""))

    def ws_office_run_powershell(self, script, timeout=20, cwd=""):
        ok = self._authorize_action("settings_save", [str(script or "")[:80]])
        return workspace_bridge.office_run_powershell(str(script or ""), int(timeout or 20), explicit_consent=ok, cwd=str(cwd or ""))

    def ws_rec_status(self):
        return workspace_bridge.rec_status()

    def ws_rec_start(self, mode="lecture", include_system_audio=False):
        return workspace_bridge.rec_start(str(mode or "lecture"), bool(include_system_audio))

    def ws_rec_marker(self, label=""):
        return workspace_bridge.rec_marker(str(label or ""))

    def ws_rec_stop(self):
        return workspace_bridge.rec_stop()

    def ws_rec_process(self, audio_path="", mode="lecture", send_to_telegram=True):
        return workspace_bridge.rec_process(
            str(audio_path or ""),
            str(mode or "lecture"),
            delete_audio=True,
            send_to_telegram=bool(send_to_telegram),
        )

    def ws_pattern_suggestions(self):
        return workspace_bridge.pattern_suggestions()

    def ws_pattern_promote(self, signature, name="", kind="skills"):
        return workspace_bridge.pattern_promote(str(signature or ""), str(name or ""), str(kind or "skills"))

    def ws_pattern_dismiss(self, signature):
        return workspace_bridge.pattern_dismiss(str(signature or ""))

    def ws_tg_status(self):
        return workspace_bridge.tg_status()

    def ws_tg_save_token(self, token):
        return workspace_bridge.tg_save_token(str(token or ""))

    def ws_tg_pair_code(self):
        return workspace_bridge.tg_pair_code()

    def ws_tg_send_digest(self, date_str=""):
        return workspace_bridge.tg_send_digest(str(date_str or ""))

    def ws_tg_test_message(self):
        return workspace_bridge.tg_test_message()

    def quick_selection_action(self, action, text):
        res = workspace_bridge.run_selection_action(str(action or ""), str(text or ""))
        if not res.get("ok"):
            return res.get("error") or "Не удалось выполнить действие."
        if res.get("needs_llm") and res.get("prompt") and self._ui.on_quick:
            return self._ui.on_quick(res["prompt"]) or ""
        return res.get("reply") or "Готово."

    def ws_no_ai_list(self):
        return workspace_bridge.no_ai_list()

    def ws_no_ai_add(self, trigger, response):
        return workspace_bridge.no_ai_add(str(trigger or ""), str(response or ""))

    def ws_no_ai_remove(self, trigger_or_key):
        return workspace_bridge.no_ai_remove(str(trigger_or_key or ""))

    def ws_no_ai_stats(self):
        return workspace_bridge.no_ai_stats()

    def ws_pattern_promote_no_ai(self, signature, response=None):
        return workspace_bridge.pattern_promote_no_ai(str(signature or ""), response=response)

    def ws_repo_map_symbols(self, project_root):
        return workspace_bridge.get_repo_map(str(project_root or ""))

    def ws_create_mike_md(self, project_root):
        return workspace_bridge.create_mike_md(str(project_root or ""))

    def ws_run_project_cmd(self, project_root, command, timeout=60):
        return workspace_bridge.run_project_cmd(str(project_root or ""), str(command or ""), timeout=int(timeout or 60))

    def ws_last_crash(self, project_root):
        return workspace_bridge.get_last_crash(str(project_root or ""))

    def ws_crash_fix_prompt(self, project_root):
        return workspace_bridge.build_crash_fix_prompt(str(project_root or ""))

    def ws_understand_screen(self, prompt="", capture=True):
        return workspace_bridge.understand_screen(str(prompt or ""), capture=bool(capture))

    def ws_selection_action(self, action, selected_text):
        return workspace_bridge.run_selection_action(str(action or ""), str(selected_text or ""))

    def ws_vram_snapshot(self, force=False):
        return workspace_bridge.vram_snapshot(force=bool(force))

    def ws_vram_unload(self):
        return workspace_bridge.vram_unload_now()

    def ws_vram_auto_unload_config(self, enabled=None, idle_minutes=None):
        return workspace_bridge.vram_auto_unload_config(enabled=enabled, idle_minutes=idle_minutes)

    def ws_daily_review(self, date_str=""):
        return workspace_bridge.get_daily_review(str(date_str or ""))

    def ws_carry_over_events(self, event_ids=None, to_date=""):
        return workspace_bridge.carry_over_events(event_ids or [], to_date=str(to_date or ""))

    def ws_get_user_name(self):
        return workspace_bridge.get_user_name()

    def ws_set_user_name(self, name):
        return workspace_bridge.set_user_name(str(name or ""))

    def ws_suggest_extensions(self, project_root="", use_llm=True):
        return workspace_bridge.suggest_extensions(str(project_root or ""), use_llm=bool(use_llm))

    def ws_test_voice(self, sample_text=""):
        return workspace_bridge.test_voice(str(sample_text or ""))

    def ws_install_piper_voice(self, voice_id="ru_RU-ruslan-medium"):
        return workspace_bridge.install_piper_voice(str(voice_id or "ru_RU-ruslan-medium"))

    def ws_apply_proposed_extension(self, proposal):
        return workspace_bridge.apply_proposed_extension(proposal)

    def ws_browser_action(self, action, params=None, explicit_consent=False):
        return workspace_bridge.run_browser_action(
            str(action or ""),
            params=params if isinstance(params, dict) else {},
            explicit_consent=bool(explicit_consent),
        )

    def ws_assess_research_sources(self, sources=None, reference_year=None):
        return workspace_bridge.assess_research_sources(
            sources if isinstance(sources, list) else [],
            reference_year=reference_year,
        )

    def ws_export_audit_snapshot(self, out_path="", limit=100):
        return workspace_bridge.export_audit_snapshot(str(out_path or ""), limit=int(limit or 100))

    def ws_route_with_resources(self, text="", text_mode=True, manual=None, vram_free_mb=None, installed_models=None, benchmark_hint=None):
        return workspace_bridge.route_with_resources(
            str(text or ""),
            text_mode=bool(text_mode),
            manual=manual,
            vram_free_mb=vram_free_mb,
            installed_models=installed_models,
            benchmark_hint=benchmark_hint,
        )

    def ws_rollback_learning_skill(self, app_id, target_version, skills_root="", explicit_consent=False):
        return workspace_bridge.rollback_learning_skill(
            str(app_id or ""),
            int(target_version or 1),
            skills_root=str(skills_root or ""),
            explicit_consent=bool(explicit_consent),
        )

    def ws_list_self_improvement_proposals(self, repo_root=""):
        return workspace_bridge.list_self_improvement_proposals(repo_root=str(repo_root or ""))

    def ws_create_self_improvement_proposal(self, title, defect_summary, target_files=None, rationale="", repo_root=""):
        return workspace_bridge.create_self_improvement_proposal(
            str(title or ""),
            str(defect_summary or ""),
            target_files if isinstance(target_files, list) else [],
            rationale=str(rationale or ""),
            repo_root=str(repo_root or ""),
        )

    def ws_apply_self_improvement_proposal(self, proposal_id, repo_root="", explicit_consent=False):
        return workspace_bridge.apply_self_improvement_proposal(
            str(proposal_id or ""),
            repo_root=str(repo_root or ""),
            explicit_consent=bool(explicit_consent),
        )

    def ws_rollback_self_improvement_proposal(self, proposal_id, repo_root="", explicit_consent=False):
        return workspace_bridge.rollback_self_improvement_proposal(
            str(proposal_id or ""),
            repo_root=str(repo_root or ""),
            explicit_consent=bool(explicit_consent),
        )

    def ws_acceptance_status(self, report_json_path=""):
        return workspace_bridge.get_acceptance_status(str(report_json_path or ""))




class UI:
    def __init__(self):
        self.window = None
        self.history = self._load_history()  # [{role, text, model, time}]
        self.status_name = "idle"
        self.loaded = threading.Event()
        self.visible = False
        self.info_data = {}
        self.overlay = None
        self.overlay_loaded = threading.Event()
        self.overlay_enabled = config.OVERLAY_ENABLED
        self._ov_state = None    # что сейчас на плашке (None — спрятана)
        self._level = 0.0        # громкость голоса с микрофона — для эквалайзера на плашке
        self._level_lock = threading.Lock()
        self._level_stop = threading.Event()
        self._level_stop.set()
        self._level_thread = None
        self._level_desired = False
        self.on_text = None      # Mike подставляет обработчики запросов из окна
        self.on_ws_chat = None   # расширенный обработчик чата (chat_id, project_id, model_override, attachments)
        self.on_clear_history = None
        self.on_dictate = None
        self.on_ptt_start = None
        self.on_ptt_stop = None
        self.on_hotkey_status = None
        self.on_mode = None
        self.on_effort = None
        self.on_quick = None     # быстрый чат поверх окон
        self.quick = None
        self.quick_loaded = threading.Event()
        self.on_stop = None
        self.on_get_settings = None
        self.on_save_settings = None
        self.on_restart = None
        self.on_overview = None
        self.on_home = None
        self.on_action = None
        self.on_code_info = None
        self.on_code_action = None
        self.code_log = []       # события режима «Код» — чтобы показать их и после повторного открытия окна
        self.on_status = None    # значок в трее меняет цвет по состоянию
        self._lock = threading.Lock()

    # --- режим «Код» ---
    def code_event(self, evt: dict):
        if evt.get("t") != "text_delta":
            self.code_log.append(evt)
            self.code_log = self.code_log[-600:]
        self._js(f"codeEvent({json.dumps(evt, ensure_ascii=False)})")

    def stream_start(self, chat_id: str = "", model: str = ""):
        payload = {"chat_id": str(chat_id or ""), "model": str(model or "")}
        self._js(f"window.onStreamStart && onStreamStart({json.dumps(payload, ensure_ascii=False)})")

    def stream_delta(self, chunk: str):
        if not chunk:
            return
        self._js(f"window.onStreamDelta && onStreamDelta({json.dumps(str(chunk), ensure_ascii=False)})")

    def stream_end(self, chat_id: str = "", full_text: str = "", model: str = "", reason: str = ""):
        payload = {
            "chat_id": str(chat_id or ""),
            "text": str(full_text or ""),
            "model": str(model or ""),
            "reason": str(reason or ""),
        }
        self._js(f"window.onStreamEnd && onStreamEnd({json.dumps(payload, ensure_ascii=False)})")

    def show_handoff(self, app_name: str, reason: str = ""):
        payload = {"active": True, "app": str(app_name or ""), "reason": str(reason or "")}
        self._js(f"window.onControlHandoff && onControlHandoff({json.dumps(payload, ensure_ascii=False)})")

    def clear_handoff(self):
        self._js('window.onControlHandoff && onControlHandoff({"active":false})')

    def code_clear(self):
        self.code_log = []
        self._js("codeClear()")

    def set_view(self, view: str):
        self._js(f"setView({json.dumps(view)})")

    def pick_folder(self):
        try:
            res = self.window.create_file_dialog(webview.FileDialog.FOLDER)
            return res[0] if res else ""
        except Exception as e:
            print("выбор папки:", e)
            return ""

    def bring_to_front(self):
        """Окно Mike — на передний план и в фокус (после ui.show() по клавише F8)."""
        try:
            u = _user32()
            u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            hwnd = int(self.window.native.Handle.ToInt64())
            u.ShowWindow(hwnd, 9)                 # SW_RESTORE — если было свёрнуто
            u.keybd_event(0x12, 0, 0, 0)          # Alt: Windows разрешает перевести фокус
            u.SetForegroundWindow(hwnd)
            u.keybd_event(0x12, 0, 2, 0)
        except Exception as e:
            print("окно:", e)

    # --- быстрый чат ---
    def quick_show(self):
        if not self.quick or not self.quick_loaded.is_set():
            return
        try:
            u = _user32()
            u.GetForegroundWindow.restype = ctypes.c_void_p   # 64-битный дескриптор окна
            self._quick_prev = u.GetForegroundWindow()   # куда вернуть фокус после Esc
            self.quick.show()
            hwnd = int(self.quick.native.Handle.ToInt64())
            scale = (u.GetDpiForWindow(hwnd) or 96) / 96
            w, h = int(680 * scale), int(430 * scale)
            u.SetWindowPos(hwnd, HWND_TOPMOST, (u.GetSystemMetrics(0) - w) // 2,
                           int(u.GetSystemMetrics(1) * 0.18), w, h, 0)   # по центру, ближе к верху
            u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            u.keybd_event(0x12, 0, 0, 0)          # Alt: Windows разрешает перевести фокус в окно Mike
            u.SetForegroundWindow(hwnd)
            u.keybd_event(0x12, 0, 2, 0)
            self.quick.evaluate_js("openQuick()")
        except Exception as e:
            print("быстрый чат:", e)

    def quick_hide(self):
        if self.quick:
            try:
                self.quick.hide()
                prev = getattr(self, "_quick_prev", None)
                if prev:
                    u = _user32()
                    u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
                    u.SetForegroundWindow(prev)
            except Exception as e:
                print("быстрый чат:", e)

    def pick_file(self, save: bool = False, filename: str = "") -> str:
        """Диалог файла сценария (импорт / экспорт)."""
        try:
            kind = webview.FileDialog.SAVE if save else webview.FileDialog.OPEN
            res = self.window.create_file_dialog(kind, save_filename=filename,
                                                 file_types=("Сценарий Mike (*.json)", "Все файлы (*.*)"))
            if isinstance(res, str):
                return res
            return res[0] if res else ""
        except Exception as e:
            print("диалог файла:", e)
            return ""

    def open_settings(self):
        self._js("openSettings()")

    # --- история между запусками ---
    @staticmethod
    def _load_history():
        try:
            with open(HISTORY_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            clean = []
            for item in data[-HISTORY_KEEP:]:
                if not isinstance(item, dict):
                    continue
                role, text = item.get("role"), item.get("text")
                if not isinstance(role, str) or not isinstance(text, str):
                    continue
                msg = dict(item)
                msg["role"], msg["text"] = role[:20], text[:20000]
                for field in ("model", "reason", "time"):
                    if not isinstance(msg.get(field, ""), str):
                        msg[field] = ""
                ts = msg.get("ts")
                if isinstance(ts, bool) or not isinstance(ts, (int, float)):
                    msg.pop("ts", None)
                clean.append(msg)
            return clean
        except (OSError, UnicodeError, json.JSONDecodeError):
            return []

    def _save_history(self):
        try:
            tmp = HISTORY_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.history[-HISTORY_KEEP:], f, ensure_ascii=False)
            os.replace(tmp, HISTORY_FILE)
        except OSError as e:
            print("история:", e)

    def clear_history(self):
        with self._lock:
            self.history = []
            self._save_history()
        self._js("render([])")

    def toast(self, text: str):
        """Короткая подсказка в окне (например, «Mike занят»)."""
        self._js(f"toast({json.dumps(text, ensure_ascii=False)})")

    # --- размер и положение окна запоминаются ---
    def _load_geometry(self) -> dict:
        try:
            with open(GEOMETRY_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return {}
            result = {}
            for key in ("width", "height", "x", "y"):
                value = data.get(key)
                if isinstance(value, bool):
                    continue
                try:
                    value = int(value)
                except (TypeError, ValueError, OverflowError):
                    continue
                if key == "width" and not 600 <= value <= 10000:
                    continue
                if key == "height" and not 520 <= value <= 8000:
                    continue
                if key in ("x", "y") and not -10000 <= value <= 10000:
                    continue
                result[key] = value
            return result
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
            return {}

    def save_geometry(self):
        try:
            w = self.window
            g = {"width": w.width, "height": w.height, "x": getattr(w, "x", None), "y": getattr(w, "y", None)}
            if g["width"] and g["width"] >= 600 and (g["x"] is None or g["x"] > -5000):
                os.makedirs(os.path.dirname(GEOMETRY_FILE), exist_ok=True)
                with open(GEOMETRY_FILE, "w", encoding="utf-8") as f:
                    json.dump({k: v for k, v in g.items() if v is not None}, f)
        except Exception as e:
            print("окно:", e)

    def create(self):
        g = self._load_geometry()
        self.window = webview.create_window(
            "Mike",
            url=os.path.join(HERE, "ui.html"),
            js_api=Api(self),
            width=g.get("width", 1000),
            height=g.get("height", 720),
            x=g.get("x"), y=g.get("y"),
            min_size=(720, 520),
            background_color="#070b12",
            hidden=True,
        )
        self.window.events.closing += self._on_closing
        self.window.events.loaded += self._on_loaded

        # плашка-уведомление «слушаю» — без рамки, поверх всех окон
        self.overlay = webview.create_window(
            "Mike overlay",
            url=os.path.join(HERE, "overlay.html"),
            js_api=Api(self),
            width=OVERLAY_W, height=OVERLAY_H,
            x=OFFSCREEN_X, y=0,
            min_size=(200, 40), frameless=True, on_top=True, resizable=False, easy_drag=False,
            shadow=False, focus=False, hidden=False, background_color=OVERLAY_BG,
        )
        # Окно живёт всегда, но за краем экрана: скрытое окно WebView2 не рисует.
        self.overlay.events.loaded += self._on_overlay_loaded

        # быстрый чат поверх любого окна (Ctrl+Alt+Q)
        self.quick = webview.create_window(
            "Mike — быстрый вопрос", url=os.path.join(HERE, "quick.html"), js_api=Api(self),
            width=680, height=430, frameless=True, on_top=True, resizable=False, easy_drag=True,
            hidden=True, background_color="#0a1220")
        self.quick.events.loaded += lambda: (self.quick_loaded.set(), _dwm_set(
            int(self.quick.native.Handle.ToInt64()), DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND))

    # --- события окна ---
    def _on_loaded(self):
        self.loaded.set()
        self._sync()

    def _on_closing(self):
        # крестик только прячет окно, Mike продолжает работать
        self.save_geometry()
        self.hide()
        return False

    # --- вызовы JS ---
    def _js(self, code: str):
        if self.window is None or not self.loaded.is_set():
            return
        try:
            self.window.evaluate_js(code)
        except Exception as e:  # окно могло закрыться
            print("ui:", e)

    def _sync(self):
        self._js(f"render({json.dumps(self.history, ensure_ascii=False)});"
                 f"setStatus({json.dumps(self.status_name)});"
                 f"setInfo({json.dumps(self.info_data)});"
                 f"codeRender({json.dumps(self.code_log, ensure_ascii=False)});")

    def info(self, **data):
        """Данные нижней панели: skills=число, hotkey='F9'."""
        self.info_data.update(data)
        self._js(f"setInfo({json.dumps(self.info_data)})")

    # --- публичный интерфейс ---
    def show(self):
        if self.window:
            self.window.show()
            self.visible = True
            self._sync()

    def hide(self):
        if self.window:
            self.window.hide()
            self.visible = False

    def status(self, name: str, timeout=None):
        """idle | listening | thinking | speaking.
        timeout — сколько секунд Mike ждёт начала фразы (на плашке «СЛУШАЮ» тает полоска)."""
        self.status_name = name
        self._js(f"setStatus({json.dumps(name)})")
        if self.on_status:
            self.on_status(name)
        if name in config.OVERLAY_STATES:
            self._overlay_show(name, timeout)
        else:
            self._overlay_hide()

    def level(self, rms: float):
        """Громкость голоса (без шума) — плашка «СЛУШАЮ» показывает её эквалайзером."""
        self._level = rms

    def _level_loop(self, stop_event):
        """~14 раз в секунду передаёт громкость на плашку до остановки службы."""
        current = threading.current_thread()
        try:
            while not stop_event.wait(0.07):
                if not self.overlay_enabled:
                    break
                if self._ov_state == "listening":
                    try:
                        self.overlay.run_js(f"lvl({self._level:.5f})")
                    except Exception:
                        pass
        finally:
            with self._level_lock:
                if self._level_thread is current:
                    self._level_thread = None
                restart = self._level_desired and self.overlay_enabled and self.overlay_loaded.is_set()
            # start мог прийти одновременно с завершением старого потока.
            if restart:
                self.start_level_worker()

    def start_level_worker(self):
        """Запустить или восстановить единственный поток эквалайзера плашки."""
        with self._level_lock:
            if not self.overlay_enabled or not self.overlay_loaded.is_set():
                self._level_desired = False
                return False
            self._level_desired = True
            if self._level_thread is not None and self._level_thread.is_alive():
                self._level_stop.clear()
                return True
            stop_event = threading.Event()
            thread = threading.Thread(target=self._level_loop, args=(stop_event,),
                                      name="Mike-overlay-level", daemon=True)
            self._level_stop = stop_event
            self._level_thread = thread
            try:
                thread.start()
            except Exception as exc:
                stop_event.set()
                self._level_desired = False
                self._level_thread = None
                print(f"[плашка] не удалось запустить обновление громкости: {type(exc).__name__}: {exc}")
                return False
            return True

    def stop_level_worker(self, timeout=2.0):
        """Остановить поток эквалайзера и дождаться его выхода."""
        with self._level_lock:
            self._level_desired = False
            stop_event = self._level_stop
            thread = self._level_thread
            stop_event.set()
        if thread is None:
            return True
        if thread is threading.current_thread():
            return False
        thread.join(timeout=max(0.0, float(timeout)))
        if thread.is_alive():
            return False
        with self._level_lock:
            if self._level_thread is thread:
                self._level_thread = None
        return True

    # --- плашка-уведомление ---
    def _overlay_hwnd(self):
        return int(self.overlay.native.Handle.ToInt64())

    def _on_overlay_loaded(self):
        try:
            u = _user32()
            hwnd = self._overlay_hwnd()
            # не забирать фокус у активного окна (иначе клавиши навыков уйдут не туда),
            # не показываться в панели задач и Alt+Tab
            style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
            _dwm_set(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)   # скруглённые углы Windows 11
            self.overlay_loaded.set()
            self._overlay_place(on_screen=False)
            self.start_level_worker()
        except Exception as e:
            print("overlay:", e)
            self.overlay_enabled = False

    def _overlay_place(self, on_screen: bool):
        u = _user32()
        hwnd = self._overlay_hwnd()
        scale = (u.GetDpiForWindow(hwnd) or 96) / 96
        w, h = int(OVERLAY_W * scale), int(OVERLAY_H * scale)
        x = (u.GetSystemMetrics(0) - w) // 2 if on_screen else OFFSCREEN_X
        u.SetWindowPos(hwnd, HWND_TOPMOST, x, int(28 * scale), w, h, SWP_NOACTIVATE)

    def _overlay_show(self, state: str, timeout=None):
        if not self.overlay_enabled or not self.overlay_loaded.is_set():
            return
        if state != self._ov_state:
            self._level = 0.0   # громкость прошлой записи не должна показаться как «слышу вас»
        try:
            self.overlay.evaluate_js(f"setOverlay({json.dumps(state)}, {json.dumps(timeout)})")
            r, g, b = OVERLAY_BORDER.get(state, (217, 119, 87))
            _dwm_set(self._overlay_hwnd(), DWMWA_BORDER_COLOR, r | (g << 8) | (b << 16))
            self._overlay_place(on_screen=True)   # каждый раз: заодно снова поверх всех окон
            self._ov_state = state
        except Exception as e:
            print("overlay:", e)
            self.overlay_enabled = False

    def _overlay_hide(self):
        if not self.overlay_loaded.is_set() or self._ov_state is None:
            return
        self._ov_state = None
        try:
            self._overlay_place(on_screen=False)
            self.overlay.run_js("setOverlay('hidden')")   # анимации останавливаются, пока плашка спрятана
        except Exception as e:
            print("overlay:", e)

    def add(self, role: str, text: str, model: str = "", reason: str = ""):
        import time
        msg = {"role": role, "text": text, "model": model, "reason": reason, "time": time.strftime("%d.%m %H:%M"),
               "ts": round(time.time(), 2)}
        with self._lock:
            self.history.append(msg)
            self._save_history()
        self._js(f"addMessage({json.dumps(msg, ensure_ascii=False)})")

    def last_answer(self) -> str:
        for m in reversed(self.history):
            if m["role"] == "mike":
                return m["text"]
        return ""
