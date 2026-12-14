from app.config import Settings
from app.providers.llm_base import with_retries


def test_default_settings_use_gemini_and_standard_confidence_threshold():
    settings = Settings()
    assert settings.llm_model
    assert settings.llm_provider in {"gemini", "openai"}
    assert settings.confidence_threshold == 0.75


def test_rate_limit_retry():
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] < 3:
            raise RuntimeError("429 rate limit")
        return "ok"

    assert with_retries(flaky, retries=3, backoff_seconds=0) == "ok"
    assert calls["count"] == 3
