"""Metadata-only shared permission policy for incremental tool migration.

Adapters use it for read-only built-ins, MCP calls, request-local Code Agent tools,
Screen Agent actions, Skills, Plugins and voice-confirmed pending desktop actions.
This module never executes tools; each owning subsystem keeps its existing handler
and confirmation UX. Unknown names and pending-action kinds fail closed. Tools
require explicit consent unless their descriptor opts into narrowly scoped,
non-sensitive read-only auto-approval.
"""
from collections import deque
from dataclasses import dataclass
import re
import threading
import time

_TOOL_ID = re.compile(r"^[a-z][a-z0-9_.-]{1,63}$")
_ORIGINS = frozenset({"builtin", "code_agent", "screen_agent", "mcp", "plugin", "skill", "desktop"})
_EFFECTS = frozenset({"read", "write", "destructive", "system", "secret"})
_AUTO_APPROVAL_ORIGINS = frozenset({"builtin", "mcp", "code_agent"})


@dataclass(frozen=True)
class ToolDescriptor:
    """Immutable capability metadata; handlers remain in their owning subsystem."""

    name: str
    origin: str
    effect: str
    title: str = ""
    description: str = ""
    auto_approve: bool = False
    sensitive: bool = False

    def __post_init__(self):
        if not isinstance(self.name, str) or not _TOOL_ID.fullmatch(self.name):
            raise ValueError("tool name must be a stable lowercase id")
        if not isinstance(self.origin, str) or self.origin not in _ORIGINS:
            raise ValueError("unknown tool origin")
        if not isinstance(self.effect, str) or self.effect not in _EFFECTS:
            raise ValueError("unknown tool effect")
        if (not isinstance(self.title, str) or len(self.title) > 160
                or any(ord(char) < 32 for char in self.title)):
            raise ValueError("tool title must be a string up to 160 characters without control characters")
        if (not isinstance(self.description, str) or len(self.description) > 2000
                or any(ord(char) < 32 and char not in "\n\t" for char in self.description)):
            raise ValueError("tool description must be a string up to 2000 characters without control characters")
        if not isinstance(self.auto_approve, bool) or not isinstance(self.sensitive, bool):
            raise ValueError("permission flags must be booleans")
        if self.auto_approve and (self.effect != "read" or self.sensitive or self.origin not in _AUTO_APPROVAL_ORIGINS):
            raise ValueError("auto-approval is only allowed for explicitly configured non-sensitive reads")


@dataclass(frozen=True)
class ToolDecision:
    auto_allowed: bool
    requires_confirmation: bool
    reason: str
    authorized: bool = False


@dataclass(frozen=True)
class AuditEntry:
    """Metadata-only audit record for permission decisions; never stores arguments or secrets."""

    timestamp: float
    tool_name: str
    origin: str
    effect: str
    auto_allowed: bool
    requires_confirmation: bool
    authorized: bool
    reason: str


class ToolRegistry:
    """Thread-safe metadata registry; never infers permissions from tool names."""

    def __init__(self, *, audit_limit: int = 500):
        self._lock = threading.RLock()
        self._tools = {}
        self._audit = deque(maxlen=max(1, int(audit_limit)))

    def register(self, descriptor: ToolDescriptor):
        if not isinstance(descriptor, ToolDescriptor):
            raise TypeError("expected ToolDescriptor")
        with self._lock:
            if descriptor.name in self._tools:
                raise ValueError(f"duplicate tool: {descriptor.name}")
            self._tools[descriptor.name] = descriptor
        return descriptor

    def get(self, name):
        if not isinstance(name, str):
            return None
        with self._lock:
            return self._tools.get(name)

    def unregister(self, name):
        if not isinstance(name, str):
            return False
        with self._lock:
            return self._tools.pop(name, None) is not None

    def snapshot(self):
        with self._lock:
            return tuple(self._tools[name] for name in sorted(self._tools))

    def _record_decision(self, tool_name, origin, effect, decision):
        entry = AuditEntry(
            timestamp=time.time(),
            tool_name=str(tool_name)[:80],
            origin=str(origin)[:32],
            effect=str(effect)[:32],
            auto_allowed=decision.auto_allowed,
            requires_confirmation=decision.requires_confirmation,
            authorized=decision.authorized,
            reason=decision.reason,
        )
        with self._lock:
            self._audit.append(entry)
        return decision

    def audit_log(self, limit=100):
        """Return recent permission decisions as an immutable tuple (newest last)."""
        try:
            count = int(limit)
        except (TypeError, ValueError):
            count = 100
        if count <= 0:
            return ()
        with self._lock:
            items = list(self._audit)
        return tuple(items[-count:])

    def clear_audit_log(self):
        with self._lock:
            self._audit.clear()

    def evaluate_descriptor(self, descriptor, explicit_consent=False):
        """Evaluate registered or per-call metadata through the same fail-closed policy."""
        if not isinstance(descriptor, ToolDescriptor):
            return self._record_decision(
                "<unknown>", "unknown", "unknown",
                ToolDecision(False, True, "unknown tool: fail closed"),
            )
        if (descriptor.auto_approve and descriptor.effect == "read" and not descriptor.sensitive
                and descriptor.origin in _AUTO_APPROVAL_ORIGINS):
            decision = ToolDecision(True, False, "explicitly configured non-sensitive read", True)
        elif explicit_consent is True:
            decision = ToolDecision(False, False, "explicit user consent", True)
        else:
            decision = ToolDecision(False, True, "confirmation required")
        return self._record_decision(descriptor.name, descriptor.origin, descriptor.effect, decision)

    def evaluate(self, name, explicit_consent=False):
        """Unknown tools and all unconfigured tools require explicit confirmation."""
        descriptor = self.get(name)
        if descriptor is None:
            safe_name = name if isinstance(name, str) and name else "<unknown>"
            return self._record_decision(
                safe_name, "unknown", "unknown",
                ToolDecision(False, True, "unknown tool: fail closed"),
            )
        return self.evaluate_descriptor(descriptor, explicit_consent=explicit_consent)


PERMISSIONS = ToolRegistry()

_PENDING_ACTION_DESCRIPTORS = {
    "save_skill": ToolDescriptor("skill.save", "skill", "write", title="Сохранить навык"),
    "run_skill": ToolDescriptor("skill.execute", "skill", "system", title="Запустить навык"),
    "run_plugin": ToolDescriptor("plugin.execute", "plugin", "system", title="Запустить плагин"),
    "delete": ToolDescriptor("skill.delete", "skill", "destructive", title="Удалить навык"),
    "shutdown": ToolDescriptor("desktop.shutdown", "desktop", "system", title="Выключить компьютер"),
    "reboot": ToolDescriptor("desktop.reboot", "desktop", "system", title="Перезагрузить компьютер"),
    "sleep": ToolDescriptor("desktop.sleep", "desktop", "system", title="Перевести компьютер в сон"),
    "forget_all": ToolDescriptor("memory.forget_all", "builtin", "destructive", title="Удалить память Mike"),
    "kill": ToolDescriptor("desktop.kill_process", "desktop", "system", title="Завершить процессы"),
    "selfbuild": ToolDescriptor("plugin.install", "plugin", "system", title="Установить расширение"),
    "close_windows": ToolDescriptor("desktop.close_windows", "desktop", "write", title="Закрыть окна"),
    "empty_bin": ToolDescriptor("desktop.empty_recycle_bin", "desktop", "destructive", title="Очистить корзину"),
    "expert_delete": ToolDescriptor("knowledge.delete_expert", "builtin", "destructive", title="Удалить эксперта"),
    "close_all": ToolDescriptor("desktop.close_all_windows", "desktop", "write", title="Закрыть окна"),
    "memory_cleanup": ToolDescriptor("memory.cleanup", "builtin", "write", title="Изменить память Mike"),
}


def evaluate_pending_action(kind, explicit_consent=False):
    """Evaluate a user-confirmed built-in/Desktop action through the common policy."""
    descriptor = _PENDING_ACTION_DESCRIPTORS.get(kind) if isinstance(kind, str) else None
    if descriptor is None:
        return ToolDecision(False, True, "unknown pending action: fail closed")
    return PERMISSIONS.evaluate_descriptor(descriptor, explicit_consent=explicit_consent)
