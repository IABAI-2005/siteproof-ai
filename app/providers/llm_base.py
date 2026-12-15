"""Provider-neutral LLM protocol and retry helper."""

from collections.abc import Mapping
import re
from typing import Any, Protocol


class LLMClient(Protocol):
    def generate_structured(self, prompt: str, schema: type[Any]) -> Any: ...
    def generate_text(self, prompt: str) -> str: ...


_RETRY_AFTER_RE = re.compile(r"retry in\s+(\d+(?:\.\d+)?)\s*(ms|s|m|h)(?![a-z])", re.IGNORECASE)


def is_rate_limit_error(error: Exception) -> bool:
    text = str(error).lower()
    return (
        "429" in text
        or "rate limit" in text
        or "resource exhausted" in text
        or "resource_exhausted" in text
        or "503" in text
        or "unavailable" in text
    )


def is_exhausted_quota_error(error: Exception) -> bool:
    """Return True for hard quota exhaustion that will not clear within a short retry.

    Gemini reports daily free-tier exhaustion as ``429 RESOURCE_EXHAUSTED`` with a
    ``Please retry in 12h...`` hint. Sleeping through the normal retry schedule cannot
    succeed, so callers should degrade immediately instead of retrying.
    """
    text = str(error).lower()
    if not any(marker in text for marker in ("resource_exhausted", "resource exhausted", "quota")):
        return False
    match = _RETRY_AFTER_RE.search(text)
    if match:
        value = float(match.group(1))
        seconds = value * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[match.group(2).lower()]
        return seconds > 60
    return any(marker in text for marker in ("per day", "daily", "billing"))


def is_provider_unavailable(error: Exception) -> bool:
    """Return True when the configured AI provider cannot serve a request.

    This is intentionally narrower than ``except Exception``: malformed inputs and
    programmer errors must still surface instead of being silently replaced by the
    deterministic fallback.
    """
    if is_rate_limit_error(error):
        return True
    if isinstance(error, (ConnectionError, TimeoutError, ImportError)):
        return True
    text = str(error).lower()
    return any(token in text for token in (
        "api key is required",
        "model name is required",
        "install google-genai",
        "provider is not configured",
        "provider is not available",
        "connection reset",
        "connection refused",
        "timed out",
    ))


def with_retries(call, retries: int = 3, backoff_seconds: float = 0.5):
    import time

    for attempt in range(retries + 1):
        try:
            return call()
        except Exception as error:
            if (
                attempt >= retries
                or not is_rate_limit_error(error)
                or is_exhausted_quota_error(error)
            ):
                raise
            time.sleep(backoff_seconds * (2**attempt))
