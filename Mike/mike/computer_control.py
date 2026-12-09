"""Универсальное управление Windows и 3-уровневая политика безопасности компьютерного управления."""
import os
import re
import sys

from tool_registry import ToolDescriptor, ToolRegistry

ACTION_TIERS = {
    "normal": "Обычное (без лишних вопросов)",
    "work": "Рабочее (в рамках выданных разрешений)",
    "critical": "Критические операции (обязательное подтверждение перед выполнением)",
}

CRITICAL_ACTIONS = frozenset({
    "send_message",
    "publish",
    "purchase",
    "delete_data",
    "irreversible_change",
    "send_sensitive_data",
    "dangerous_system_command",
    "uac_elevation",
})

WORK_ACTIONS = frozenset({
    "open_app",
    "close_window",
    "switch_window",
    "type_text",
    "send_keys",
    "mouse_click",
    "file_write",
    "chrome_automate",
})

NORMAL_ACTIONS = frozenset({
    "list_windows",
    "read_clipboard",
    "system_status",
    "uia_inspect",
    "screenshot_read",
})

_REGISTRY = ToolRegistry()


def classify_action(action_kind: str) -> str:
    kind = str(action_kind or "").strip().lower()
    if kind in CRITICAL_ACTIONS:
        return "critical"
    if kind in WORK_ACTIONS:
        return "work"
    if kind in NORMAL_ACTIONS:
        return "normal"
    return "critical"  # неизвестные действия по умолчанию считаем критическими (fail-closed)


def evaluate_computer_action(
    action_kind: str,
    *,
    explicit_consent: bool = False,
    work_grant: bool = False,
    target_app: str = "",
) -> dict:
    """Проверить разрешение на действие управления компьютером с учётом 3 уровней."""
    tier = classify_action(action_kind)
    if tier == "normal":
        return {"allowed": True, "tier": tier, "requires_confirmation": False, "warning": ""}
    if tier == "work":
        desc = ToolDescriptor(
            name=f"win.{re.sub(r'[^a-z0-9_.-]', '_', action_kind.lower())[:50]}",
            origin="desktop",
            effect="write",
            title=action_kind[:160],
            auto_approve=False,
        )
        decision = _REGISTRY.evaluate_descriptor(desc, explicit_consent=bool(explicit_consent or work_grant))
        warning = (
            f"Требуется временная передача управления окну «{target_app}». Нажмите Esc или «Стоп» для мгновенного возврата контроля."
            if target_app else ""
        )
        return {
            "allowed": decision.authorized,
            "tier": tier,
            "requires_confirmation": not decision.authorized,
            "warning": warning,
            "reason": decision.reason,
        }
    # critical: всегда требует явного подтверждения непосредственно перед операцией
    desc = ToolDescriptor(
        name=f"win.{re.sub(r'[^a-z0-9_.-]', '_', action_kind.lower())[:50]}",
        origin="desktop",
        effect="destructive",
        title=action_kind[:160],
        auto_approve=False,
    )
    decision = _REGISTRY.evaluate_descriptor(desc, explicit_consent=bool(explicit_consent))
    return {
        "allowed": decision.authorized,
        "tier": "critical",
        "requires_confirmation": not decision.authorized,
        "warning": f"Критическая операция ({action_kind}). Подтвердите выполнение.",
        "reason": decision.reason,
    }


def inspect_active_window_uia() -> dict:
    """Получить базовую информацию об активном окне через Windows API / UI Automation."""
    if sys.platform != "win32":
        return {"available": False, "platform": sys.platform, "title": "", "elements": []}
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        elements = []
        try:
            import uiautomation as auto

            ctrl = auto.GetFocusedControl()
            if ctrl:
                elements.append({
                    "name": str(getattr(ctrl, "Name", "") or "")[:120],
                    "control_type": str(getattr(ctrl, "ControlTypeName", "") or ""),
                })
        except Exception:
            pass
        return {"available": True, "platform": "win32", "hwnd": int(hwnd), "title": title, "elements": elements}
    except Exception as exc:
        return {"available": False, "platform": sys.platform, "error": f"{type(exc).__name__}: {exc}", "elements": []}


def request_uac_elevation_plan(executable: str, args: list = None, *, reason: str = "", explicit_consent: bool = False) -> dict:
    """Подготовить запуск с UAC (только объяснение причины, подтверждение и стандартное окно UAC; без постоянного повышения)."""
    if not explicit_consent:
        return {
            "allowed": False,
            "reason": "Для запроса прав администратора (UAC) необходимо объяснить причину и получить подтверждение пользователя.",
        }
    if not str(reason or "").strip():
        return {"allowed": False, "reason": "Не указана причина повышения привилегий UAC."}
    return {
        "allowed": True,
        "executable": os.path.abspath(executable),
        "args": list(args or []),
        "verb": "runas",
        "reason": str(reason).strip(),
    }
