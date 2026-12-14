"""Environment-backed application settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration shared by the application components."""

    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash"
    llm_api_key: str = ""
    openai_base_url: str = ""
    whisper_model_size: str = "small"
    embedding_model: str = "all-MiniLM-L6-v2"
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
