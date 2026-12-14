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


def _indexed_repository():
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test project"))
    repository.save_clause(ContractClause(
        clause_id="Clause-1.1", project_id="P-1", title="Notice", text="Written notice is required.",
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
        scope_label=ScopeLabel.AMBIGUOUS,
        confidence=0.9,
        rationale="The contract and BOQ quantities conflict.",
        conflict_detected=True,
        conflict_summary="Contract permits 20m; BOQ contains 10m.",
        cited_clause_ids=["Clause-1.1"],
        cited_boq_ids=["BOQ-1"],
    )
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=12, boq_quantity=10,
        location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
    )

    assessment, evidence = ScopeAgent(llm, _indexed_repository()).assess("P-1", "CASE-1", instruction)

    assert assessment.scope_label is ScopeLabel.AMBIGUOUS
    assert assessment.conflict_detected is True
    assert assessment.cited_clause_ids == ["Clause-1.1"]
    assert assessment.cited_boq_ids == ["BOQ-1"]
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
