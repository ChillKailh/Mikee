"""Metadata-only tool registry contract for incremental permission unification.

This module does not execute tools. Its descriptor policy is used by the MCP
read-candidate check and Code Agent request-local dispatch adapter. Unmigrated
subsystems continue to use their existing permission paths. Default is fail-closed:
tools require confirmation unless their descriptor explicitly opts into narrowly
scoped read-only auto-approval.
"""
from dataclasses import dataclass
import re
import threading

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


class ToolRegistry:
    """Thread-safe metadata registry; never infers permissions from tool names."""

    def __init__(self):
        self._lock = threading.RLock()
        self._tools = {}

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

    def evaluate_descriptor(self, descriptor, explicit_consent=False):
        """Evaluate registered or per-call metadata through the same fail-closed policy."""
        if not isinstance(descriptor, ToolDescriptor):
            return ToolDecision(False, True, "unknown tool: fail closed")
        if (descriptor.auto_approve and descriptor.effect == "read" and not descriptor.sensitive
                and descriptor.origin in _AUTO_APPROVAL_ORIGINS):
            return ToolDecision(True, False, "explicitly configured non-sensitive read", True)
        if explicit_consent is True:
            return ToolDecision(False, False, "explicit user consent", True)
        return ToolDecision(False, True, "confirmation required")

    def evaluate(self, name, explicit_consent=False):
        """Unknown tools and all unconfigured tools require explicit confirmation."""
        descriptor = self.get(name)
        if descriptor is None:
            return ToolDecision(False, True, "unknown tool: fail closed")
        return self.evaluate_descriptor(descriptor, explicit_consent=explicit_consent)


PERMISSIONS = ToolRegistry()
