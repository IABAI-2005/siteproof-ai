from app.domain.enums import ScopeLabel
from app.domain.models import ScopeAssessment
from eval.cache import CachedLLMClient


class CountingClient:
    def __init__(self, structured_result=None):
        self.structured_result = structured_result
        self.structured_calls = 0
        self.text_calls = 0

    def generate_structured(self, prompt, schema):
        self.structured_calls += 1
        return self.structured_result

    def generate_text(self, prompt):
        self.text_calls += 1
        return "model response"


def test_cached_responses_survive_new_client_and_are_keyed_by_request(tmp_path):
    response = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE, confidence=0.9, rationale="Matches the schedule.",
    )
    first_provider = CountingClient(response)
    first = CachedLLMClient(first_provider, tmp_path, provider="provider-a", model="configured-a")

    assert first.generate_structured("scope prompt", ScopeAssessment) == response
    assert first.generate_text("summary prompt") == "model response"

    second_provider = CountingClient()
    second = CachedLLMClient(second_provider, tmp_path, provider="provider-a", model="configured-a")
    assert second.generate_structured("scope prompt", ScopeAssessment) == response
    assert second.generate_text("summary prompt") == "model response"
    assert second_provider.structured_calls == 0
    assert second_provider.text_calls == 0

    different_provider = CountingClient(response)
    different = CachedLLMClient(different_provider, tmp_path, provider="provider-a", model="configured-a")
    assert different.generate_structured("different prompt", ScopeAssessment) == response
    assert different_provider.structured_calls == 1


def test_rate_limit_failures_retry_before_caching_success(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)

    class RateLimitedClient(CountingClient):
        def generate_text(self, prompt):
            self.text_calls += 1
            if self.text_calls < 3:
                raise RuntimeError("429 rate limit")
            return "recovered"

    provider = RateLimitedClient()
    cached = CachedLLMClient(
        provider, tmp_path, provider="provider-a", model="configured-a", retries=3, backoff_seconds=0,
    )

    assert cached.generate_text("retry prompt") == "recovered"
    assert provider.text_calls == 3
    assert cached.generate_text("retry prompt") == "recovered"
    assert provider.text_calls == 3
