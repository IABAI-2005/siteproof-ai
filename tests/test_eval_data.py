import json
from pathlib import Path
import shutil

import pytest

from app.domain.enums import ScopeLabel
from eval.dataset import load_cases, validate_eval_datasets

EXPECTED_REVIEW_NOTE = "author-labelled (single author, not independently verified)"


def _copy_data_tree(tmp_path: Path) -> Path:
    source = Path("data")
    copied = tmp_path / "data"
    shutil.copytree(source / "dev_set", copied / "dev_set")
    shutil.copytree(source / "test_set", copied / "test_set")
    shutil.copytree(source / "seed_project", copied / "seed_project")
    return copied


def test_evaluation_sets_are_complete_diverse_and_seed_backed():
    dev_cases, test_cases = validate_eval_datasets("data")

    assert 6 <= len(dev_cases) <= 8
    assert 24 <= len(test_cases) <= 30
    assert {case.case_id for case in test_cases}.isdisjoint({case.case_id for case in dev_cases})
    assert {case.ground_truth.expected_scope_label for case in test_cases} == set(ScopeLabel)

    arabic_or_mixed = [case for case in test_cases if case.language in {"ar", "mixed_ar_en"}]
    assert len(arabic_or_mixed) >= 5
    assert {case.language for case in test_cases} >= {"ar", "mixed_ar_en", "en"}

    conflicts = [case for case in test_cases if case.ground_truth.has_conflict]
    assert len(conflicts) >= 3

    multi_round = [case for case in test_cases if len(case.simulated_engineer_responses) >= 2]
    assert len(multi_round) >= 3

    three_round_cap = [
        case for case in test_cases
        if len(case.simulated_engineer_responses) >= 3
        and case.ground_truth.expected_scope_label is ScopeLabel.INSUFFICIENT_INFO
    ]
    assert len(three_round_cap) >= 2

    verbal_warn = [
        case for case in test_cases
        if case.ground_truth.extracted_fields.get("form") == "verbal"
        and "written_instruction" in case.ground_truth.expected_missing_evidence_initial
        and case.ground_truth.expected_scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    ]
    assert len(verbal_warn) >= 2

    assert any(not case.ground_truth.expected_boq_ids for case in test_cases)
    assert any(case.ground_truth.zero_match for case in test_cases)

    for case in (*dev_cases, *test_cases):
        assert case.label_status == "AUTHOR_LABELLED"
        assert case.review_note == EXPECTED_REVIEW_NOTE

    seed_text = (
        Path("data/seed_project/contract_clauses.json").read_text(encoding="utf-8")
        + Path("data/seed_project/boq_items.json").read_text(encoding="utf-8")
    )
    assert "Synthetic work item" not in seed_text


def test_dataset_loader_rejects_clause_missing_from_seed_project(tmp_path):
    copied_data = _copy_data_tree(tmp_path)
    case_path = copied_data / "test_set" / "001.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case["ground_truth"]["expected_clause_ids"] = ["Clause-unknown"]
    case_path.write_text(json.dumps(case), encoding="utf-8")

    with pytest.raises(ValueError, match="Clause-unknown"):
        load_cases("test", data_root=copied_data)


def test_dataset_loader_rejects_boq_code_missing_from_seed_project(tmp_path):
    copied_data = _copy_data_tree(tmp_path)
    case_path = copied_data / "test_set" / "001.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case["ground_truth"]["expected_boq_ids"] = ["BOQ-999"]
    case_path.write_text(json.dumps(case), encoding="utf-8")

    with pytest.raises(ValueError, match="BOQ-999"):
        load_cases("test", data_root=copied_data)


@pytest.mark.parametrize("lang", ["ar", "mixed_ar_en"])
def test_dataset_validator_rejects_arabic_labelled_input_without_arabic_chars(tmp_path, lang):
    copied_data = _copy_data_tree(tmp_path)
    case_path = copied_data / "dev_set" / "006.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case["language"] = lang
    case["initial_input"] = "Pure English text mentioning 420 m2 of roof waterproofing."
    case_path.write_text(json.dumps(case), encoding="utf-8")

    with pytest.raises(ValueError, match="no Arabic characters"):
        validate_eval_datasets(copied_data)


def test_dataset_validator_rejects_requested_quantity_missing_from_input(tmp_path):
    copied_data = _copy_data_tree(tmp_path)
    case_path = copied_data / "test_set" / "001.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case["ground_truth"]["extracted_fields"]["requested_quantity"] = 7777
    case_path.write_text(json.dumps(case), encoding="utf-8")

    with pytest.raises(ValueError, match="requested_quantity=7777"):
        validate_eval_datasets(copied_data)


def test_dataset_validator_rejects_dev_test_case_id_or_input_overlap(tmp_path):
    copied_data = _copy_data_tree(tmp_path)
    dev_case = json.loads((copied_data / "dev_set" / "001.json").read_text(encoding="utf-8"))
    test_path = copied_data / "test_set" / "001.json"
    test_case = json.loads(test_path.read_text(encoding="utf-8"))

    test_case["case_id"] = dev_case["case_id"]
    test_path.write_text(json.dumps(test_case), encoding="utf-8")
    with pytest.raises(ValueError, match="overlap"):
        validate_eval_datasets(copied_data)

    test_case["case_id"] = "TEST_SET-001"
    test_case["initial_input"] = dev_case["initial_input"]
    test_path.write_text(json.dumps(test_case), encoding="utf-8")
    with pytest.raises(ValueError, match="overlap"):
        validate_eval_datasets(copied_data)
