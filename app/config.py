"""Environment-backed application settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration shared by the application components."""

    llm_provider: str = "gemini"
    llm_model: str = ""
    llm_api_key: str = ""
    openai_base_url: str = ""
    whisper_model_size: str = ""
    embedding_model: str = ""
    confidence_threshold: float = 0.75
    needs_info_reminder_days: int = 2
    awaiting_client_reminder_days: int = 5
    database_path: str = "./data/siteproof.db"
    chroma_path: str = "./data/chroma"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    def require_llm_model(self) -> str:
        """Return the configured LLM model name or raise a clear configuration error."""
        model = self.llm_model.strip()
        if not model:
            raise ValueError("LLM_MODEL is required. Set LLM_MODEL in .env (see .env.example).")
        return model
