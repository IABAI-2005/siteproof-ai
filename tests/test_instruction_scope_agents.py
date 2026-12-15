from unittest.mock import Mock

from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import EvidenceStatus, InputModality, InstructionForm, ScopeLabel
from app.domain.models import BOQItem, ContractClause, InstructionRecord, Project, ScopeAssessment
from app.agents.instruction_agent import InstructionAgent
from app.agents.scope_agent import ScopeAgent


def test_instruction_agent_extracts_six_fields_and_optional_deadline_for_mixed_text():
    llm = Mock()
    llm.generate_structured.return_value = InstructionRecord(
        work="Install concrete kerb",
        requested_quantity=20,
        installed_quantity=12,
        boq_quantity=10,
        location="Zone A",
        deadline="2026-12-20",
        requester="Ahmed",
        form=InstructionForm.WRITTEN,
        field_confidences={
            "work": 0.95,
            "requested_quantity": 0.9,
            "installed_quantity": 0.88,
            "boq_quantity": 0.86,
            "location": 0.9,
            "requester": 0.92,
            "deadline": 0.61,
        },
        missing_fields=[],
    )

    record = InstructionAgent(llm).extract("ركب kerb في Zone A, 12 متر قبل الخميس", InputModality.TEXT)

    assert record.work == "Install concrete kerb"
    assert record.requested_quantity == 20
    assert record.installed_quantity == 12
    assert record.boq_quantity == 10
    assert record.location == "Zone A"
    assert record.requester == "Ahmed"
    assert record.deadline == "2026-12-20"
    llm.generate_structured.assert_called_once()


def _indexed_repository(contract_text="Written notice is required."):
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test project"))
    repository.save_clause(ContractClause(
        clause_id="Clause-1.1", project_id="P-1", title="Contract quantity",
        text=contract_text,
        required_evidence_hints=["written_instruction"],
    ))
    repository.save_boq_item(BOQItem(
        item_code="BOQ-1", project_id="P-1", description="Concrete kerb", unit="m", quantity=10,
        unit_rate=100, section="External works",
    ))
    return repository


def test_scope_agent_classifies_contract_boq_quantity_conflict_as_ambiguous_and_cites_both():
    llm = Mock()
    llm.generate_structured.return_value = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE,
        confidence=0.9,
        rationale="Initial model assessment.",
    )
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=12, boq_quantity=10,
        location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
    )

    assessment, evidence = ScopeAgent(
        llm, _indexed_repository("Contract quantity for concrete kerb is 20 m. Written notice is required.")
    ).assess("P-1", "CASE-1", instruction)

    assert assessment.scope_label is ScopeLabel.AMBIGUOUS
    assert assessment.conflict_detected is True
    assert assessment.cited_clause_ids == ["Clause-1.1"]
    assert assessment.cited_boq_ids == ["BOQ-1"]
    assert "20" in assessment.conflict_summary
    assert {item.status for item in evidence} >= {EvidenceStatus.MISSING}


def test_scope_agent_marks_zero_match_without_fabricating_citations():
    llm = Mock()
    llm.generate_structured.return_value = ScopeAssessment(
        scope_label=ScopeLabel.INSUFFICIENT_INFO,
        confidence=0.8,
        rationale="No indexed item matches the instruction.",
        zero_match=True,
    )
    instruction = InstructionRecord(
        work="Install an unlisted specialist system", requested_quantity=1, installed_quantity=1,
        location="Roof", requester="Ahmed", form=InstructionForm.WRITTEN,
    )

    assessment, _ = ScopeAgent(llm, _indexed_repository()).assess("P-1", "CASE-1", instruction)

    assert assessment.zero_match is True
    assert assessment.cited_clause_ids == []
    assert assessment.cited_boq_ids == []


def test_scope_agent_clean_seed_project_case_is_not_marked_ambiguous():
    from data.seed_project.seed import build_seed_payload
    from app.ingestion.indexer import index_project

    project_data, clause_data, boq_data = build_seed_payload()
    repository = Repository(connect(":memory:"))
    index_project(
        Project(**project_data),
        [ContractClause(**clause) for clause in clause_data],
        [BOQItem(**item) for item in boq_data],
        repository,
    )
    llm = Mock()
    llm.generate_structured.return_value = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
        confidence=0.92,
        rationale="Requested quantity exceeds baseline BOQ allowance.",
        cited_clause_ids=["Clause-1.1"],
        cited_boq_ids=["BOQ-01"],
    )
    instruction = InstructionRecord(
        work="Synthetic work item 1",
        requested_quantity=15,
        installed_quantity=15,
        boq_quantity=10,
        location="Floor 1",
        requester="Eng. A",
        form=InstructionForm.WRITTEN,
    )

    assessment, _ = ScopeAgent(llm, repository).assess("seed-project-01", "CASE-SEED-1", instruction)

    assert assessment.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    assert assessment.conflict_detected is False
    assert assessment.conflict_summary is None
    assert assessment.cited_clause_ids == ["Clause-1.1"]
    assert assessment.cited_boq_ids == ["BOQ-01"]


def test_scope_agent_appends_clause_mandated_evidence_hints_to_hybrid_checklist():
    repository = _indexed_repository("Variation claims require signed site diary.")
    repository.save_clause(ContractClause(
        clause_id="Clause-2.5", project_id="P-1", title="Site Diary",
        text="Variation claims require signed site diary.",
        required_evidence_hints=["site_diary_entry", "written_instruction"],
    ))
    llm = Mock()
    llm.generate_structured.return_value = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
        confidence=0.9,
        rationale="Additional scope per Clause-2.5.",
        cited_clause_ids=["Clause-2.5"],
        cited_boq_ids=["BOQ-1"],
    )
    instruction = InstructionRecord(
        work="Extra trench", requested_quantity=5, installed_quantity=5,
        location="Zone B", requester="Eng. A", form=InstructionForm.WRITTEN,
    )

    _, evidence = ScopeAgent(llm, repository).assess("P-1", "CASE-HYB", instruction)
    ids = {item.evidence_id: item for item in evidence}
    assert {"requester_identity", "installed_quantity", "photo", "written_instruction", "site_diary_entry"} <= set(ids)
    assert ids["site_diary_entry"].source == "Clause-2.5"
    assert ids["site_diary_entry"].status is EvidenceStatus.MISSING
