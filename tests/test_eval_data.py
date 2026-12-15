from app.domain.enums import ScopeLabel
from eval.dataset import load_cases


def test_evaluation_sets_are_complete_diverse_and_seed_backed():
    test_cases = load_cases("test")
    dev_cases = load_cases("dev")

    assert 20 <= len(test_cases) <= 30
    assert 5 <= len(dev_cases) <= 8
    assert {case.case_id for case in test_cases}.isdisjoint({case.case_id for case in dev_cases})
    assert {case.ground_truth.expected_scope_label for case in test_cases} == set(ScopeLabel)
    assert {case.language for case in test_cases} >= {"ar", "mixed_ar_en"}
    assert any(len(case.simulated_engineer_responses) > 1 for case in test_cases)
    assert any(case.ground_truth.has_conflict for case in test_cases)
    assert any(case.ground_truth.zero_match for case in test_cases)
    assert all(case.label_status == "AUTHOR_LABELLED" for case in (*test_cases, *dev_cases))


def test_dataset_loader_rejects_citations_missing_from_seed_project(tmp_path):
    import json
    from pathlib import Path
    import shutil

    source = Path("data")
    copied_data = tmp_path / "data"
    shutil.copytree(source / "dev_set", copied_data / "dev_set")
    shutil.copytree(source / "test_set", copied_data / "test_set")
    shutil.copytree(source / "seed_project", copied_data / "seed_project")

    case_path = copied_data / "test_set" / "001.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case["ground_truth"]["expected_clause_ids"] = ["Clause-unknown"]
    case_path.write_text(json.dumps(case), encoding="utf-8")

    try:
        load_cases("test", data_root=copied_data)
    except ValueError as error:
        assert "Clause-unknown" in str(error)
    else:
        raise AssertionError("invalid ground-truth citation should be rejected")
