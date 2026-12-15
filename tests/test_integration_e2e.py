"""Cross-track end-to-end integration tests via FastAPI TestClient, CoordinatorService, and eval harness."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.instruction_agent import InstructionAgent
from app.agents.scope_agent import ScopeAgent
from app.agents.variation_agent import VariationAgent
from app.api.main import create_app
from app.config import Settings
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import InstructionForm, ScopeLabel
from app.domain.models import InstructionRecord, ScopeAssessment
from eval.baselines import BaselinePrediction
from eval.run_eval import run_evaluation


class E2EFakeLLM:
    """Deterministic LLM stub supporting full lifecycle, verbal exception, escalation, and hallucination cases."""

    def generate_structured(self, prompt: str, schema):
        if schema is InstructionRecord:
            if "VERBAL_EXTRA" in prompt:
                return InstructionRecord(
                    work="Synthetic work item 1", requested_quantity=15, installed_quantity=15,
                    boq_quantity=10, location="Floor 3", requester="Eng. Tarek", form=InstructionForm.VERBAL,
                    field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
                )
            if "INCOMPLETE_LOOP" in prompt:
                return InstructionRecord(
                    work="Synthetic work item 2", requested_quantity=None, installed_quantity=None,
                    boq_quantity=20, location="Floor 2", requester="Unknown", form=InstructionForm.WRITTEN,
                    field_confidences={"work": 0.9, "location": 0.9, "requester": 0.1},
                    missing_fields=["requester", "installed_quantity"],
                )
            if "HALLUCINATE_CITE" in prompt:
                return InstructionRecord(
                    work="HALLUCINATE_CITE item", requested_quantity=15, installed_quantity=15,
                    boq_quantity=10, location="Floor 1", requester="Eng. X", form=InstructionForm.WRITTEN,
                    field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
                )
            return InstructionRecord(
                work="Synthetic work item 1", requested_quantity=15, installed_quantity=15,
                boq_quantity=10, location="Floor 1", requester="Eng. A", form=InstructionForm.WRITTEN,
                field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
            )
        if schema is ScopeAssessment:
            if "HALLUCINATE_CITE" in prompt:
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
                    rationale="Fabricated citation test.", cited_clause_ids=["Clause-999.9"], cited_boq_ids=["BOQ-01"],
                )
            if '"installed_quantity":null' in prompt.replace(" ", ""):
                return ScopeAssessment(
                    scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4,
                    rationale="Missing installed quantity.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                )
            return ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.92,
                rationale="Requested quantity exceeds baseline BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
            )
        if schema is BaselinePrediction:
            return BaselinePrediction(
                instruction=InstructionRecord(
                    work="Synthetic work item 1", requested_quantity=1, installed_quantity=1,
                    boq_quantity=10, location="Floor 1", requester="Eng. A", form=InstructionForm.WRITTEN,
                    field_confidences={"work": 0.95}, missing_fields=[],
                ),
                scope=ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
                    rationale="Exceeds BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                ),
                missing_evidence=[],
            )
        raise AssertionError(f"Unexpected schema: {schema}")

    def generate_text(self, prompt: str) -> str:
        return "text"


def _build_e2e_client(tmp_path: Path):
    repository = Repository(connect(tmp_path / "e2e.db"))
    llm = E2EFakeLLM()
    service = CoordinatorService(
        repository=repository,
        instruction_agent=InstructionAgent(llm),
        scope_agent=ScopeAgent(llm, repository),
        variation_agent=VariationAgent(),
        evidence_dir=tmp_path / "evidence",
    )
    app = create_app(service, repository=repository, seed_on_startup=True, chroma_path=str(tmp_path / "chroma"))
    return repository, app


def test_e2e_full_seven_state_walkthrough_reminders_and_draft_versioning(tmp_path):
    repository, app = _build_e2e_client(tmp_path)
    try:
        with TestClient(app) as client:
            # Pre-seeded project available immediately
            projects = client.get("/api/projects").json()
            assert [p["project_id"] for p in projects] == ["seed-project-01"]

            # Unauthorized role blocked with 403
            forbidden = client.post("/api/cases", json={
                "project_id": "seed-project-01", "actor_role": "PM", "modality": "TEXT", "raw_text": "kerb",
            })
            assert forbidden.status_code == 403

            # Hallucinated citation blocked with 422
            hallucinated = client.post("/api/cases", json={
                "project_id": "seed-project-01", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "HALLUCINATE_CITE",
            })
            assert hallucinated.status_code == 422

            # Verbal possibly-additional case with photo but no written instruction routes straight to UNDER_REVIEW with draft + warning
            verbal = client.post(
                "/api/cases",
                data={
                    "project_id": "seed-project-01",
                    "actor_role": "SITE_ENGINEER",
                    "modality": "PHOTO_CAPTION",
                    "raw_text": "VERBAL_EXTRA 15 outlets Floor 3",
                },
                files={"photo": ("site.jpg", b"\xff\xd8\xff\xe0photo", "image/jpeg")},
            )
            assert verbal.status_code == 200, verbal.text
            case_id = verbal.json()["case"]["case_id"]
            assert verbal.json()["case"]["status"] == "UNDER_REVIEW"
            assert verbal.json()["draft"] is not None
            assert any("written instruction" in w.lower() for w in verbal.json()["draft"]["warnings"])

            # QS send-back neither resets nor counts toward automatic rounds
            sent_back = client.post(f"/api/cases/{case_id}/qs-action", json={
                "actor_role": "QS", "action": "RETURN_TO_ENGINEER", "reason": "Verify count",
            })
            assert sent_back.json()["case"]["status"] == "NEEDS_INFO"
            assert sent_back.json()["case"]["auto_round_count"] == 0
            returned = client.post(f"/api/cases/{case_id}/needs-info", json={
                "actor_role": "SITE_ENGINEER", "structured_updates": {"installed_quantity": 15},
            })
            assert returned.json()["case"]["status"] == "UNDER_REVIEW"
            assert returned.json()["case"]["auto_round_count"] == 0

            # QS -> PM -> SUBMITTED -> Markdown + reportlab PDF export
            assert client.post(f"/api/cases/{case_id}/qs-action", json={"actor_role": "QS", "action": "APPROVE_TO_PM"}).status_code == 200
            assert client.post(f"/api/cases/{case_id}/pm-action", json={"actor_role": "PM", "action": "APPROVE_AND_SUBMIT"}).status_code == 200
            assert client.get(f"/api/cases/{case_id}/export?format=md").text.startswith("# Variation Request")
            assert client.get(f"/api/cases/{case_id}/export?format=pdf").content.startswith(b"%PDF-")

            # Unsent SUBMITTED case does not trigger client reminder; post Mark Sent does
            assert client.post("/api/reminders/check", json={"project_id": "seed-project-01", "simulated_days_offset": 6}).json() == []
            assert client.post(f"/api/cases/{case_id}/mark-sent", json={"actor_role": "PM"}).json()["case"]["status"] == "AWAITING_CLIENT"
            reminders = client.post("/api/reminders/check", json={"project_id": "seed-project-01", "simulated_days_offset": 6}).json()
            assert len(reminders) == 1
            assert reminders[0]["target_status"] == "AWAITING_CLIENT"

            # Revised -> Reopen preserves v1 alongside v2, then final close
            reopened = client.post(f"/api/cases/{case_id}/client-response", json={
                "actor_role": "PM", "outcome": "Revised", "reopen_for_revision": True, "notes": "Adjust quantity",
            })
            assert reopened.json()["case"]["status"] == "UNDER_REVIEW"
            assert [d["version"] for d in reopened.json()["drafts"]] == [1, 2]
            detail = client.get(f"/api/cases/{case_id}").json()
            assert len(detail["audit_events"]) >= 5
            assert len(detail["messages"]) >= 1
    finally:
        repository.connection.close()


def test_e2e_three_round_escalation_cap_and_waiver(tmp_path):
    repository, app = _build_e2e_client(tmp_path)
    try:
        with TestClient(app) as client:
            created = client.post("/api/cases", json={
                "project_id": "seed-project-01", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "INCOMPLETE_LOOP",
            })
            case_id = created.json()["case"]["case_id"]
            assert created.json()["case"]["status"] == "NEEDS_INFO"

            for expected_round in (1, 2, 3):
                resp = client.post(f"/api/cases/{case_id}/needs-info", json={
                    "actor_role": "SITE_ENGINEER", "structured_updates": {},
                })
                assert resp.json()["case"]["auto_round_count"] == expected_round

            assert resp.json()["case"]["status"] == "UNDER_REVIEW"
            assert resp.json()["case"]["max_rounds_reached"] is True
    finally:
        repository.connection.close()


def test_e2e_run_eval_dry_warm_cache_and_offline_isolation(tmp_path):
    cache_dir = tmp_path / "cache"
    out_warm = tmp_path / "warm"
    out_offline = tmp_path / "offline"
    settings = Settings(llm_provider="test-provider", llm_model="configured-model", confidence_threshold=0.75)

    warm = run_evaluation(
        split="dev",
        data_root="data",
        cache_dir=cache_dir,
        output_dir=out_warm,
        llm_client=E2EFakeLLM(),
        settings=settings,
    )
    assert warm["case_count"] == 7
    assert (out_warm / "dev" / "summary.json").is_file()

    offline = run_evaluation(
        split="dev",
        data_root="data",
        cache_dir=cache_dir,
        output_dir=out_offline,
        offline=True,
        settings=settings,
    )
    assert offline["offline"] is True
    assert offline["case_count"] == 7
    summary_disk = json.loads((out_offline / "dev" / "summary.json").read_text(encoding="utf-8"))
    assert set(summary_disk["systems"]) == {"full_final", "full_first_turn", "single_prompt", "fixed_no_loop"}
