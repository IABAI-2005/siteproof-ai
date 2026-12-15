"""Smoke tests for deployment-only paths: document upload and unavailable voice transcription."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.agents.scope_agent import ScopeAgent
from app.api.main import create_app
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository


CONTRACT_TEXT = (
    "Clause 1.1 General Scope of Works\n"
    "The Contractor shall execute all structural and masonry works.\n"
    "Clause 3.1 Masonry Blockwork\n"
    "Blockwork shall be measured in square metres.\n"
)
BOQ_CSV = (
    "item_code,description,unit,quantity,unit_rate,section\n"
    "BOQ-01,Masonry blockwork,m2,100,290,Masonry\n"
)


class _NoopInstructionAgent:
    def extract(self, text, modality):
        raise AssertionError("upload tests must not call the instruction agent")


class _BrokenTranscriber:
    def transcribe_with_metadata(self, audio_bytes, filename="audio.bin"):
        raise RuntimeError("Install faster-whisper to use WhisperTranscriber")


def _app_with_repository():
    repository = Repository(connect(":memory:"))
    service = CoordinatorService(
        repository=repository,
        instruction_agent=_NoopInstructionAgent(),
        scope_agent=ScopeAgent(None, repository),
        transcriber=_BrokenTranscriber(),
    )
    return create_app(service, repository=repository, seed_on_startup=False)


def test_project_upload_indexes_txt_contract_and_csv_boq():
    with TestClient(_app_with_repository()) as client:
        response = client.post(
            "/api/projects",
            data={"name": "Uploaded Project", "description": "Smoke upload"},
            files={
                "contract": ("contract.txt", CONTRACT_TEXT.encode("utf-8"), "text/plain"),
                "boq": ("boq.csv", BOQ_CSV.encode("utf-8"), "text/csv"),
            },
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["clauses_indexed"] == 2
        assert payload["boq_items_indexed"] == 1
        project_id = payload["project"]["project_id"]

        documents = client.get(f"/api/projects/{project_id}/documents").json()
        assert [clause["clause_id"] for clause in documents["clauses"]] == ["Clause-1.1", "Clause-3.1"]
        assert documents["boq_items"][0]["item_code"] == "BOQ-01"


def test_voice_transcription_unavailable_returns_actionable_422():
    with TestClient(_app_with_repository()) as client:
        response = client.post(
            "/api/cases/transcribe",
            files={"audio": ("note.wav", b"RIFFfake-audio", "audio/wav")},
        )

    assert response.status_code == 422
    assert "paste the transcript" in response.json()["detail"].lower()


def test_embedded_api_url_resolution(monkeypatch):
    from ui import embedded_api

    monkeypatch.delenv("SITEPROOF_API_URL", raising=False)
    assert embedded_api.api_base_url() == "http://127.0.0.1:8000"
    assert embedded_api._is_local("http://localhost:8000") is True

    monkeypatch.setenv("SITEPROOF_API_URL", "https://siteproof.example.com/")
    assert embedded_api.api_base_url() == "https://siteproof.example.com"
    assert embedded_api._is_local("https://siteproof.example.com") is False


def test_embedded_api_does_not_start_for_remote_backend(monkeypatch):
    from ui import embedded_api

    calls = {"thread": 0}
    monkeypatch.setattr(embedded_api.threading, "Thread", lambda *a, **k: calls.__setitem__("thread", calls["thread"] + 1))
    monkeypatch.setenv("SITEPROOF_API_URL", "https://siteproof.example.com")

    embedded_api.ensure_api_running()

    assert calls["thread"] == 0
