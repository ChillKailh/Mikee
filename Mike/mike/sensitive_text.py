"""Общие правила фильтрации секретов в текстовых данных проекта Mike."""
import re


SENSITIVE_TEXT = re.compile(
    r"\b[A-Z0-9_.-]*(?:password|passwd|passcode|pin|cvv|cvc|credit[ _-]?card(?:[ _-]?number)?|card[ _-]?number|bank[ _-]?account|security[ _-]?code|access[ _-]?code|authentication[ _-]?code|backup[ _-]?code|recovery[ _-]?phrase|seed[ _-]?phrase|passport(?:[ _-]?number)?|national[ _-]?id|social[ _-]?security|ssn|tax[ _-]?id|date[ _-]?of[ _-]?birth|birth[ _-]?date|dob|driver[ _-]?license|home[ _-]?address|address|location|geolocation|gps|coordinates|парол\w*|token|access[_ -]?token|refresh[_ -]?token|"
    r"api[_ -]?key|secret|authorization|credential|private[_ -]?key)[A-Z0-9_.-]*"
    r"[\x22\x27]?\s*(?:=|:|is|равен|это)\s*[\x22\x27]?\S+|"
    r"://[^/\s:@]+:[^/\s@]+@|"
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|"
    r"(?<!\d)(?:\+?\d[\d(). -]{8,}\d)(?!\d)|"
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bgh[pousr]_[A-Za-z0-9_]{20,}\b|"
    r"\bgithub_pat_[A-Za-z0-9_]{20,}\b|\bxox[baprs]-[A-Za-z0-9-]{10,}\b|"
    r"\bsk-(?:live|test|proj-)[A-Za-z0-9_-]{10,}\b|\bAIza[0-9A-Za-z_-]{20,}\b|"
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----|-----BEGIN PGP PRIVATE KEY BLOCK-----|"
    r"\beyJ[A-Za-z0-9_-]{20,}",
    re.I,
)


def redact_sensitive_lines(text):
    """Скрыть секретные строки и целые многострочные PEM/SSH/PGP-блоки."""
    lines = []
    in_private_key = False
    for line in str(text or "").splitlines():
        is_begin = bool(re.search(
            r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"
            r"|-----BEGIN PGP PRIVATE KEY BLOCK-----",
            line, re.I,
        ))
        is_end = bool(re.search(
            r"-----END (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"
            r"|-----END PGP PRIVATE KEY BLOCK-----",
            line, re.I,
        ))
        if is_begin:
            in_private_key = not is_end
            lines.append("[строка скрыта: приватный ключ]")
            continue
        if in_private_key:
            lines.append("[строка скрыта: приватный ключ]")
            if is_end:
                in_private_key = False
            continue
        if SENSITIVE_TEXT.search(line):
            lines.append("[строка скрыта: возможный секрет]")
        else:
            lines.append(line)
    return "\n".join(lines)

