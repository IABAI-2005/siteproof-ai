"""Regression tests for the deterministic offline fallback used when the AI provider fails."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.fallback import deterministic_assess, deterministic_extract
from app.agents.scope_agent import ScopeAgent
from app.api.main import create_app, ensure_seed_project
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import InputModality, ScopeLabel, UserRole
from app.providers.llm_base import is_provider_unavailable

QUOTA_ERROR = RuntimeError(
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED'}}"
)

BLOCKWORK_TEXT = (
    "Please add 40 m2 of blockwork at Block B - Ground Floor. "
    "Requested by Eng. Ahmed. No written instruction, verbal only."
)


class UnavailableInstructionAgent:
    def extract(self, text, modality):
        raise QUOTA_ERROR


class UnavailableLLM:
    def generate_structured(self, prompt, schema):
        raise QUOTA_ERROR


def _offline_service(tmp_path: Path, *, evidence_dir: Path | None = None):
    repository = Repository(connect(tmp_path / "offline.db"))
    ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
    service = CoordinatorService(
        repository=repository,
        instruction_agent=UnavailableInstructionAgent(),
        scope_agent=ScopeAgent(UnavailableLLM(), repository),
        evidence_dir=evidence_dir or (tmp_path / "evidence"),
    )
    return service, repository


@pytest.mark.parametrize("error", [
    QUOTA_ERROR,
    RuntimeError("503 Service Unavailable"),
    ConnectionError("connection reset by peer"),
    RuntimeError("AI provider API key is required"),
])
def test_provider_outage_is_classified_for_fallback(error):
    assert is_provider_unavailable(error) is True


@pytest.mark.parametrize("error", [ValueError("bad payload"), KeyError("missing"), RuntimeError("bug")])
def test_non_provider_errors_are_not_swallowed(error):
    assert is_provider_unavailable(error) is False


def test_extract_records_missing_facts_instead_of_guessing():
    instruction = deterministic_extract("The engineer asked for something on site.")

    assert instruction.work == "The engineer asked for something on site"
    assert instruction.requested_quantity is None
    assert instruction.installed_quantity is None
    assert {"requested_quantity", "installed_quantity", "location", "requester", "form"} <= set(
        instruction.missing_fields
    )
    assert all(
        instruction.field_confidences.get(field, 0.0) == 0.0
        for field in ("requested_quantity", "installed_quantity", "location", "form")
    )


def test_extract_does_not_mistake_a_block_name_for_blockwork():
    instruction = deterministic_extract(
        "Add 15 m2 of plastering on Floor 2 at Block B. No written instruction, verbal only."
    )

    assert instruction.work.startswith("Add 15 m2 of plastering")
    assert "Blockwork:" not in instruction.work
    assert instruction.location == "Floor 2 at Block B"
    assert instruction.requested_quantity == 15.0


def test_extract_reads_arabic_instruction_fields():
    instruction = deterministic_extract(
        "أضف 30 متر مربع محارة في الدور الثاني بلوك ب. المهندس أحمد. تعليمات شفهية بدون خطاب."
    )

    assert instruction.work.startswith("أضف 30 متر مربع محارة")
    assert instruction.requested_quantity == 30.0
    assert "دور الثاني" in instruction.location
    assert "أحمد" in instruction.requester
    assert instruction.form.value == "verbal"


def test_extract_reads_egyptian_plastering_synonym_and_zero_installed():
    instruction = deterministic_extract(
        "المهندس أحمد طلب شفهياً إضافة 30 متر مربع بياض أسمنتي في الدور الأرضي بلوك B، "
        "الكمية المنفذة صفر، محتاجين أمر تغييري."
    )

    assert not instruction.work.startswith("Plastering:")
    assert "بلوك B" in instruction.location
    assert "الكمية المنفذة" not in instruction.location
    assert instruction.requested_quantity == 30.0
    assert instruction.installed_quantity == 0.0
    assert instruction.requester.startswith("المهندس أحمد")
    assert "طلب" not in instruction.requester
    assert instruction.missing_fields == []


def test_arabic_plastering_synonym_reaches_plastering_boq(tmp_path):
    repository = Repository(connect(tmp_path / "arabic-synonym.db"))
    ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
    instruction = deterministic_extract(
        "المهندس أحمد طلب شفهياً إضافة 30 متر مربع بياض أسمنتي في الدور الأرضي بلوك B، "
        "الكمية المنفذة صفر، محتاجين أمر تغييري."
    )

    scope, _evidence = deterministic_assess(repository, "seed-project-01", "CASE-AR-2", instruction)

    assert scope.cited_boq_ids == ["BOQ-08"]
    assert "Clause-4.1" in scope.cited_clause_ids
    assert "BOQ-06" not in scope.cited_boq_ids


def test_daily_quota_is_not_retried(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", lambda seconds: sleeps.append(seconds))

    from app.providers.llm_base import with_retries

    error = RuntimeError(
        "429 RESOURCE_EXHAUSTED ... Please retry in 12h42m22s."
    )
    calls = {"count": 0}

    def failing_call():
        calls["count"] += 1
        raise error

    with pytest.raises(RuntimeError):
        with_retries(failing_call)

    assert calls["count"] == 1
    assert sleeps == []


def test_provider_cooldown_avoids_repeated_failed_calls(tmp_path):
    calls = {"count": 0}

    class CountingInstructionAgent:
        def extract(self, text, modality):
            calls["count"] += 1
            raise QUOTA_ERROR

    repository = Repository(connect(tmp_path / "cooldown.db"))
    ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
    service = CoordinatorService(
        repository=repository,
        instruction_agent=CountingInstructionAgent(),
        scope_agent=ScopeAgent(UnavailableLLM(), repository),
        evidence_dir=tmp_path / "evidence",
    )

    first = service.submit_instruction(
        "seed-project-01", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text=BLOCKWORK_TEXT,
    )
    second = service.submit_instruction(
        "seed-project-01", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text=BLOCKWORK_TEXT,
    )

    assert first["case"].ai_mode == "offline"
    assert second["case"].ai_mode == "offline"
    assert calls["count"] == 1


def test_app_starts_in_offline_mode_without_api_key(tmp_path):
    from app.api.main import create_app
    from app.config import Settings

    settings = Settings(
        database_path=str(tmp_path / "no-key.db"),
        chroma_path=str(tmp_path / "chroma"),
        llm_api_key="",
        _env_file=None,
    )
    app = create_app(seed_on_startup=True, settings=settings)

    with TestClient(app) as client:
        response = client.post("/api/cases", json={
            "project_id": "seed-project-01",
            "actor_role": "SITE_ENGINEER",
            "modality": "TEXT",
            "raw_text": BLOCKWORK_TEXT,
        })

    assert response.status_code == 200, response.text
    assert response.json()["case"]["ai_mode"] == "offline"
    app.state.repository.connection.close()


def test_arabic_instruction_matches_plastering_sources_not_block_name(tmp_path):
    repository = Repository(connect(tmp_path / "arabic.db"))
    ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
    instruction = deterministic_extract(
        "أضف 30 متر مربع محارة في الدور الثاني بلوك ب. المهندس أحمد. تعليمات شفهية بدون خطاب."
    )

    scope, evidence = deterministic_assess(repository, "seed-project-01", "CASE-AR-1", instruction)

    assert scope.cited_boq_ids == ["BOQ-08"]
    assert "Clause-4.1" in scope.cited_clause_ids
    assert "BOQ-06" not in scope.cited_boq_ids
    assert any(item.evidence_id == "measurement_sheet" for item in evidence)


def test_offline_fallback_completes_full_lifecycle(tmp_path):
    service, _ = _offline_service(tmp_path)

    created = service.submit_instruction(
        "seed-project-01", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text=BLOCKWORK_TEXT,
    )
    case = created["case"]
    instruction = created["instruction"]
    scope = created["scope"]

    assert case.status.value == "NEEDS_INFO"
    assert case.ai_mode == "offline"
    assert instruction.requested_quantity == 40.0
    assert instruction.location.startswith("Block B")
    assert instruction.requester == "Eng. Ahmed"
    assert instruction.form.value == "verbal"
    assert case.needs_info_prompts == ["installed_quantity", "photo"]
    assert scope.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    assert scope.cited_boq_ids and all(item.startswith("BOQ-") for item in scope.cited_boq_ids)
    assert "BOQ-06" in scope.cited_boq_ids
    assert "Clause-3.1" in scope.cited_clause_ids
    assert "Offline deterministic assessment" in scope.rationale

    resolved = service.submit_needs_info(
        case.case_id,
        UserRole.SITE_ENGINEER,
        {"installed_quantity": 0},
        photo_bytes=b"\xff\xd8\xff\xe0jpeg-bytes",
        photo_filename="site.jpg",
    )
    assert resolved["case"].status.value == "UNDER_REVIEW"
    assert resolved["case"].ai_mode == "offline"
    assert resolved["draft"] is not None

    approved = service.qs_review_action(case.case_id, UserRole.QS, "APPROVE_TO_PM")
    assert approved["case"].status.value == "PM_APPROVAL"

    submitted = service.pm_review_action(case.case_id, UserRole.PM, "APPROVE_AND_SUBMIT")
    assert submitted["case"].status.value == "SUBMITTED"
    markdown = service.get_export(case.case_id, "md")
    assert b"Variation Request" in markdown if isinstance(markdown, bytes) else "Variation Request" in markdown
    assert service.get_export(case.case_id, "pdf")


def test_needs_info_follow_up_text_does_not_erase_extracted_fields(tmp_path):
    service, repository = _offline_service(tmp_path)
    created = service.submit_instruction(
        "seed-project-01", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text=BLOCKWORK_TEXT,
    )
    case_id = created["case"].case_id

    resolved = service.submit_needs_info(
        case_id,
        UserRole.SITE_ENGINEER,
        {"installed_quantity": 0},
        additional_text="Site photo attached; no work installed yet.",
        photo_bytes=b"\xff\xd8\xff\xe0jpeg-bytes",
        photo_filename="site.jpg",
    )

    instruction = resolved["instruction"]
    assert instruction.work == "Add 40 m2 of blockwork at Block B - Ground Floor"
    assert instruction.requested_quantity == 40.0
    assert instruction.location == "Block B - Ground Floor"
    assert instruction.requester == "Eng. Ahmed"
    assert resolved["case"].status.value == "UNDER_REVIEW"


def test_api_returns_case_instead_of_503_when_provider_is_unavailable(tmp_path):
    service, repository = _offline_service(tmp_path)
    app = create_app(service, repository=repository, seed_on_startup=False)

    with TestClient(app) as client:
        response = client.post("/api/cases", json={
            "project_id": "seed-project-01",
            "actor_role": "SITE_ENGINEER",
            "modality": "TEXT",
            "raw_text": BLOCKWORK_TEXT,
        })

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["case"]["ai_mode"] == "offline"
    assert payload["case"]["status"] == "NEEDS_INFO"
