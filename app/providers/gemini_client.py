"""Lazy Google Gemini adapter."""

from typing import Any

from .llm_base import with_retries


class GeminiClient:
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash"):
        if not api_key:
            raise ValueError("Gemini API key is required")
        try:
            from google import genai
        except ImportError as error:
            raise RuntimeError("Install google-genai to use GeminiClient") from error
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def generate_text(self, prompt: str) -> str:
        response = with_retries(lambda: self._client.models.generate_content(model=self.model, contents=prompt))
        return response.text or ""

    def generate_structured(self, prompt: str, schema: type[Any]) -> Any:
        response = with_retries(lambda: self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"response_mime_type": "application/json", "response_schema": schema},
        ))
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            return parsed
        return schema.model_validate_json(response.text)
