"""Validated access to the hand-labelled evaluation splits."""

import json
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.enums import InputModality, ScopeLabel

ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
NUMBER_TOKEN_RE = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?(?![\w.])")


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


def _numbers_in_text(text: str) -> set[float]:
    return {float(token.replace(",", "")) for token in NUMBER_TOKEN_RE.findall(text)}


def validate_eval_datasets(data_root: str | Path = "data") -> tuple[list[EvaluationCase], list[EvaluationCase]]:
    """Validate dev and test splits for seed citations, Arabic text, quantities, and zero overlap."""
    dev_cases = load_cases("dev", data_root=data_root)
    test_cases = load_cases("test", data_root=data_root)

    overlap_ids = {case.case_id for case in dev_cases} & {case.case_id for case in test_cases}
    if overlap_ids:
        raise ValueError(f"Dev/test case_id overlap detected: {sorted(overlap_ids)}")

    dev_inputs = {case.initial_input.strip().casefold() for case in dev_cases}
    test_inputs = {case.initial_input.strip().casefold() for case in test_cases}
    overlap_inputs = dev_inputs & test_inputs
    if overlap_inputs:
        raise ValueError("Dev/test initial_input overlap detected")

    for case in (*dev_cases, *test_cases):
        if case.language in {"ar", "mixed_ar_en"} and not ARABIC_CHAR_RE.search(case.initial_input):
            raise ValueError(
                f"Case {case.case_id} is labelled '{case.language}' but contains no Arabic characters"
            )
        req_qty = case.ground_truth.extracted_fields.get("requested_quantity")
        if req_qty is not None:
            if float(req_qty) not in _numbers_in_text(case.initial_input):
                raise ValueError(
                    f"Case {case.case_id} ground-truth requested_quantity={req_qty} is missing from initial_input"
                )

    return dev_cases, test_cases
