"""Tests for the T042 evaluation harness (eval/run_eval.py)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.config import Settings
from app.coordinator.coordinator import CoordinatorService
from app.domain.enums import InstructionForm, ScopeLabel
from app.domain.models import InstructionRecord, ScopeAssessment
from eval.baselines import BaselinePrediction
from eval.run_eval import OfflineCacheMissError, main, run_evaluation


class FakeEvalLLM:
    """Deterministic provider-neutral LLM stub grounded in project clauses/BOQ."""

    def __init__(self, *, hallucinate_single_prompt_for: set[str] | None = None):
        self.calls: list[tuple[str, str]] = []
        self.hallucinate_single_prompt_for = hallucinate_single_prompt_for or set()

    def generate_structured(self, prompt: str, schema):
        self.calls.append(("structured", schema.__qualname__))
        if schema is InstructionRecord:
            if "missing_fields_case" in prompt:
                return InstructionRecord(
                    work="Install extra floor sockets",
                    requested_quantity=12,
                    installed_quantity=None,
                    boq_quantity=10,
                    location="Floor 2",
                    requester="unknown",
                    form=InstructionForm.VERBAL,
                    field_confidences={
                        "work": 0.95,
                        "requested_quantity": 0.92,
                        "installed_quantity": 0.0,
                        "boq_quantity": 0.9,
                        "location": 0.95,
                        "requester": 0.0,
                        "form": 0.95,
                    },
                    missing_fields=["requester", "installed_quantity"],
                )
            if "Clean existing corridor" in prompt:
                return InstructionRecord(
                    work="Clean existing corridor",
                    requested_quantity=1,
                    installed_quantity=1,
                    boq_quantity=10,
                    location="Floor 1",
                    requester="Eng. Site",
                    form=InstructionForm.WRITTEN,
                    field_confidences={
                        "work": 0.95,
                        "requested_quantity": 0.95,
                        "installed_quantity": 0.95,
                        "boq_quantity": 0.95,
                        "location": 0.95,
                        "requester": 0.95,
                        "form": 0.95,
                    },
                    missing_fields=[],
                )
            return InstructionRecord(
                work="Synthetic work item 1",
                requested_quantity=1,
                installed_quantity=1,
                boq_quantity=10,
                location="Floor 1",
                requester="Eng. Site",
                form=InstructionForm.WRITTEN,
                field_confidences={
                    "work": 0.95,
                    "requested_quantity": 0.95,
                    "installed_quantity": 0.95,
                    "boq_quantity": 0.95,
                    "location": 0.95,
                    "requester": 0.95,
                    "form": 0.95,
                },
                missing_fields=[],
            )
        if schema is ScopeAssessment:
            if "Install extra floor sockets" in prompt:
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
                    confidence=0.92,
                    rationale="Requested sockets exceed baseline BOQ allowance.",
                    cited_clause_ids=["Clause-10.1"],
                    cited_boq_ids=["BOQ-10"],
                )
            if "Clean existing corridor" in prompt:
                return ScopeAssessment(
                    scope_label=ScopeLabel.WITHIN_SCOPE,
                    confidence=0.94,
                    rationale="Covered under base contract scope.",
                    cited_clause_ids=["Clause-10.1"],
                    cited_boq_ids=["BOQ-10"],
                )
            return ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
                confidence=0.9,
                rationale="Matches project clause and BOQ.",
                cited_clause_ids=["Clause-1.1"],
                cited_boq_ids=["BOQ-01"],
            )
        if schema is BaselinePrediction:
            hallucinate = any(marker in prompt for marker in self.hallucinate_single_prompt_for)
            if "missing_fields_case" in prompt:
                return BaselinePrediction(
                    instruction=InstructionRecord(
                        work="Install extra floor sockets",
                        requested_quantity=12,
                        installed_quantity=None,
                        boq_quantity=10,
                        location="Floor 2",
                        requester="unknown",
                        form=InstructionForm.VERBAL,
                        field_confidences={"work": 0.95},
                        missing_fields=["requester", "installed_quantity"],
                    ),
                    scope=ScopeAssessment(
                        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
                        confidence=0.9,
                        rationale="Exceeds BOQ.",
                        cited_clause_ids=["Clause-10.1"],
                        cited_boq_ids=["BOQ-10"],
                    ),
                    missing_evidence=["requester_identity", "installed_quantity", "photo", "written_instruction"],
                )
            clause_id = "Clause-FAKE-999" if hallucinate else (
                "Clause-10.1" if "Clause-10.1" in prompt and "Clause-1.1" not in prompt else "Clause-1.1"
            )
            boq_id = "BOQ-10" if "BOQ-10" in prompt and "BOQ-01" not in prompt else "BOQ-01"
            scope_label = ScopeLabel.WITHIN_SCOPE if "Clean existing corridor" in prompt else ScopeLabel.POSSIBLY_ADDITIONAL
            return BaselinePrediction(
                instruction=InstructionRecord(
                    work="Clean existing corridor" if "Clean existing corridor" in prompt else "Synthetic work item 1",
                    requested_quantity=1,
                    installed_quantity=1,
                    boq_quantity=10,
                    location="Floor 1",
                    requester="Eng. Site",
                    form=InstructionForm.WRITTEN,
                    field_confidences={"work": 0.95},
                    missing_fields=[],
                ),
                scope=ScopeAssessment(
                    scope_label=scope_label,
                    confidence=0.9,
                    rationale="Single-prompt assessment.",
                    cited_clause_ids=[clause_id],
                    cited_boq_ids=[boq_id],
                ),
                missing_evidence=[],
            )
        raise AssertionError(f"Unexpected schema requested: {schema}")

    def generate_text(self, prompt: str) -> str:
        self.calls.append(("text", "str"))
        return "text response"


def _test_settings() -> Settings:
    return Settings(
        llm_provider="test-provider",
        llm_model="configured-model",
        confidence_threshold=0.75,
    )


def _write_mini_dataset(root: Path) -> Path:
    seed_dir = root / "seed_project"
    seed_dir.mkdir(parents=True, exist_ok=True)
    (seed_dir / "project.json").write_text(
        json.dumps({"project_id": "mini-proj", "name": "Mini Eval Project", "is_seed": True}),
        encoding="utf-8",
    )
    (seed_dir / "contract_clauses.json").write_text(
        json.dumps([
            {
                "clause_id": "Clause-10.1",
                "project_id": "mini-proj",
                "title": "Variations",
                "text": "Additional electrical works require documentation and review.",
                "page_num": 1,
                "required_evidence_hints": [],
            }
        ]),
        encoding="utf-8",
    )
    (seed_dir / "boq_items.json").write_text(
        json.dumps([
            {
                "item_code": "BOQ-10",
                "project_id": "mini-proj",
                "description": "Floor electrical sockets",
                "unit": "nr",
                "quantity": 10.0,
                "unit_rate": 50.0,
                "section": "Electrical",
            }
        ]),
        encoding="utf-8",
    )

    test_dir = root / "test_set"
    test_dir.mkdir(parents=True, exist_ok=True)
    (test_dir / "001.json").write_text(
        json.dumps({
            "case_id": "MINI-001",
            "project_id": "mini-proj",
            "language": "en",
            "modality": "TEXT",
            "initial_input": "missing_fields_case: Install 12 extra floor sockets on Floor 2 verbally.",
            "simulated_engineer_responses": {
                "round_1": {
                    "requester": "Eng. Mona",
                    "installed_quantity": 12,
                    "deadline": "2026-12-31",
                }
            },
            "ground_truth": {
                "extracted_fields": {
                    "work": "Install extra floor sockets",
                    "requested_quantity": 12,
                    "location": "Floor 2",
                    "form": "verbal",
                },
                "expected_scope_label": "Possibly additional",
                "expected_clause_ids": ["Clause-10.1"],
                "expected_boq_ids": ["BOQ-10"],
                "expected_missing_evidence_initial": ["installed_quantity", "photo", "written_instruction"],
                "has_conflict": False,
                "zero_match": False,
            },
            "label_status": "AUTHOR_LABELLED",
        }),
        encoding="utf-8",
    )
    (test_dir / "002.json").write_text(
        json.dumps({
            "case_id": "MINI-002",
            "project_id": "mini-proj",
            "language": "en",
            "modality": "TEXT",
            "initial_input": "Clean existing corridor on Floor 1 per written request from Eng. Site.",
            "simulated_engineer_responses": {},
            "ground_truth": {
                "extracted_fields": {
                    "work": "Clean existing corridor",
                    "requested_quantity": 1,
                    "location": "Floor 1",
                    "form": "written",
                },
                "expected_scope_label": "Within scope",
                "expected_clause_ids": ["Clause-10.1"],
                "expected_boq_ids": ["BOQ-10"],
                "expected_missing_evidence_initial": ["photo"],
                "has_conflict": False,
                "zero_match": False,
            },
            "label_status": "AUTHOR_LABELLED",
        }),
        encoding="utf-8",
    )
    return root


def test_run_eval_dry_runs_dev_and_test_splits_end_to_end_and_emits_json_artifacts(tmp_path):
    cache_dir = tmp_path / "eval_cache"
    output_dir = tmp_path / "results"
    llm = FakeEvalLLM()

    submit_calls: list[str] = []
    needs_info_calls: list[dict] = []
    orig_submit = CoordinatorService.submit_instruction
    orig_needs_info = CoordinatorService.submit_needs_info

    def spy_submit(self, *args, **kwargs):
        submit_calls.append(kwargs.get("raw_text") or kwargs.get("transcript_text") or "")
        return orig_submit(self, *args, **kwargs)

    def spy_needs_info(self, *args, **kwargs):
        needs_info_calls.append(dict(kwargs.get("structured_updates", {})))
        return orig_needs_info(self, *args, **kwargs)

    with (
        patch.object(CoordinatorService, "submit_instruction", spy_submit),
        patch.object(CoordinatorService, "submit_needs_info", spy_needs_info),
    ):
        dev_summary = run_evaluation(
            split="dev",
            data_root="data",
            cache_dir=cache_dir,
            output_dir=output_dir,
            llm_client=llm,
            settings=_test_settings(),
        )
        test_summary = run_evaluation(
            split="test",
            data_root="data",
            cache_dir=cache_dir,
            output_dir=output_dir,
            llm_client=llm,
            settings=_test_settings(),
        )

    assert dev_summary["split"] == "dev"
    assert dev_summary["case_count"] == 7
    assert test_summary["split"] == "test"
    assert test_summary["case_count"] == 26
    assert set(dev_summary["case_ids"]).isdisjoint(set(test_summary["case_ids"]))

    assert len(submit_calls) == 33
    assert len(needs_info_calls) > 0

    for split, expected_count in (("dev", 7), ("test", 26)):
        summary_path = output_dir / split / "summary.json"
        assert summary_path.is_file()
        loaded = json.loads(summary_path.read_text(encoding="utf-8"))
        assert loaded["split"] == split
        assert loaded["case_count"] == expected_count
        assert set(loaded["systems"]) == {"full_final", "full_first_turn", "single_prompt", "fixed_no_loop"}

        for system_metrics in loaded["systems"].values():
            for metric_name in (
                "extraction_accuracy",
                "scope_accuracy",
                "possibly_additional_recall",
                "evidence_completeness",
                "initial_missing_evidence_recall",
                "invalid_action_rate",
                "human_intervention_rate",
                "avg_latency_ms",
            ):
                assert metric_name in system_metrics
            assert system_metrics["avg_latency_ms"] >= 0.0

        case_files = sorted((output_dir / split / "cases").glob("*.json"))
        assert len(case_files) == expected_count
        sample_case = json.loads(case_files[0].read_text(encoding="utf-8"))
        assert sample_case["split"] == split
        assert set(sample_case["systems"]) == {"full_final", "full_first_turn", "single_prompt", "fixed_no_loop"}


def test_run_eval_dry_computes_metrics_reveals_only_prompted_items_and_flags_baseline_hallucinations(tmp_path):
    mini_root = _write_mini_dataset(tmp_path / "data")
    cache_dir = tmp_path / "cache"
    output_dir = tmp_path / "results"
    llm = FakeEvalLLM(hallucinate_single_prompt_for={"Clean existing corridor"})

    summary = run_evaluation(
        split="test",
        data_root=mini_root,
        cache_dir=cache_dir,
        output_dir=output_dir,
        llm_client=llm,
        settings=_test_settings(),
    )

    case1 = json.loads((output_dir / "test" / "cases" / "MINI-001.json").read_text(encoding="utf-8"))
    # Round 1 must reveal only prompted fields (requester, installed_quantity), never unrequested deadline
    assert case1["loop_trace"]
    revealed = case1["loop_trace"][0]["revealed_updates"]
    assert revealed == {"requester": "Eng. Mona", "installed_quantity": 12}
    assert "deadline" not in revealed

    # Full final improves evidence completeness over full first turn on MINI-001
    assert case1["systems"]["full_final"]["metrics"]["evidence_completeness"] > (
        case1["systems"]["full_first_turn"]["metrics"]["evidence_completeness"]
    )

    # Single-prompt baseline hallucinated Clause-FAKE-999 on 1 of 2 cases; Coordinator had 0 invalid actions
    assert summary["systems"]["single_prompt"]["invalid_action_rate"] == pytest.approx(0.5)
    assert summary["systems"]["full_final"]["invalid_action_rate"] == pytest.approx(0.0)
    assert summary["systems"]["full_first_turn"]["invalid_action_rate"] == pytest.approx(0.0)

    # Exact hand-computed metrics on the 2-case mini dataset
    assert summary["systems"]["full_final"]["extraction_accuracy"] == pytest.approx(1.0)
    assert summary["systems"]["full_final"]["scope_accuracy"] == pytest.approx(1.0)
    assert summary["systems"]["full_final"]["possibly_additional_recall"] == pytest.approx(1.0)


def test_run_eval_dry_warm_cache_makes_zero_live_calls_and_offline_mode_enforces_cache(tmp_path):
    cache_dir = tmp_path / "cache"
    out_warm = tmp_path / "out_warm"
    out_cached = tmp_path / "out_cached"
    out_offline = tmp_path / "out_offline"
    settings = _test_settings()

    # Cold cache + --offline must fail loudly and never touch create_llm_client
    with patch("eval.run_eval.create_llm_client", side_effect=AssertionError("live provider must not be created")):
        with pytest.raises(OfflineCacheMissError):
            run_evaluation(
                split="dev",
                data_root="data",
                cache_dir=cache_dir,
                output_dir=out_offline,
                offline=True,
                settings=settings,
            )

    # First run populates disk cache through eval/cache.py
    first_llm = FakeEvalLLM()
    warm_summary = run_evaluation(
        split="dev",
        data_root="data",
        cache_dir=cache_dir,
        output_dir=out_warm,
        llm_client=first_llm,
        settings=settings,
    )
    assert len(first_llm.calls) > 0

    # Second run against warm cache makes zero underlying LLM calls
    second_llm = FakeEvalLLM()
    cached_summary = run_evaluation(
        split="dev",
        data_root="data",
        cache_dir=cache_dir,
        output_dir=out_cached,
        llm_client=second_llm,
        settings=settings,
    )
    assert second_llm.calls == []
    assert cached_summary["systems"]["full_final"]["scope_accuracy"] == warm_summary["systems"]["full_final"]["scope_accuracy"]

    # Offline run against warm cache succeeds without creating or calling a live client
    with patch("eval.run_eval.create_llm_client", side_effect=AssertionError("live provider must not be created")):
        offline_summary = run_evaluation(
            split="dev",
            data_root="data",
            cache_dir=cache_dir,
            output_dir=out_offline,
            offline=True,
            settings=settings,
        )
    assert offline_summary["offline"] is True
    assert offline_summary["case_count"] == 7
    assert (out_offline / "dev" / "summary.json").is_file()


def test_run_eval_dry_dev_threshold_sweep_and_test_leakage_guard(tmp_path):
    cache_dir = tmp_path / "cache"
    output_dir = tmp_path / "results"
    llm = FakeEvalLLM()
    settings = _test_settings()

    with pytest.raises(ValueError, match="dev"):
        run_evaluation(
            split="test",
            data_root="data",
            cache_dir=cache_dir,
            output_dir=output_dir,
            sweep_thresholds=[0.65, 0.75],
            llm_client=llm,
            settings=settings,
        )

    for invalid_threshold in (-0.01, 1.01):
        with pytest.raises(ValueError, match="between 0 and 1"):
            run_evaluation(
                split="dev",
                data_root="data",
                cache_dir=cache_dir,
                output_dir=output_dir,
                confidence_threshold=invalid_threshold,
                llm_client=llm,
                settings=settings,
            )

    sweep_summary = run_evaluation(
        split="dev",
        data_root="data",
        cache_dir=cache_dir,
        output_dir=output_dir,
        sweep_thresholds=[0.65, 0.75, 0.85],
        llm_client=llm,
        settings=settings,
    )

    assert sweep_summary["split"] == "dev"
    assert sweep_summary["sweep_thresholds"] == [0.65, 0.75, 0.85]
    assert sweep_summary["recommended_threshold"] in {0.65, 0.75, 0.85}
    assert set(sweep_summary["runs"]) == {"0.65", "0.75", "0.85"}
    assert (output_dir / "dev" / "summary.json").is_file()
    for label in ("0.65", "0.75", "0.85"):
        assert (output_dir / "dev" / f"threshold_{label}" / "summary.json").is_file()
        assert len(list((output_dir / "dev" / f"threshold_{label}" / "cases").glob("*.json"))) == 7


def test_run_eval_dry_records_coordinator_blocked_citations_without_crashing(tmp_path):
    mini_root = _write_mini_dataset(tmp_path / "data")
    cache_dir = tmp_path / "cache"
    output_dir = tmp_path / "results"

    class HallucinatingScopeLLM(FakeEvalLLM):
        def generate_structured(self, prompt: str, schema):
            if schema is ScopeAssessment:
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
                    confidence=0.9,
                    rationale="Invented clause reference.",
                    cited_clause_ids=["Clause-INVENTED"],
                    cited_boq_ids=["BOQ-10"],
                )
            return super().generate_structured(prompt, schema)

    summary = run_evaluation(
        split="test",
        data_root=mini_root,
        cache_dir=cache_dir,
        output_dir=output_dir,
        llm_client=HallucinatingScopeLLM(),
        settings=_test_settings(),
    )

    assert summary["systems"]["full_first_turn"]["invalid_action_rate"] == pytest.approx(0.0)
    assert summary["systems"]["full_first_turn"]["blocked_citation_count"] == 2
    assert summary["systems"]["full_first_turn"]["human_intervention_rate"] == pytest.approx(1.0)
    assert summary["systems"]["fixed_no_loop"]["invalid_action_rate"] == pytest.approx(1.0)


def test_run_eval_dry_cli_offline_fails_on_cold_cache_and_succeeds_on_warm_cache(tmp_path, capsys):
    mini_root = _write_mini_dataset(tmp_path / "data")
    cache_dir = tmp_path / "cache"
    out_cold = tmp_path / "out_cold"
    out_warm = tmp_path / "out_warm"
    out_cli = tmp_path / "out_cli"

    # Cold cache via CLI --offline must raise OfflineCacheMissError / fail loudly
    with pytest.raises(OfflineCacheMissError):
        main([
            "--split", "test",
            "--offline",
            "--data-root", str(mini_root),
            "--cache-dir", str(cache_dir),
            "--output-dir", str(out_cold),
        ])

    # Warm the cache using default Settings() key material so CLI hits the exact cache entries
    run_evaluation(
        split="test",
        data_root=mini_root,
        cache_dir=cache_dir,
        output_dir=out_warm,
        llm_client=FakeEvalLLM(),
        settings=Settings(),
    )

    with patch("eval.run_eval.create_llm_client", side_effect=AssertionError("CLI --offline must not build live client")):
        exit_code = main([
            "--split", "test",
            "--offline",
            "--data-root", str(mini_root),
            "--cache-dir", str(cache_dir),
            "--output-dir", str(out_cli),
        ])

    assert exit_code == 0
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["split"] == "test"
    assert stdout_payload["offline"] is True
    assert stdout_payload["case_count"] == 2
    assert (out_cli / "test" / "summary.json").is_file()

