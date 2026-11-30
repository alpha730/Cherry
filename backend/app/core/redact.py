"""Secret scrubbing. Secrets must never reach logs, api_calls.params or api_cache keys."""
from typing import Any

from app.core.config import get_settings

# Query/body parameter names that carry credentials. Matched case-insensitively.
SECRET_PARAM_NAMES = frozenset({"api_key", "apikey", "key", "token", "access_token", "authorization"})
MASK = "***"


def strip_secret_params(params: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of params with credential params removed and secret values masked."""
    clean: dict[str, Any] = {}
    for k, v in params.items():
        if k.lower() in SECRET_PARAM_NAMES:
            continue
        clean[k] = redact(v) if isinstance(v, str) else v
    return clean


def redact(text: str, extra_secrets: list[str] | None = None) -> str:
    """Replace every loaded secret value occurring in text with ***."""
    if not text:
        return text
    secrets = get_settings().secret_values() + (extra_secrets or [])
    for s in sorted(set(secrets), key=len, reverse=True):
        if s and len(s) >= 6:
            text = text.replace(s, MASK)
    return text


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    out = {}
    for k, v in headers.items():
        if k.lower() in {"authorization", "x-goog-api-key", "cookie", "set-cookie"}:
            out[k] = MASK
        else:
            out[k] = redact(v)
    return out
