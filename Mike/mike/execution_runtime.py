"""Единый контекст выполнения, версионируемый протокол агентов и ToolRuntime поверх tool_registry.PERMISSIONS.

Не создаёт второй Permission Manager: все решения о разрешениях проходят через
единый реестр `tool_registry.PERMISSIONS` (fail-closed).
"""
from dataclasses import dataclass, field
import os
import threading
import time
import uuid

import tool_registry

SCHEMA_VERSION = "1.0"

VALID_AGENT_ROLES = frozenset({
    "orchestrator",
    "planning",
    "research",
    "coding",
    "computer",
    "learning",
    "browser",
    "verification",
    "security",
})

VALID_EVENT_TYPES = frozenset({
    "TaskStarted",
    "TaskProgress",
    "ToolRequested",
    "PermissionRequired",
    "ToolExecuted",
    "VerificationStarted",
    "VerificationCompleted",
    "TaskPaused",
    "TaskFailed",
    "TaskCancelled",
    "TaskCompleted",
})

# Иерархия уровней разрешений (A -> B -> C -> D)
PERMISSION_LEVEL_ORDER = {"A": 1, "B": 2, "C": 3, "D": 4}
EFFECT_TO_LEVEL = {
    "read": "A",
    "write": "B",
    "destructive": "C",
    "system": "C",
    "secret": "D",
}


@dataclass(frozen=True)
class AgentEvent:
    """Структурированное событие жизненного цикла задачи (без секретов и сырых аргументов)."""

    event_type: str
    task_id: str
    session_id: str
    agent_id: str
    timestamp: float = field(default_factory=time.time)
    tool_name: str = ""
    status: str = ""
    detail: str = ""
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self):
        if self.event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"неизвестный тип события агента: {self.event_type}")

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "event_type": self.event_type,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "agent_id": self.agent_id,
            "timestamp": self.timestamp,
            "tool_name": self.tool_name,
            "status": self.status,
            "detail": str(self.detail)[:300],
        }


@dataclass(frozen=True)
class AgentMessage:
    """Версионируемый контракт передачи задачи между оркестратором и ролями агентов."""

    goal: str
    sender: str
    recipient: str
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    parent_task_id: str = ""
    input_refs: tuple = ()
    output_contract: str = ""
    allowed_tools: tuple = ()
    permission_scope: str = "A"
    resource_budget: dict = field(default_factory=lambda: {"max_steps": 8, "timeout_sec": 120})
    deadline: float = 0.0
    status: str = "created"
    result: str = ""
    errors: tuple = ()
    verification: dict = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self):
        if not str(self.goal or "").strip():
            raise ValueError("goal не может быть пустым")
        if self.sender not in VALID_AGENT_ROLES:
            raise ValueError(f"неизвестная роль отправителя: {self.sender}")
        if self.recipient not in VALID_AGENT_ROLES:
            raise ValueError(f"неизвестная роль получателя: {self.recipient}")
        if self.permission_scope not in PERMISSION_LEVEL_ORDER:
            raise ValueError(f"недопустимый уровень разрешений: {self.permission_scope}")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"неподдерживаемая версия схемы: {self.schema_version}")

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "parent_task_id": self.parent_task_id,
            "sender": self.sender,
            "recipient": self.recipient,
            "goal": self.goal,
            "input_refs": list(self.input_refs),
            "output_contract": self.output_contract,
            "allowed_tools": list(self.allowed_tools),
            "permission_scope": self.permission_scope,
            "resource_budget": dict(self.resource_budget or {}),
            "deadline": self.deadline,
            "status": self.status,
            "result": self.result,
            "errors": list(self.errors),
            "verification": dict(self.verification or {}),
        }


@dataclass
class ExecutionContext:
    """Единый контекст выполнения инструмента/задачи с контролем области, делегирования и отмены."""

    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    parent_task_id: str = ""
    mode: str = "chat"
    agent_id: str = "orchestrator"
    workspace_root: str = ""
    allowed_dirs: tuple = ()
    permission_scope: str = "B"
    allowed_tools: frozenset = field(default_factory=frozenset)
    delegation_depth: int = 0
    max_delegation_depth: int = 3
    tainted: bool = False
    taint_sources: tuple = ()
    deadline: float = 0.0
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self):
        if self.agent_id not in VALID_AGENT_ROLES:
            raise ValueError(f"неизвестный агент: {self.agent_id}")
        if self.permission_scope not in PERMISSION_LEVEL_ORDER:
            raise ValueError(f"недопустимый permission_scope: {self.permission_scope}")
        if self.delegation_depth < 0 or self.max_delegation_depth < 0:
            raise ValueError("глубина делегирования не может быть отрицательной")
        if self.workspace_root:
            self.workspace_root = os.path.abspath(self.workspace_root)
        if self.allowed_dirs:
            self.allowed_dirs = tuple(os.path.abspath(d) for d in self.allowed_dirs if str(d).strip())
        if not isinstance(self.allowed_tools, frozenset):
            self.allowed_tools = frozenset(self.allowed_tools)

    def is_cancelled(self) -> bool:
        return bool(self.cancel_event and self.cancel_event.is_set())

    def is_expired(self) -> bool:
        return bool(self.deadline and time.time() > self.deadline)

    def cancel(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()

    def mark_tainted(self, source: str) -> None:
        self.tainted = True
        src = str(source or "external")[:120]
        if src not in self.taint_sources:
            self.taint_sources = self.taint_sources + (src,)

    def is_path_allowed(self, target_path: str) -> bool:
        """Проверить, находится ли путь внутри разрешённой рабочей области."""
        if not target_path:
            return False
        roots = list(self.allowed_dirs)
        if self.workspace_root and self.workspace_root not in roots:
            roots.append(self.workspace_root)
        if not roots:
            return False
        abs_target = os.path.realpath(os.path.abspath(target_path))
        for root in roots:
            abs_root = os.path.realpath(os.path.abspath(root))
            try:
                if os.path.commonpath([abs_root, abs_target]) == abs_root:
                    return True
            except ValueError:
                continue
        return False

    def delegate(
        self,
        *,
        recipient: str,
        allowed_tools=None,
        permission_scope: str = None,
        allowed_dirs=None,
        deadline: float = 0.0,
    ) -> "ExecutionContext":
        """Создать дочерний ExecutionContext с сужением полномочий и контролем глубины."""
        if recipient not in VALID_AGENT_ROLES:
            raise ValueError(f"неизвестная роль получателя: {recipient}")
        next_depth = self.delegation_depth + 1
        if next_depth > self.max_delegation_depth:
            raise PermissionError(
                f"превышена максимальная глубина делегирования ({self.max_delegation_depth})"
            )

        # Запрет повышения уровня разрешений
        req_scope = permission_scope or self.permission_scope
        if req_scope not in PERMISSION_LEVEL_ORDER:
            raise ValueError(f"недопустимый permission_scope: {req_scope}")
        if PERMISSION_LEVEL_ORDER[req_scope] > PERMISSION_LEVEL_ORDER[self.permission_scope]:
            raise PermissionError(
                f"запрещено повышение прав при делегировании: {self.permission_scope} -> {req_scope}"
            )

        # Сужение списка инструментов
        if allowed_tools is None:
            child_tools = self.allowed_tools
        else:
            req_tools = frozenset(allowed_tools)
            if self.allowed_tools and not req_tools.issubset(self.allowed_tools):
                extra = sorted(req_tools - self.allowed_tools)
                raise PermissionError(
                    f"запрещено расширение списка инструментов при делегировании: {extra}"
                )
            child_tools = req_tools

        # Сужение каталогов
        if allowed_dirs is None:
            child_dirs = self.allowed_dirs
        else:
            req_dirs = tuple(os.path.abspath(d) for d in allowed_dirs if str(d).strip())
            if req_dirs and not (self.allowed_dirs or self.workspace_root):
                raise PermissionError("нельзя делегировать каталог: у родителя нет разрешённой файловой области")
            for d in req_dirs:
                if not self.is_path_allowed(d):
                    raise PermissionError(f"каталог вне разрешённой области родителя: {d}")
            child_dirs = req_dirs

        # Дедлайн не может превышать родительский
        eff_deadline = self.deadline
        if deadline:
            eff_deadline = min(self.deadline, deadline) if self.deadline else deadline

        return ExecutionContext(
            task_id=uuid.uuid4().hex[:12],
            session_id=self.session_id,
            parent_task_id=self.task_id,
            mode=self.mode,
            agent_id=recipient,
            workspace_root=self.workspace_root,
            allowed_dirs=child_dirs,
            permission_scope=req_scope,
            allowed_tools=child_tools,
            delegation_depth=next_depth,
            max_delegation_depth=self.max_delegation_depth,
            tainted=self.tainted,
            taint_sources=self.taint_sources,
            deadline=eff_deadline,
            cancel_event=self.cancel_event,
        )


@dataclass(frozen=True)
class ToolExecutionResult:
    ok: bool
    status: str
    value: object = None
    error: str = ""
    decision: tool_registry.ToolDecision = None
    verified: bool = False


class ToolRuntime:
    """Единая точка контролируемого исполнения инструментов поверх tool_registry.PERMISSIONS."""

    def __init__(self, registry: tool_registry.ToolRegistry = None, *, event_limit: int = 500):
        self.registry = registry or tool_registry.PERMISSIONS
        self._lock = threading.RLock()
        self._events: list[AgentEvent] = []
        self._event_limit = max(10, int(event_limit))

    def emit(self, event: AgentEvent) -> AgentEvent:
        with self._lock:
            self._events.append(event)
            if len(self._events) > self._event_limit:
                self._events = self._events[-self._event_limit:]
        return event

    def events(self, limit: int = 100) -> tuple:
        with self._lock:
            return tuple(self._events[-max(1, int(limit)):])

    def clear_events(self) -> None:
        with self._lock:
            self._events.clear()

    def execute(
        self,
        ctx: ExecutionContext,
        descriptor: tool_registry.ToolDescriptor,
        handler,
        args: dict = None,
        *,
        explicit_consent: bool = False,
        verify=None,
    ) -> ToolExecutionResult:
        """Выполнить инструмент в строгом порядке: отмена -> область -> taint -> PERMISSIONS -> запуск -> проверка."""
        if not isinstance(ctx, ExecutionContext):
            return ToolExecutionResult(False, "invalid_context", error="требуется ExecutionContext")
        if type(explicit_consent) is not bool:
            return ToolExecutionResult(
                False,
                "invalid_consent",
                error="explicit_consent должен иметь тип bool",
            )
        if not isinstance(descriptor, tool_registry.ToolDescriptor):
            decision = self.registry.evaluate_descriptor(None, explicit_consent=False)
            return ToolExecutionResult(False, "invalid_descriptor", error="некорректный ToolDescriptor", decision=decision)

        self.emit(AgentEvent(
            event_type="ToolRequested",
            task_id=ctx.task_id,
            session_id=ctx.session_id,
            agent_id=ctx.agent_id,
            tool_name=descriptor.name,
            status="requested",
        ))

        if ctx.is_cancelled():
            self.emit(AgentEvent(
                event_type="TaskCancelled",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="cancelled",
                detail="отменено до запуска инструмента",
            ))
            return ToolExecutionResult(False, "cancelled", error="операция отменена")

        if ctx.is_expired():
            self.emit(AgentEvent(
                event_type="TaskFailed",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="timeout",
                detail="истёк deadline задачи",
            ))
            return ToolExecutionResult(False, "timeout", error="истёк лимит времени задачи")

        # Проверка делегированного списка разрешённых инструментов
        if ctx.allowed_tools and descriptor.name not in ctx.allowed_tools:
            self.emit(AgentEvent(
                event_type="PermissionRequired",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="denied_scope",
                detail="инструмент вне allowed_tools агента",
            ))
            return ToolExecutionResult(False, "denied_scope", error=f"инструмент {descriptor.name} запрещён областью агента")

        # Проверка уровня разрешений контекста (A/B/C/D)
        required_level = EFFECT_TO_LEVEL.get(descriptor.effect, "D")
        if PERMISSION_LEVEL_ORDER[required_level] > PERMISSION_LEVEL_ORDER[ctx.permission_scope]:
            self.emit(AgentEvent(
                event_type="PermissionRequired",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="denied_level",
                detail=f"требуется уровень {required_level}, доступно {ctx.permission_scope}",
            ))
            return ToolExecutionResult(
                False,
                "denied_level",
                error=f"недостаточно прав: требуется уровень {required_level}, контекст {ctx.permission_scope}",
            )

        # Taint-защита: после недоверенных данных мутации всегда требуют явного подтверждения
        effective_consent = bool(explicit_consent)
        if ctx.tainted and descriptor.effect != "read" and not effective_consent:
            decision = self.registry.evaluate_descriptor(descriptor, explicit_consent=False)
            self.emit(AgentEvent(
                event_type="PermissionRequired",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="tainted_confirmation_required",
                detail="контекст помечен недоверенными данными",
            ))
            return ToolExecutionResult(
                False,
                "confirmation_required",
                error="требуется явное подтверждение после чтения внешних данных",
                decision=decision,
            )

        decision = self.registry.evaluate_descriptor(descriptor, explicit_consent=effective_consent)
        if not decision.authorized:
            self.emit(AgentEvent(
                event_type="PermissionRequired",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="confirmation_required",
                detail=decision.reason,
            ))
            return ToolExecutionResult(
                False,
                "confirmation_required",
                error=decision.reason,
                decision=decision,
            )

        try:
            call_args = args if isinstance(args, dict) else {}
            value = handler(**call_args) if call_args else handler()
        except Exception as exc:
            self.emit(AgentEvent(
                event_type="TaskFailed",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="error",
                detail=f"{type(exc).__name__}",
            ))
            return ToolExecutionResult(False, "error", error=f"{type(exc).__name__}: {exc}", decision=decision)

        verified = True
        if callable(verify):
            self.emit(AgentEvent(
                event_type="VerificationStarted",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="verifying",
            ))
            try:
                verified = bool(verify(value))
            except Exception:
                verified = False
            self.emit(AgentEvent(
                event_type="VerificationCompleted",
                task_id=ctx.task_id,
                session_id=ctx.session_id,
                agent_id=ctx.agent_id,
                tool_name=descriptor.name,
                status="verified" if verified else "verification_failed",
            ))
            if not verified:
                return ToolExecutionResult(
                    False,
                    "verification_failed",
                    value=value,
                    error="постусловие инструмента не пройдено",
                    decision=decision,
                    verified=False,
                )

        self.emit(AgentEvent(
            event_type="ToolExecuted",
            task_id=ctx.task_id,
            session_id=ctx.session_id,
            agent_id=ctx.agent_id,
            tool_name=descriptor.name,
            status="ok",
        ))
        return ToolExecutionResult(True, "ok", value=value, decision=decision, verified=verified)


RUNTIME = ToolRuntime(tool_registry.PERMISSIONS)


def create_voice_execution_context(
    permission_scope: str = "B",
    *,
    session_id: str = "",
    tainted: bool = False,
    allowed_tools=(),
) -> ExecutionContext:
    """Создать ExecutionContext для голосового режима под единым ToolRuntime."""
    kwargs = {
        "mode": "voice",
        "agent_id": "orchestrator",
        "permission_scope": permission_scope,
        "tainted": bool(tainted),
        "allowed_tools": frozenset(allowed_tools or ()),
    }
    if session_id:
        kwargs["session_id"] = str(session_id)
    return ExecutionContext(**kwargs)


def voice_tool_descriptor(
    tool_name: str,
    *,
    effect: str = "read",
    sensitive: bool = False,
    title: str = "",
    description: str = "",
) -> tool_registry.ToolDescriptor:
    """Построить строгий ToolDescriptor для голосового действия без обхода PERMISSIONS."""
    eff = effect if effect in ("read", "write", "destructive", "system", "secret") else "write"
    is_sensitive = bool(sensitive) or eff == "secret"
    can_auto = (eff == "read") and (not is_sensitive)
    return tool_registry.ToolDescriptor(
        name=str(tool_name),
        origin="builtin" if can_auto else "desktop",
        effect=eff,
        title=title or f"Voice: {tool_name}",
        description=description or "Голосовое действие через единый ToolRuntime.",
        auto_approve=can_auto,
        sensitive=is_sensitive,
    )


def execute_voice_action(
    tool_name: str,
    handler,
    *,
    ctx: ExecutionContext = None,
    explicit_consent: bool = False,
    effect: str = "read",
    sensitive: bool = False,
    verify=None,
) -> ToolExecutionResult:
    """Выполнить голосовое действие через единый ToolRuntime + tool_registry.PERMISSIONS."""
    v_ctx = ctx or create_voice_execution_context()
    desc = voice_tool_descriptor(tool_name, effect=effect, sensitive=sensitive)
    return RUNTIME.execute(
        v_ctx,
        desc,
        handler,
        explicit_consent=bool(explicit_consent),
        verify=verify,
    )
