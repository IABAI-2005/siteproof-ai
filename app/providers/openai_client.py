"""Lazy OpenAI-compatible adapter implementing the same LLM interface."""

from typing import Any

from .llm_base import with_retries


class OpenAIClient:
    def __init__(self, api_key: str, model: str, base_url: str | None = None):
        if not model or not model.strip():
            raise ValueError("OpenAI model name is required; set LLM_MODEL in .env (see .env.example).")
        try:
            from openai import OpenAI
        except ImportError as error:
            raise RuntimeError("Install openai to use OpenAIClient") from error
        self.model = model.strip()
        self._client = OpenAI(api_key=api_key, base_url=base_url or None)

    def generate_text(self, prompt: str) -> str:
        response = with_retries(lambda: self._client.chat.completions.create(
            model=self.model, messages=[{"role": "user", "content": prompt}]))
        return response.choices[0].message.content or ""

    def generate_structured(self, prompt: str, schema: type[Any]) -> Any:
        text = self.generate_text(prompt)
        return schema.model_validate_json(text)
