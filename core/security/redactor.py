"""Central secret redaction utility for logs, HTML dumps, traces, and checkpoints."""
from __future__ import annotations

import re
from typing import Any

_REDACTED = "[REDACTED]"

_SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|set-cookie|otp|totp|cvv|ssn|private[_-]?key|session[_-]?id)",
    re.IGNORECASE,
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Authorization headers / Bearer tokens
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{12,}", re.IGNORECASE), r"\1" + _REDACTED),
    # JWTs
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), _REDACTED),
    # OpenAI / Anthropic / Google / GitHub / Slack / AWS key prefixes
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|xox[baprs]-[A-Za-z0-9-]{16,}|AKIA[0-9A-Z]{16})\b"), _REDACTED),
    # Inline password/secret/token query params or JSON pairs
    (re.compile(r'((?:password|passwd|token|api[_-]?key|secret|access_token|refresh_token)["\']?\s*[:=]\s*["\']?)([^"\'\s&,}]{4,})', re.IGNORECASE), r"\1" + _REDACTED),
    # Cookie headers
    (re.compile(r"(?im)^((?:cookie|set-cookie|authorization)\s*:\s*).+$"), r"\1" + _REDACTED),
]

_HTML_PASSWORD_VALUE_RE = re.compile(
    r'(<input\b[^>]*type=["\']password["\'][^>]*value=["\'])([^"\']*)(["\'])',
    re.IGNORECASE,
)


def redact_text(text: str) -> str:
    """Masks bearer tokens, JWTs, API keys, cookies, and inline credentials."""
    if not text:
        return text
    out = text
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_html(html: str, max_chars: int = 250_000) -> str:
    """Redacts password values and secrets from HTML snapshots and caps output size."""
    if not html:
        return html
    out = _HTML_PASSWORD_VALUE_RE.sub(r"\1" + _REDACTED + r"\3", html)
    out = redact_text(out)
    if len(out) > max_chars:
        out = out[:max_chars] + f"\n<!-- TRUNCATED original_length={len(html)} -->\n"
    return out


def redact_data(value: Any) -> Any:
    """Recursively redacts sensitive keys and secret-like string values inside dicts/lists."""
    if isinstance(value, dict):
        sanitized: dict[Any, Any] = {}
        for k, v in value.items():
            if isinstance(k, str) and _SENSITIVE_KEY_RE.search(k):
                sanitized[k] = _REDACTED
            else:
                sanitized[k] = redact_data(v)
        return sanitized
    if isinstance(value, list):
        return [redact_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_data(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value
