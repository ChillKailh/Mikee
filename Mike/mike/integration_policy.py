"""Conservative name-based policy for auto-approving clearly read-only integrations."""
import re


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
    if not tokens or any(
        token in _NEVER_AUTO or (token.endswith("s") and token[:-1] in _NEVER_AUTO)
        for token in tokens
    ):
        return False

    # Some providers prefix an operation with their service name (for example
    # "notion-search-pages"). Strip one non-verb prefix only after the risk scan.
    if tokens[0] not in _READ_VERBS:
        if len(tokens) < 2 or tokens[1] not in _READ_VERBS:
            return False
        tokens = tokens[1:]

    return bool(tokens and tokens[0] in _READ_VERBS)
