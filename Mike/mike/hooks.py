"""Событийные обработчики (Hooks) с проверкой разрешений, изоляцией ошибок и журналом."""
from collections import deque
import threading
import time

from tool_registry import ToolDescriptor, ToolRegistry

VALID_EVENTS = frozenset({
    "before_tool",
    "after_tool",
    "on_chat_start",
    "on_chat_message",
    "on_file_edit",
    "on_code_task",
    "on_multi_agent_done",
    "on_chrome_open",
    "on_startup",
    "on_shutdown",
    "on_error",
    "on_session_end",
})


class HookManager:
    def __init__(self, registry: ToolRegistry = None, *, max_logs: int = 200):
        self._lock = threading.RLock()
        self._hooks = {}  # hook_id -> dict
        self._logs = deque(maxlen=max(10, int(max_logs)))
        self._registry = registry or ToolRegistry()

    def register(
        self,
        hook_id: str,
        event: str,
        handler,
        *,
        description: str = "",
        requires_consent: bool = False,
        enabled: bool = True,
        source: str = "local",
    ) -> dict:
        if event not in VALID_EVENTS:
            raise ValueError(f"Неизвестное событие hook: {event}")
        if not callable(handler):
            raise ValueError("Обработчик hook должен быть вызываемым.")
        hid = str(hook_id or "").strip()
        if not hid:
            raise ValueError("Идентификатор hook не может быть пустым.")
        desc = ToolDescriptor(
            name=f"hook.{hid.lower().replace(' ', '_')}",
            origin="plugin",
            effect="write" if requires_consent else "read",
            title=hid[:160],
            description=description or f"Hook {hid} ({event})",
            auto_approve=False,
        )
        entry = {
            "id": hid,
            "event": event,
            "handler": handler,
            "description": desc.description,
            "enabled": bool(enabled),
            "source": source,
            "descriptor": desc, "requires_consent": bool(requires_consent),
        }
        with self._lock:
            self._hooks[hid] = entry
        return {"id": hid, "event": event, "enabled": bool(enabled), "source": source}

    def set_enabled(self, hook_id: str, enabled: bool) -> bool:
        with self._lock:
            entry = self._hooks.get(hook_id)
            if not entry:
                return False
            entry["enabled"] = bool(enabled)
            return True

    def unregister(self, hook_id: str) -> bool:
        with self._lock:
            return self._hooks.pop(hook_id, None) is not None

    def list_hooks(self) -> list:
        with self._lock:
            return [
                {
                    "id": h["id"],
                    "event": h["event"],
                    "description": h["description"],
                    "enabled": h["enabled"],
                    "source": h["source"],
                }
                for h in self._hooks.values()
            ]

    def list_logs(self, limit: int = 50) -> list:
        with self._lock:
            items = list(self._logs)
        return items[-max(1, int(limit)):]

    def emit(self, event: str, payload: dict = None, *, explicit_consent: bool = False, granted_scopes=()) -> list:
        if event not in VALID_EVENTS:
            raise ValueError(f"Неизвестное событие hook: {event}")
        with self._lock:
            targets = [h for h in self._hooks.values() if h["event"] == event and h["enabled"]]
        results = []
        ctx = dict(payload or {})
        for h in targets:
            eff_consent = True if (h["descriptor"].effect == "read" and not h["requires_consent"]) else bool(explicit_consent)
            decision = self._registry.evaluate_descriptor(
                h["descriptor"],
                explicit_consent=eff_consent,
            )
            if not decision.authorized:
                record = {
                    "hook_id": h["id"],
                    "event": event,
                    "ok": False,
                    "blocked": True,
                    "reason": decision.reason,
                    "ts": time.time(),
                }
                with self._lock:
                    self._logs.append(record)
                results.append(record)
                continue
            try:
                res = h["handler"](ctx)
                record = {
                    "hook_id": h["id"],
                    "event": event,
                    "ok": True,
                    "blocked": False,
                    "result": res,
                    "ts": time.time(),
                }
            except Exception as exc:
                record = {
                    "hook_id": h["id"],
                    "event": event,
                    "ok": False,
                    "blocked": False,
                    "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                    "ts": time.time(),
                }
            with self._lock:
                self._logs.append(record)
            results.append(record)
        return results


_DEFAULT_MANAGER = HookManager()


def get_manager() -> HookManager:
    return _DEFAULT_MANAGER
