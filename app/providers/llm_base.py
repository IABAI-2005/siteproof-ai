"""Provider-neutral LLM protocol and retry helper."""

from collections.abc import Mapping
from typing import Any, Protocol


class LLMClient(Protocol):
    def generate_structured(self, prompt: str, schema: type[Any]) -> Any: ...
    def generate_text(self, prompt: str) -> str: ...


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


def with_retries(call, retries: int = 3, backoff_seconds: float = 0.5):
    import time

    for attempt in range(retries + 1):
        try:
            return call()
        except Exception as error:
            if attempt >= retries or not is_rate_limit_error(error):
                raise
            time.sleep(backoff_seconds * (2**attempt))
