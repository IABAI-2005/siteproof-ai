"""Environment-driven provider factory."""

from app.config import Settings

from .gemini_client import GeminiClient
from .openai_client import OpenAIClient


def create_llm_client(settings: Settings | None = None):
    settings = settings or Settings()
    provider = settings.llm_provider.lower()
    if provider == "gemini":
        return GeminiClient(settings.llm_api_key, settings.require_llm_model())
    if provider == "openai":
        return OpenAIClient(settings.llm_api_key, settings.require_llm_model(), settings.openai_base_url)
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")
