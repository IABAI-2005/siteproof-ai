"""Single-request and fixed-pipeline evaluation baselines."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.agents.instruction_agent import InstructionAgent
from app.agents.scope_agent import ScopeAgent
from app.domain.enums import InputModality
from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment


class BaselinePrediction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: InstructionRecord
    scope: ScopeAssessment
    missing_evidence: list[str]


def _project_context(repository, project_id: str) -> tuple[list[dict], list[dict]]:
    clauses = repository.connection.execute(
        "SELECT payload FROM clauses WHERE project_id = ? ORDER BY clause_id", (project_id,),
    ).fetchall()
    boq_items = repository.connection.execute(
        "SELECT payload FROM boq_items WHERE project_id = ? ORDER BY item_code", (project_id,),
    ).fetchall()
    return (
        [json.loads(row["payload"]) for row in clauses],
        [json.loads(row["payload"]) for row in boq_items],
    )


def _prediction(instruction: InstructionRecord, scope: ScopeAssessment, evidence: list[EvidenceItem]) -> BaselinePrediction:
    return BaselinePrediction(
        instruction=instruction,
        scope=scope,
        missing_evidence=[item.evidence_id for item in evidence if item.status.value == "missing"],
    )


def run_single_prompt(
    *,
    project_id: str,
    text: str,
    modality: InputModality,
    repository,
    llm_client,
) -> BaselinePrediction:
    clauses, boq_items = _project_context(repository, project_id)
    prompt = (
        "In one pass, extract the construction instruction, assess its contract/BOQ scope, and list missing evidence. "
        "Return the requested structured result. Use only IDs from the supplied project context.\n"
        f"Input modality: {modality.value}\nInstruction:\n{text}\n"
        f"Contract clauses:\n{json.dumps(clauses, ensure_ascii=False)}\n"
        f"BOQ items:\n{json.dumps(boq_items, ensure_ascii=False)}"
    )
    result: Any = llm_client.generate_structured(prompt, BaselinePrediction)
    return result if isinstance(result, BaselinePrediction) else BaselinePrediction.model_validate(result)


def run_fixed_no_loop(
    *,
    project_id: str,
    case_id: str,
    text: str,
    modality: InputModality,
    repository,
    llm_client,
) -> BaselinePrediction:
    instruction = InstructionAgent(llm_client).extract(text, modality)
    scope, evidence = ScopeAgent(llm_client, repository).assess(project_id, case_id, instruction)
    return _prediction(instruction, scope, evidence)
