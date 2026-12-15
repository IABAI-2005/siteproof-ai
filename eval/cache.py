"""Content-addressed on-disk wrapper for provider-neutral LLM responses."""

import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.providers.llm_base import with_retries


class CachedLLMClient:
    def __init__(
        self,
        llm_client,
        cache_dir: str | Path,
        *,
        provider: str,
        model: str,
        retries: int = 3,
        backoff_seconds: float = 0.5,
    ):
        self.llm_client = llm_client
        self.cache_dir = Path(cache_dir)
        self.provider = provider
        self.model = model
        self.retries = retries
        self.backoff_seconds = backoff_seconds

    def _path(self, operation: str, prompt: str, schema: type[Any] | None = None) -> Path:
        schema_name = f"{schema.__module__}.{schema.__qualname__}" if schema else ""
        key_material = json.dumps(
            [self.provider, self.model, operation, schema_name, prompt],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return self.cache_dir / f"{hashlib.sha256(key_material).hexdigest()}.json"

    @staticmethod
    def _read(path: Path) -> dict | None:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None

    def _write(self, path: Path, payload: dict) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(f".{uuid4().hex}.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)

    def generate_structured(self, prompt: str, schema: type[Any]) -> Any:
        path = self._path("structured", prompt, schema)
        cached = self._read(path)
        if cached is not None:
            return schema.model_validate(cached["value"])

        result = with_retries(
            lambda: self.llm_client.generate_structured(prompt, schema),
            retries=self.retries,
            backoff_seconds=self.backoff_seconds,
        )
        parsed = result if isinstance(result, schema) else schema.model_validate(result)
        self._write(path, {"value": parsed.model_dump(mode="json")})
        return parsed

    def generate_text(self, prompt: str) -> str:
        path = self._path("text", prompt)
        cached = self._read(path)
        if cached is not None:
            return str(cached["value"])

        result = with_retries(
            lambda: self.llm_client.generate_text(prompt),
            retries=self.retries,
            backoff_seconds=self.backoff_seconds,
        )
        self._write(path, {"value": result})
        return result
