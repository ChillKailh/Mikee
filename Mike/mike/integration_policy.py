"""Conservative name-based policy for auto-approving clearly read-only integrations."""
import json
import os
import re
import tempfile
import threading

from tool_registry import ToolDescriptor, ToolRegistry


_ALLOWLIST_LOCK = threading.RLock()
_ALLOWLIST_MAX_ENTRIES = 5000
_ALLOWLIST_MAX_FILE_BYTES = 5 * 1024 * 1024
_ALLOWLIST_MAX_NAME_LENGTH = 200


def _valid_allowlist_name(item):
    return (isinstance(item, str) and 0 < len(item) <= _ALLOWLIST_MAX_NAME_LENGTH
            and not any(ord(char) < 32 or ord(char) == 127 for char in item))


_READ_APPROVAL_REGISTRY = ToolRegistry()
_READ_APPROVAL_REGISTRY.register(ToolDescriptor(
    "mcp.read_candidate", "mcp", "read", auto_approve=True
))


_SENSITIVE_NAME_FRAGMENTS = (
    "secret", "token", "password", "credential", "private", "apikey", "accesskey", "auth", "oauth", "account", "billing", "payment", "invoice", "user", "profile", "email", "contact", "phone", "address", "personal", "pii", "профил", "контакт", "телефон", "адрес", "персональ", "личн", "пользовател", "аккаунт", "счет", "платеж", "оплат", "почт", "клиент", "банк", "карт", "финанс", "счёт", "passport", "passports", "ssn", "socialsecurity", "nationalid", "identity", "dob", "birthdate", "tax", "location", "geolocation", "gps", "ipaddress", "ip_address", "местополож", "геолокац", "паспорт", "идентификац", "налог",
)


_READ_VERBS = frozenset({
    "list", "get", "search", "fetch", "read", "query", "find", "describe", "view", "show",
})
_NEVER_AUTO = frozenset({
    "access", "token", "secret", "key", "password", "credential", "permission",
    "add", "append", "approve", "archive", "assign", "cancel", "checkout", "clear",
    "close", "commit", "complete", "create", "delete", "deploy", "download", "drop",
    "edit", "execute", "export", "follow", "grant", "import", "insert", "invite",
    "launch", "like", "link", "merge", "move", "patch", "post", "publish", "purchase",
    "put", "react", "remove", "rename", "replace", "reset", "resolve", "restore",
    "revoke", "run", "send", "set", "share", "start", "stop", "subscribe", "sync",
    "transfer", "trigger", "unarchive", "unlink", "unsubscribe", "update", "upload",
    "write", "restart", "pause", "resume", "submit", "star", "make", "upsert",
    "mutate", "modify", "configure", "enable", "disable", "connect", "disconnect",
    "save", "store", "schedule", "unschedule", "comment", "reply", "respond", "mark",
    "lock", "unlock", "release", "accept", "reject", "decline", "block", "unblock",
    "generate", "build", "provision", "unfollow", "unshare",
})


def integration_auto_allowed(tool):
    """Allow only clearly read-oriented names; ambiguous or mixed actions require confirmation.

    MCP tool descriptions are untrusted, so this is deliberately only a conservative
    name heuristic. Explicit user-configured allowlists remain a separate decision.
    """
    if not isinstance(tool, str) or not tool.strip():
        return False

    action = tool.rsplit("__", 1)[-1].casefold()
    tokens = re.findall(r"[a-z0-9]+", action)
    full_name_tokens = re.findall(r"[a-z0-9]+|[а-яё]+", tool.casefold())
    sensitive_identity_combo = (
        ("social" in full_name_tokens and "security" in full_name_tokens)
        or ("national" in full_name_tokens and any(
            token in full_name_tokens for token in ("id", "identifier", "identity")
        ))
        or ("birth" in full_name_tokens and "date" in full_name_tokens)
        or ("date" in full_name_tokens and any(
            token.startswith("рожд") for token in full_name_tokens
        ))
        or ("birth" in full_name_tokens and any(
            token.startswith("рожд") for token in full_name_tokens
        ))
        or ("дата" in full_name_tokens and any(
            token.startswith("рожд") for token in full_name_tokens
        ))
    )
    if not tokens or sensitive_identity_combo or any(
        token in _NEVER_AUTO or (token.endswith("s") and token[:-1] in _NEVER_AUTO)
        for token in tokens
    ) or any(
        fragment in token for token in full_name_tokens
        for fragment in _SENSITIVE_NAME_FRAGMENTS
    ):
        return False

    # Some providers prefix an operation with their service name (for example
    # "notion-search-pages"). Strip one non-verb prefix only after the risk scan.
    if tokens[0] not in _READ_VERBS:
        if len(tokens) < 2 or tokens[1] not in _READ_VERBS:
            return False
        tokens = tokens[1:]

    # Name heuristic only identifies a candidate. The explicit descriptor policy
    # remains the final gate; this adapter does not change confirmation defaults.
    return bool(tokens and tokens[0] in _READ_VERBS) and \
        _READ_APPROVAL_REGISTRY.evaluate("mcp.read_candidate").auto_allowed


def load_integration_allowlist(path):
    """Read the explicit permanent allowlist; malformed or unavailable files fail closed."""
    with _ALLOWLIST_LOCK:
        try:
            with open(path, encoding="utf-8") as source:
                if os.fstat(source.fileno()).st_size > _ALLOWLIST_MAX_FILE_BYTES:
                    return set()
                data = json.load(source)
        except (OSError, UnicodeError, json.JSONDecodeError):
            return set()
        if not isinstance(data, list) or len(data) > _ALLOWLIST_MAX_ENTRIES:
            return set()
        # Treat malformed persisted state as a whole-file failure rather than
        # silently retaining only a subset of potentially ambiguous entries.
        if any(not _valid_allowlist_name(item) for item in data):
            return set()
        return set(data)


def write_integration_allowlist(path, tools):
    """Atomically persist confirmed tool names; return False without damaging the old file."""
    fd = None
    temporary = None
    try:
        target = os.fspath(path)
        if not isinstance(target, str) or not target:
            return False
        target = os.path.abspath(target)
        allowed = sorted({
            tool for tool in tools if _valid_allowlist_name(tool)
        })
        if len(allowed) > _ALLOWLIST_MAX_ENTRIES:
            return False
        with _ALLOWLIST_LOCK:
            fd, temporary = tempfile.mkstemp(
                prefix=".integrations_allow_", suffix=".tmp",
                dir=os.path.dirname(target),
            )
            stream = os.fdopen(fd, "w", encoding="utf-8")
            fd = None
            with stream:
                json.dump(allowed, stream, ensure_ascii=False, indent=1)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            temporary = None
            return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def add_integration_allowlist(path, tool):
    """Merge one explicit user-approved tool without losing concurrent additions."""
    if not _valid_allowlist_name(tool):
        return False
    with _ALLOWLIST_LOCK:
        allowed = load_integration_allowlist(path)
        allowed.add(tool)
        return write_integration_allowlist(path, allowed)
