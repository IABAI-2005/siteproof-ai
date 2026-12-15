from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import InputModality, ScopeLabel
from app.domain.models import InstructionRecord, ScopeAssessment
from eval.baselines import BaselinePrediction, run_fixed_no_loop, run_single_prompt


class RecordingLLM:
    def __init__(self):
        self.structured_requests = []

    def generate_structured(self, prompt, schema):
        self.structured_requests.append((prompt, schema))
        if schema is BaselinePrediction:
            return BaselinePrediction(
                instruction=InstructionRecord(
                    work="Concrete kerb", requested_quantity=15, installed_quantity=10,
                    boq_quantity=10, location="Zone A", requester="Eng. Test",
                ),
                scope=ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
                    rationale="The requested quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"],
                    cited_boq_ids=["BOQ-01"],
                ),
                missing_evidence=["photo"],
            )
        if schema is InstructionRecord:
            return InstructionRecord(
                work="Concrete kerb", requested_quantity=15, installed_quantity=10,
                boq_quantity=10, location="Zone A", requester="Eng. Test",
            )
        if schema is ScopeAssessment:
            return ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
                rationale="The requested quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"],
                cited_boq_ids=["BOQ-01"],
            )
        raise AssertionError(f"Unexpected schema: {schema}")

    def generate_text(self, prompt):
        raise AssertionError("these baselines should request structured output")


def _repository():
    repository = Repository(connect(":memory:"))
    repository.connection.execute(
        "INSERT INTO projects (project_id, payload) VALUES (?, ?)",
        ("P-1", '{"project_id":"P-1","name":"Test"}'),
    )
    repository.connection.execute(
        "INSERT INTO clauses (project_id, clause_id, payload) VALUES (?, ?, ?)",
        ("P-1", "Clause-1.1", '{"clause_id":"Clause-1.1","project_id":"P-1","text":"Kerb works"}'),
    )
    repository.connection.execute(
        "INSERT INTO boq_items (project_id, item_code, payload) VALUES (?, ?, ?)",
        ("P-1", "BOQ-01", '{"item_code":"BOQ-01","project_id":"P-1","description":"Concrete kerb"}'),
    )
    repository.connection.commit()
    return repository


def test_single_prompt_baseline_uses_indexed_context_in_one_request():
    repository = _repository()
    llm = RecordingLLM()

    result = run_single_prompt(
        project_id="P-1", text="Install 15 concrete kerbs in Zone A.", modality=InputModality.TEXT,
        repository=repository, llm_client=llm,
    )

    assert result.instruction.work == "Concrete kerb"
    assert result.scope.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    assert result.missing_evidence == ["photo"]
    assert len(llm.structured_requests) == 1
    prompt, schema = llm.structured_requests[0]
    assert schema is BaselinePrediction
    assert "Clause-1.1" in prompt
    assert "BOQ-01" in prompt
    assert "Install 15 concrete kerbs in Zone A." in prompt


def test_fixed_pipeline_baseline_runs_each_agent_once_without_a_loop():
    repository = _repository()
    llm = RecordingLLM()

    result = run_fixed_no_loop(
        project_id="P-1", case_id="CASE-1", text="Install 15 concrete kerbs in Zone A.",
        modality=InputModality.TEXT, repository=repository, llm_client=llm,
    )

    assert result.instruction.work == "Concrete kerb"
    assert result.scope.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    assert result.missing_evidence == ["photo"]
    assert [schema for _, schema in llm.structured_requests] == [InstructionRecord, ScopeAssessment]
