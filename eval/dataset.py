"""Validated access to the hand-labelled evaluation splits."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.enums import InputModality, ScopeLabel


class EvaluationGroundTruth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted_fields: dict[str, Any]
    expected_scope_label: ScopeLabel
    expected_clause_ids: list[str]
    expected_boq_ids: list[str]
    expected_missing_evidence_initial: list[str]
    has_conflict: bool
    zero_match: bool = False


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    project_id: str
    language: str
    modality: InputModality
    initial_input: str
    simulated_engineer_responses: dict[str, dict[str, Any]]
    ground_truth: EvaluationGroundTruth
    label_status: str
    review_note: str = ""


def _seed_document_ids(data_root: Path) -> tuple[set[str], set[str]]:
    clauses = json.loads((data_root / "seed_project" / "contract_clauses.json").read_text(encoding="utf-8"))
    boq_items = json.loads((data_root / "seed_project" / "boq_items.json").read_text(encoding="utf-8"))
    return ({item["clause_id"] for item in clauses}, {item["item_code"] for item in boq_items})


def load_cases(split: str, data_root: str | Path = "data") -> list[EvaluationCase]:
    if split not in {"dev", "test"}:
        raise ValueError("split must be 'dev' or 'test'")
    root = Path(data_root)
    paths = sorted((root / f"{split}_set").glob("*.json"))
    if not paths:
        raise ValueError(f"No cases found in {root / f'{split}_set'}")

    cases = [EvaluationCase.model_validate_json(path.read_text(encoding="utf-8")) for path in paths]
    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate case IDs in {split} set")
    clause_ids, boq_ids = _seed_document_ids(root)
    for case in cases:
        if case.label_status != "AUTHOR_LABELLED":
            raise ValueError(f"Case {case.case_id} is not author-labelled")
        invalid_clauses = set(case.ground_truth.expected_clause_ids) - clause_ids
        invalid_boq = set(case.ground_truth.expected_boq_ids) - boq_ids
        if invalid_clauses or invalid_boq:
            invalid = sorted(invalid_clauses | invalid_boq)
            raise ValueError(f"Case {case.case_id} cites IDs missing from the seed project: {invalid}")
    return cases
