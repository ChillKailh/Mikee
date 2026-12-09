"""Универсальное управление Windows, UI Automation (UIA), временная передача управления и 3-уровневая политика безопасности."""
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
import time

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
    "uia_click",
    "uia_set_text",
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


# ---------------------------------------------------------------------------
# Временная передача управления (Control Handoff) с мгновенным возвратом
# ---------------------------------------------------------------------------

class ControlHandoff:
    """Потокобезопасный менеджер временной передачи управления компьютером."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active = False
        self._cancelled = False
        self._target_app = ""
        self._reason = ""
        self._started_at = 0.0
        self._on_show = None
        self._on_clear = None

    def bind_ui(self, on_show=None, on_clear=None):
        with self._lock:
            self._on_show = on_show
            self._on_clear = on_clear

    def begin(self, target_app: str, reason: str = "") -> dict:
        with self._lock:
            self._active = True
            self._cancelled = False
            self._target_app = str(target_app or "Windows").strip()
            self._reason = str(reason or "Временная передача управления").strip()
            self._started_at = time.time()
            cb = self._on_show
            snap = self._snapshot_locked()
        if cb:
            try:
                cb(snap["target_app"], snap["reason"])
            except Exception:
                pass
        return snap

    def cancel(self, reason: str = "Отменено пользователем") -> dict:
        with self._lock:
            self._active = False
            self._cancelled = True
            self._reason = str(reason or "Отменено пользователем")
            cb = self._on_clear
            snap = self._snapshot_locked()
        if cb:
            try:
                cb()
            except Exception:
                pass
        return snap

    def finish(self) -> dict:
        with self._lock:
            self._active = False
            cb = self._on_clear
            snap = self._snapshot_locked()
        if cb:
            try:
                cb()
            except Exception:
                pass
        return snap

    def is_active(self) -> bool:
        with self._lock:
            return self._active

    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def status(self) -> dict:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict:
        return {
            "active": self._active,
            "cancelled": self._cancelled,
            "target_app": self._target_app,
            "reason": self._reason,
            "started_at": self._started_at,
        }

    @contextlib.contextmanager
    def session(self, target_app: str, reason: str = ""):
        self.begin(target_app, reason)
        try:
            yield self
        finally:
            self.finish()


_HANDOFF = ControlHandoff()


def get_handoff() -> ControlHandoff:
    return _HANDOFF


def bind_handoff_ui(on_show=None, on_clear=None):
    _HANDOFF.bind_ui(on_show=on_show, on_clear=on_clear)


# ---------------------------------------------------------------------------
# Windows UI Automation (System.Windows.Automation через PowerShell, без сторонних пакетов)
# ---------------------------------------------------------------------------

def _run_uia_powershell(script: str, env_vars: dict | None = None, *, timeout: float = 10.0) -> dict:
    """Безопасно выполнить UIA PowerShell-скрипт (пользовательские данные передаются только через env)."""
    if sys.platform != "win32":
        return {
            "ok": False,
            "available": False,
            "platform": sys.platform,
            "error": "Windows UI Automation доступен только в Windows.",
        }
    env = os.environ.copy()
    for k, v in (env_vars or {}).items():
        env[str(k)] = str(v if v is not None else "")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(2.0, float(timeout)),
            env=env,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "available": True, "error": f"Таймаут UI Automation ({timeout:.1f} с)."}
    except Exception as exc:
        return {"ok": False, "available": False, "error": f"{type(exc).__name__}: {exc}"}

    out = (proc.stdout or "").strip()
    if proc.returncode != 0 and not out:
        return {"ok": False, "available": True, "error": (proc.stderr or f"PowerShell exit {proc.returncode}").strip()[:500]}
    try:
        parsed = json.loads(out) if out else {}
        if isinstance(parsed, dict):
            parsed.setdefault("available", True)
            return parsed
        return {"ok": True, "available": True, "data": parsed}
    except Exception:
        return {"ok": False, "available": True, "error": f"Некорректный JSON от UIA: {out[:300]}"}


_PS_UIA_HEADER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
function Get-TargetRoot {
  $winTitle = $env:MIKE_UIA_WINDOW
  $root = [System.Windows.Automation.AutomationElement]::RootElement
  if ([string]::IsNullOrWhiteSpace($winTitle)) {
    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($null -ne $focused) {
      $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
      $cur = $focused
      while ($null -ne $cur -and $cur.Current.ControlType -ne [System.Windows.Automation.ControlType]::Window) {
        $parent = $walker.GetParent($cur)
        if ($null -eq $parent -or $parent -eq $root) { break }
        $cur = $parent
      }
      return $cur
    }
    return $root
  }
  $wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
  foreach ($w in $wins) {
    if ($w.Current.Name -and $w.Current.Name.ToLower().Contains($winTitle.ToLower())) {
      return $w
    }
  }
  return $null
}
"""


def uia_find_controls(
    window_title: str = "",
    *,
    control_name: str = "",
    control_type: str = "",
    max_results: int = 30,
    timeout: float = 10.0,
) -> dict:
    """Найти UI-элементы окна Windows через System.Windows.Automation."""
    gate = evaluate_computer_action("uia_inspect", target_app=window_title)
    if not gate["allowed"]:
        return {"ok": False, "error": gate.get("reason", "Доступ запрещён."), "controls": []}
    limit = max(1, min(int(max_results or 30), 100))
    script = _PS_UIA_HEADER + r"""
$target = Get-TargetRoot
if ($null -eq $target) {
  @{ ok = $false; error = 'Окно не найдено'; controls = @() } | ConvertTo-Json -Compress
  exit 0
}
$nameFilter = ($env:MIKE_UIA_NAME + '').ToLower()
$typeFilter = ($env:MIKE_UIA_TYPE + '').ToLower()
$limit = [int]$env:MIKE_UIA_LIMIT
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$list = @()
foreach ($el in $all) {
  if ($list.Count -ge $limit) { break }
  $n = '' + $el.Current.Name
  $t = '' + $el.Current.ControlType.ProgrammaticName
  if ($nameFilter -and -not $n.ToLower().Contains($nameFilter)) { continue }
  if ($typeFilter -and -not $t.ToLower().Contains($typeFilter)) { continue }
  if (-not $n -and -not $el.Current.AutomationId) { continue }
  $r = $el.Current.BoundingRectangle
  $list += @{
    name = $n.Substring(0, [Math]::Min(120, $n.Length))
    control_type = $t
    automation_id = '' + $el.Current.AutomationId
    enabled = [bool]$el.Current.IsEnabled
    rect = @{ x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height }
  }
}
@{ ok = $true; window = ('' + $target.Current.Name); controls = $list } | ConvertTo-Json -Depth 4 -Compress
"""
    res = _run_uia_powershell(
        script,
        {
            "MIKE_UIA_WINDOW": window_title,
            "MIKE_UIA_NAME": control_name,
            "MIKE_UIA_TYPE": control_type,
            "MIKE_UIA_LIMIT": str(limit),
        },
        timeout=timeout,
    )
    if "controls" not in res:
        res["controls"] = []
    return res


def uia_click_control(
    control_name: str,
    *,
    window_title: str = "",
    control_type: str = "",
    explicit_consent: bool = False,
    work_grant: bool = False,
    timeout: float = 10.0,
) -> dict:
    """Нажать UI-элемент через Windows UI Automation (Invoke/Toggle/SelectionItem) с политикой безопасности и handoff."""
    name = str(control_name or "").strip()
    if not name:
        return {"ok": False, "error": "Не указано имя элемента UI."}
    gate = evaluate_computer_action(
        "uia_click",
        explicit_consent=explicit_consent,
        work_grant=work_grant,
        target_app=window_title or "Активное окно",
    )
    if not gate["allowed"]:
        return {
            "ok": False,
            "requires_confirmation": True,
            "tier": gate["tier"],
            "warning": gate.get("warning", ""),
            "error": gate.get("reason", "Требуется разрешение пользователя."),
        }
    script = _PS_UIA_HEADER + r"""
$target = Get-TargetRoot
if ($null -eq $target) {
  @{ ok = $false; error = 'Окно не найдено' } | ConvertTo-Json -Compress
  exit 0
}
$nameFilter = ($env:MIKE_UIA_NAME + '').ToLower()
$typeFilter = ($env:MIKE_UIA_TYPE + '').ToLower()
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$found = $null
foreach ($el in $all) {
  $n = ('' + $el.Current.Name).ToLower()
  $t = ('' + $el.Current.ControlType.ProgrammaticName).ToLower()
  if ($n -eq $nameFilter -or $n.Contains($nameFilter)) {
    if (-not $typeFilter -or $t.Contains($typeFilter)) {
      $found = $el
      break
    }
  }
}
if ($null -eq $found) {
  @{ ok = $false; error = 'Элемент UI не найден' } | ConvertTo-Json -Compress
  exit 0
}
$pat = $null
if ($found.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
  $pat.Invoke()
  @{ ok = $true; pattern = 'Invoke'; name = ('' + $found.Current.Name) } | ConvertTo-Json -Compress
} elseif ($found.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$pat)) {
  $pat.Toggle()
  @{ ok = $true; pattern = 'Toggle'; name = ('' + $found.Current.Name) } | ConvertTo-Json -Compress
} elseif ($found.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pat)) {
  $pat.Select()
  @{ ok = $true; pattern = 'SelectionItem'; name = ('' + $found.Current.Name) } | ConvertTo-Json -Compress
} else {
  @{ ok = $false; error = 'Элемент не поддерживает Invoke/Toggle/SelectionItem' } | ConvertTo-Json -Compress
}
"""
    with _HANDOFF.session(window_title or "Активное окно", f"UIA-клик: {name}"):
        if _HANDOFF.is_cancelled():
            return {"ok": False, "cancelled": True, "error": "Действие прервано пользователем."}
        return _run_uia_powershell(
            script,
            {
                "MIKE_UIA_WINDOW": window_title,
                "MIKE_UIA_NAME": name,
                "MIKE_UIA_TYPE": control_type,
            },
            timeout=timeout,
        )


def uia_set_text(
    control_name: str,
    text: str,
    *,
    window_title: str = "",
    explicit_consent: bool = False,
    work_grant: bool = False,
    timeout: float = 10.0,
) -> dict:
    """Установить текст в поле ввода Windows через UI Automation ValuePattern с политикой безопасности и handoff."""
    name = str(control_name or "").strip()
    if not name:
        return {"ok": False, "error": "Не указано имя поля ввода UI."}
    gate = evaluate_computer_action(
        "uia_set_text",
        explicit_consent=explicit_consent,
        work_grant=work_grant,
        target_app=window_title or "Активное окно",
    )
    if not gate["allowed"]:
        return {
            "ok": False,
            "requires_confirmation": True,
            "tier": gate["tier"],
            "warning": gate.get("warning", ""),
            "error": gate.get("reason", "Требуется разрешение пользователя."),
        }
    script = _PS_UIA_HEADER + r"""
$target = Get-TargetRoot
if ($null -eq $target) {
  @{ ok = $false; error = 'Окно не найдено' } | ConvertTo-Json -Compress
  exit 0
}
$nameFilter = ($env:MIKE_UIA_NAME + '').ToLower()
$val = '' + $env:MIKE_UIA_TEXT
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$found = $null
foreach ($el in $all) {
  $n = ('' + $el.Current.Name).ToLower()
  if ($n -eq $nameFilter -or $n.Contains($nameFilter)) {
    $found = $el
    break
  }
}
if ($null -eq $found) {
  @{ ok = $false; error = 'Поле ввода UI не найдено' } | ConvertTo-Json -Compress
  exit 0
}
$pat = $null
if ($found.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pat)) {
  $pat.SetValue($val)
  @{ ok = $true; pattern = 'Value'; name = ('' + $found.Current.Name) } | ConvertTo-Json -Compress
} else {
  @{ ok = $false; error = 'Элемент не поддерживает ValuePattern' } | ConvertTo-Json -Compress
}
"""
    with _HANDOFF.session(window_title or "Активное окно", f"Ввод текста в «{name}»"):
        if _HANDOFF.is_cancelled():
            return {"ok": False, "cancelled": True, "error": "Действие прервано пользователем."}
        return _run_uia_powershell(
            script,
            {
                "MIKE_UIA_WINDOW": window_title,
                "MIKE_UIA_NAME": name,
                "MIKE_UIA_TEXT": str(text or ""),
            },
            timeout=timeout,
        )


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
