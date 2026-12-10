"""Централизованный Network/Egress Manager для Mikee (NET-001).

Контролирует исходящий сетевой трафик по категориям запросов и классам данных:
Public / Internal / User Data / Confidential / Secrets.
Блокирует облачный ИИ-инференс, утечку секретов, SSRF и несанкционированную отправку данных.
"""
from collections import deque
from dataclasses import dataclass
import ipaddress
import re
import threading
import time
import urllib.parse

import config

DATA_PUBLIC = "Public"
DATA_INTERNAL = "Internal"
DATA_USER_DATA = "User Data"
DATA_CONFIDENTIAL = "Confidential"
DATA_SECRETS = "Secrets"

VALID_DATA_CLASSES = frozenset({
    DATA_PUBLIC,
    DATA_INTERNAL,
    DATA_USER_DATA,
    DATA_CONFIDENTIAL,
    DATA_SECRETS,
})

VALID_CATEGORIES = frozenset({
    "public_search",
    "docs_fetch",
    "dependency_download",
    "plugin_network",
    "mcp_remote",
    "external_upload",
    "cloud_ai",
})

# Известные облачные LLM API-хосты — всегда запрещены политикой локальности Mikee
BLOCKED_CLOUD_AI_HOSTS = frozenset({
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "api.groq.com",
    "openrouter.ai",
    "api.mistral.ai",
    "api.deepseek.com",
    "api.together.xyz",
    "api.cohere.com",
    "api.perplexity.ai",
})

_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)(?:api[_-]?key|password|passwd|secret|access[_-]?token)\s*[:=]\s*[^\s&]{6,}"),
)

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def contains_secret_pattern(text: str) -> bool:
    """Проверить, содержит ли строка признаки секрета/токена/ключа."""
    raw = str(text or "")
    if not raw:
        return False
    return any(p.search(raw) for p in _SECRET_PATTERNS)


def _is_private_or_local_host(host: str) -> bool:
    h = str(host or "").strip().lower().strip("[]")
    if not h:
        return True
    if h in _LOOPBACK_HOSTS or h.endswith(".local") or h.endswith(".internal"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return bool(
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return False


def _is_cloud_ai_host(host: str) -> bool:
    h = str(host or "").strip().lower()
    if h in BLOCKED_CLOUD_AI_HOSTS:
        return True
    return any(h.endswith("." + blocked) for blocked in BLOCKED_CLOUD_AI_HOSTS)


@dataclass(frozen=True)
class EgressDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str
    category: str
    data_class: str
    host: str


@dataclass(frozen=True)
class EgressAuditEntry:
    """Только метаданные (без query-параметров, payload и секретов)."""

    timestamp: float
    host: str
    category: str
    data_class: str
    allowed: bool
    requires_confirmation: bool
    reason: str


class EgressManager:
    """Единая точка политики исходящих сетевых запросов Mikee."""

    def __init__(self, *, audit_limit: int = 300):
        self._lock = threading.RLock()
        self._audit = deque(maxlen=max(10, int(audit_limit)))

    def _record(self, decision: EgressDecision) -> EgressDecision:
        entry = EgressAuditEntry(
            timestamp=time.time(),
            host=decision.host[:120],
            category=decision.category[:40],
            data_class=decision.data_class[:32],
            allowed=decision.allowed,
            requires_confirmation=decision.requires_confirmation,
            reason=decision.reason[:200],
        )
        with self._lock:
            self._audit.append(entry)
        return decision

    def audit_log(self, limit: int = 100) -> tuple:
        with self._lock:
            items = list(self._audit)
        return tuple(items[-max(1, int(limit)):])

    def clear_audit_log(self) -> None:
        with self._lock:
            self._audit.clear()

    def evaluate(
        self,
        url: str,
        *,
        category: str = "public_search",
        data_class: str = DATA_PUBLIC,
        payload_preview: str = "",
        explicit_consent: bool = False,
        allow_loopback: bool = False,
    ) -> EgressDecision:
        """Проверить исходящий запрос по схеме, хосту, SSRF, политике локальности ИИ, секретам и классу данных."""
        cat = str(category or "").strip()
        dcls = str(data_class or DATA_PUBLIC).strip()
        parsed = urllib.parse.urlparse(str(url or "").strip())
        scheme = (parsed.scheme or "").lower()
        host = (parsed.hostname or "").lower()

        if cat not in VALID_CATEGORIES:
            return self._record(EgressDecision(False, True, f"неизвестная категория egress: {cat}", cat, dcls, host))
        if dcls not in VALID_DATA_CLASSES:
            return self._record(EgressDecision(False, True, f"неизвестный класс данных: {dcls}", cat, dcls, host))

        # 1. Облачный ИИ-инференс запрещён безусловно
        if cat == "cloud_ai" or _is_cloud_ai_host(host):
            return self._record(
                EgressDecision(False, False, "облачный ИИ-инференс запрещён политикой локальности Mikee", cat, dcls, host)
            )

        # 2. Секреты никогда не отправляются вовне
        if dcls == DATA_SECRETS or contains_secret_pattern(url) or contains_secret_pattern(payload_preview):
            return self._record(
                EgressDecision(False, False, "обнаружены секреты/учётные данные: исходящая передача заблокирована", cat, dcls, host)
            )

        # 3. Разрешены только HTTP(S)
        if scheme not in ("http", "https") or not host:
            return self._record(
                EgressDecision(False, False, "недопустимая схема или пустой хост (разрешены только http/https)", cat, dcls, host)
            )

        # 4. Локальный loopback разрешён только когда явно допускается (например, локальный Ollama)
        is_local = _is_private_or_local_host(host)
        if is_local:
            if allow_loopback and host in _LOOPBACK_HOSTS:
                return self._record(EgressDecision(True, False, "локальный loopback разрешён", cat, dcls, host))
            return self._record(
                EgressDecision(False, False, "SSRF-защита: обращение к локальному/приватному адресу заблокировано", cat, dcls, host)
            )

        # 5. Глобальный выключатель сети
        if not getattr(config, "NETWORK_ENABLED", True):
            return self._record(
                EgressDecision(False, False, "сетевой доступ отключён (NETWORK_ENABLED=False)", cat, dcls, host)
            )

        # 6. Внутренние, пользовательские и конфиденциальные данные запрещено слать в публичный поиск
        if cat in ("public_search", "docs_fetch") and dcls != DATA_PUBLIC:
            return self._record(
                EgressDecision(False, True, f"данные класса {dcls} не могут передаваться в {cat}", cat, dcls, host)
            )

        # 7. Чувствительные категории и классы данных требуют явного согласия
        needs_consent = (
            dcls in (DATA_INTERNAL, DATA_USER_DATA, DATA_CONFIDENTIAL)
            or cat in ("dependency_download", "plugin_network", "mcp_remote", "external_upload")
        )
        if needs_consent and not explicit_consent:
            return self._record(
                EgressDecision(False, True, f"требуется явное подтверждение для {cat} ({dcls})", cat, dcls, host)
            )

        return self._record(
            EgressDecision(
                True,
                False,
                "явное согласие получено" if needs_consent else "публичный запрос разрешён",
                cat,
                dcls,
                host,
            )
        )


EGRESS = EgressManager()
