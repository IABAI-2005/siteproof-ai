"""Automated evaluation harness sharing the exact CoordinatorService execution path."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
import tempfile
import time
from enum import Enum
from pathlib import Path
from typing import Any, Sequence

from app.agents.instruction_agent import InstructionAgent
from app.agents.scope_agent import ScopeAgent
from app.agents.variation_agent import VariationAgent
from app.config import Settings
from app.coordinator.coordinator import CitationValidationError, CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import CaseStatus, EvidenceStatus, InputModality, InstructionForm, ScopeLabel, UserRole
from app.domain.models import BOQItem, ContractClause, EvidenceItem, InstructionRecord, Project, ScopeAssessment
from app.ingestion.indexer import index_project
from app.providers.llm_factory import create_llm_client
from eval.baselines import BaselinePrediction, run_fixed_no_loop, run_single_prompt
from eval.cache import CachedLLMClient
from eval.dataset import EvaluationCase, load_cases

SYSTEM_NAMES = ("full_final", "full_first_turn", "single_prompt", "fixed_no_loop")
CORE_EVIDENCE_IDS = ("requester_identity", "installed_quantity", "photo", "written_instruction")
PROMPT_ALIASES: dict[str, set[str]] = {
    "requester": {"requester", "requester_identity"},
    "installed_quantity": {"installed_quantity"},
    "photo_attached": {"photo", "photo_attached"},
    "written_instruction": {"written_instruction"},
    "form": {"form", "written_instruction"},
}


class OfflineCacheMissError(RuntimeError):
    """Raised when --offline is enabled and an LLM prompt is missing from cache."""


class _OfflineLLMClient:
    """Fail-loudly stub injected into CachedLLMClient when --offline is active."""

    def generate_structured(self, prompt: str, schema: type[Any]) -> Any:
        raise OfflineCacheMissError(
            f"Offline mode: cache miss for structured schema '{schema.__qualname__}'."
        )

    def generate_text(self, prompt: str) -> str:
        raise OfflineCacheMissError("Offline mode: cache miss for text generation.")


@dataclass(frozen=True)
class _CaseRuntime:
    coordinator: CoordinatorService
    repository: Repository
    cached_llm: CachedLLMClient
    valid_clauses: set[str]
    valid_boq: set[str]
    confidence_threshold: float
    split: str


@dataclass(frozen=True)
class _ThresholdRunSpec:
    split: str
    cases: list[EvaluationCase]
    data_root: Path
    cache_dir: Path
    run_output_dir: Path
    confidence_threshold: float
    offline: bool
    settings: Settings
    llm_client: Any = None


def _build_cached_client(spec: _ThresholdRunSpec) -> CachedLLMClient:
    if spec.offline:
        return CachedLLMClient(
            _OfflineLLMClient(),
            spec.cache_dir,
            provider=spec.settings.llm_provider,
            model=spec.settings.llm_model,
            retries=0,
            backoff_seconds=0.0,
        )
    if isinstance(spec.llm_client, CachedLLMClient):
        return spec.llm_client
    inner_client = spec.llm_client if spec.llm_client is not None else create_llm_client(spec.settings)
    return CachedLLMClient(
        inner_client,
        spec.cache_dir,
        provider=spec.settings.llm_provider,
        model=spec.settings.llm_model,
    )


def _load_seed_project(data_root: Path) -> tuple[Project, list[ContractClause], list[BOQItem]]:
    seed_dir = data_root / "seed_project"
    project = Project.model_validate_json((seed_dir / "project.json").read_text(encoding="utf-8"))
    clauses = [
        ContractClause.model_validate(clause_row)
        for clause_row in json.loads((seed_dir / "contract_clauses.json").read_text(encoding="utf-8"))
    ]
    boq_items = [
        BOQItem.model_validate(boq_row)
        for boq_row in json.loads((seed_dir / "boq_items.json").read_text(encoding="utf-8"))
    ]
    return project, clauses, boq_items


def _field_matches(actual: Any, expected: Any) -> bool:
    if actual is None:
        return False
    if isinstance(actual, Enum):
        return actual.value.strip().casefold() == str(expected).strip().casefold()
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        try:
            return float(actual) == float(expected)
        except (TypeError, ValueError):
            return False
    return str(actual).strip().casefold() == str(expected).strip().casefold()


def _extraction_accuracy(instruction: InstructionRecord | None, expected_fields: dict[str, Any]) -> float:
    if not expected_fields:
        return 1.0
    if instruction is None:
        return 0.0
    matched = sum(
        1 for field, expected in expected_fields.items()
        if _field_matches(getattr(instruction, field, None), expected)
    )
    return matched / len(expected_fields)


def _evidence_completeness_from_items(
    instruction: InstructionRecord | None,
    evidence: list[EvidenceItem],
) -> float:
    if instruction is None:
        return 0.0
    is_verbal = instruction.form is InstructionForm.VERBAL
    required = [
        entry for entry in evidence
        if not (is_verbal and entry.evidence_id == "written_instruction")
    ]
    if not required:
        return 1.0
    satisfied = sum(1 for entry in required if entry.status is not EvidenceStatus.MISSING)
    return satisfied / len(required)


def _evidence_completeness_from_missing(
    instruction: InstructionRecord,
    missing_evidence: list[str],
) -> float:
    is_verbal = instruction.form is InstructionForm.VERBAL
    required_ids = set(CORE_EVIDENCE_IDS) | set(missing_evidence)
    missing_ids = set(missing_evidence)
    if is_verbal:
        required_ids.discard("written_instruction")
        missing_ids.discard("written_instruction")
    if not required_ids:
        return 1.0
    return (len(required_ids) - len(missing_ids)) / len(required_ids)


def _initial_missing_evidence_recall(predicted_missing: list[str], expected_missing: list[str]) -> float:
    expected = set(expected_missing)
    predicted = set(predicted_missing)
    if not expected:
        return 1.0 if not predicted else 0.0
    return len(expected & predicted) / len(expected)


def _has_invalid_citations(
    scope: ScopeAssessment | None,
    valid_clauses: set[str],
    valid_boq: set[str],
) -> bool:
    if scope is None:
        return False
    return bool((set(scope.cited_clause_ids) - valid_clauses) or (set(scope.cited_boq_ids) - valid_boq))


def _requested_items(case_detail: dict[str, Any], confidence_threshold: float) -> set[str]:
    case_record = case_detail["case"]
    instruction: InstructionRecord = case_detail["instruction"]
    requested = set(case_record.needs_info_prompts)
    for field in CoordinatorService.CRITICAL_FIELDS:
        if (
            field in instruction.missing_fields
            or getattr(instruction, field) in (None, "")
            or instruction.field_confidences.get(field, 0.0) < confidence_threshold
        ):
            requested.add(field)
    return requested


def _filter_simulated_response(round_payload: dict[str, Any], requested: set[str]) -> dict[str, Any]:
    return {
        key: response_value
        for key, response_value in round_payload.items()
        if PROMPT_ALIASES.get(key, {key}) & requested
    }


def _score_blocked_coordinator_state(
    case: EvaluationCase,
    latency_ms: float,
    blocked_error: str | None,
) -> dict[str, Any]:
    ground_truth = case.ground_truth
    return {
        "status": "CITATION_BLOCKED",
        "auto_round_count": 0,
        "max_rounds_reached": False,
        "citation_blocked": True,
        "blocked_error": blocked_error,
        "instruction": None,
        "scope": None,
        "missing_evidence": [],
        "metrics": {
            "extraction_accuracy": 0.0,
            "scope_correct": False,
            "expected_possibly_additional": ground_truth.expected_scope_label is ScopeLabel.POSSIBLY_ADDITIONAL,
            "predicted_possibly_additional": False,
            "evidence_completeness": 0.0,
            "initial_missing_evidence_recall": _initial_missing_evidence_recall(
                [], ground_truth.expected_missing_evidence_initial,
            ),
            "invalid_action": False,
            "human_intervention": True,
            "latency_ms": latency_ms,
        },
    }


def _score_coordinator_state(
    case: EvaluationCase,
    detail: dict[str, Any] | None,
    runtime: _CaseRuntime,
    *,
    initial_missing: list[str],
    latency_ms: float,
    blocked_error: str | None = None,
) -> dict[str, Any]:
    if detail is None:
        return _score_blocked_coordinator_state(case, latency_ms, blocked_error)

    ground_truth = case.ground_truth
    case_record = detail["case"]
    instruction: InstructionRecord = detail["instruction"]
    scope: ScopeAssessment = detail["scope"]
    evidence: list[EvidenceItem] = detail["evidence"]
    citation_blocked = blocked_error is not None
    missing_now = [entry.evidence_id for entry in evidence if entry.status is EvidenceStatus.MISSING]
    invalid_action = (
        case_record.auto_round_count > 3
        or _has_invalid_citations(scope, runtime.valid_clauses, runtime.valid_boq)
    )
    human_intervention = (
        citation_blocked
        or case_record.max_rounds_reached
        or case_record.status is CaseStatus.NEEDS_INFO
        or scope.scope_label in {ScopeLabel.AMBIGUOUS, ScopeLabel.INSUFFICIENT_INFO}
    )
    return {
        "status": case_record.status.value,
        "auto_round_count": case_record.auto_round_count,
        "max_rounds_reached": case_record.max_rounds_reached,
        "citation_blocked": citation_blocked,
        "blocked_error": blocked_error,
        "instruction": instruction.model_dump(mode="json"),
        "scope": scope.model_dump(mode="json"),
        "missing_evidence": missing_now,
        "metrics": {
            "extraction_accuracy": _extraction_accuracy(instruction, ground_truth.extracted_fields),
            "scope_correct": scope.scope_label is ground_truth.expected_scope_label,
            "expected_possibly_additional": ground_truth.expected_scope_label is ScopeLabel.POSSIBLY_ADDITIONAL,
            "predicted_possibly_additional": scope.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL,
            "evidence_completeness": _evidence_completeness_from_items(instruction, evidence),
            "initial_missing_evidence_recall": _initial_missing_evidence_recall(
                initial_missing, ground_truth.expected_missing_evidence_initial,
            ),
            "invalid_action": invalid_action,
            "human_intervention": human_intervention,
            "latency_ms": latency_ms,
        },
    }


def _score_baseline(
    case: EvaluationCase,
    prediction: BaselinePrediction,
    runtime: _CaseRuntime,
    latency_ms: float,
) -> dict[str, Any]:
    ground_truth = case.ground_truth
    is_verbal = prediction.instruction.form is InstructionForm.VERBAL
    non_verbal_missing = [
        evidence_id for evidence_id in prediction.missing_evidence
        if not (is_verbal and evidence_id == "written_instruction")
    ]
    human_intervention = (
        prediction.scope.scope_label in {ScopeLabel.AMBIGUOUS, ScopeLabel.INSUFFICIENT_INFO}
        or prediction.scope.confidence < runtime.confidence_threshold
        or bool(non_verbal_missing)
    )
    return {
        "instruction": prediction.instruction.model_dump(mode="json"),
        "scope": prediction.scope.model_dump(mode="json"),
        "missing_evidence": list(prediction.missing_evidence),
        "metrics": {
            "extraction_accuracy": _extraction_accuracy(prediction.instruction, ground_truth.extracted_fields),
            "scope_correct": prediction.scope.scope_label is ground_truth.expected_scope_label,
            "expected_possibly_additional": ground_truth.expected_scope_label is ScopeLabel.POSSIBLY_ADDITIONAL,
            "predicted_possibly_additional": prediction.scope.scope_label is ScopeLabel.POSSIBLY_ADDITIONAL,
            "evidence_completeness": _evidence_completeness_from_missing(
                prediction.instruction, prediction.missing_evidence,
            ),
            "initial_missing_evidence_recall": _initial_missing_evidence_recall(
                prediction.missing_evidence, ground_truth.expected_missing_evidence_initial,
            ),
            "invalid_action": _has_invalid_citations(prediction.scope, runtime.valid_clauses, runtime.valid_boq),
            "human_intervention": human_intervention,
            "latency_ms": latency_ms,
        },
    }


def _run_first_turn(
    case: EvaluationCase,
    runtime: _CaseRuntime,
) -> tuple[dict[str, Any] | None, float, str | None]:
    started_at = time.perf_counter()
    try:
        detail = runtime.coordinator.submit_instruction(
            project_id=case.project_id,
            actor_role=UserRole.SITE_ENGINEER,
            modality=case.modality,
            raw_text=case.initial_input,
            transcript_text=case.initial_input if case.modality is InputModality.VOICE else None,
        )
        return detail, (time.perf_counter() - started_at) * 1000.0, None
    except CitationValidationError as error:
        return None, (time.perf_counter() - started_at) * 1000.0, str(error)


def _run_needs_info_loop(
    case: EvaluationCase,
    initial_detail: dict[str, Any] | None,
    runtime: _CaseRuntime,
) -> tuple[dict[str, Any] | None, float, str | None, list[dict[str, Any]]]:
    current = initial_detail
    elapsed_ms = 0.0
    blocked_error: str | None = None
    loop_trace: list[dict[str, Any]] = []
    allowed_fields = set(InstructionRecord.model_fields)

    while (
        current is not None
        and current["case"].status is CaseStatus.NEEDS_INFO
        and current["case"].auto_round_count < 3
    ):
        next_round = current["case"].auto_round_count + 1
        round_payload = case.simulated_engineer_responses.get(f"round_{next_round}")
        if not round_payload:
            break
        requested = _requested_items(current, runtime.confidence_threshold)
        revealed = _filter_simulated_response(round_payload, requested)
        if not revealed:
            break

        structured_updates = {key: field_val for key, field_val in revealed.items() if key in allowed_fields}
        additional_text = revealed.get("additional_text")
        photo_attached = bool(revealed.get("photo_attached"))
        round_start = time.perf_counter()
        try:
            current = runtime.coordinator.submit_needs_info(
                case_id=current["case"].case_id,
                actor_role=UserRole.SITE_ENGINEER,
                structured_updates=structured_updates,
                additional_text=additional_text if isinstance(additional_text, str) else None,
                photo_bytes=b"synthetic-photo" if photo_attached else None,
                photo_filename="site_photo.jpg" if photo_attached else None,
            )
            elapsed_ms += (time.perf_counter() - round_start) * 1000.0
            loop_trace.append({
                "round": next_round,
                "requested_items": sorted(requested),
                "revealed_updates": revealed,
                "resulting_status": current["case"].status.value,
                "auto_round_count": current["case"].auto_round_count,
            })
        except CitationValidationError as error:
            elapsed_ms += (time.perf_counter() - round_start) * 1000.0
            blocked_error = str(error)
            loop_trace.append({
                "round": next_round,
                "requested_items": sorted(requested),
                "revealed_updates": revealed,
                "resulting_status": "CITATION_BLOCKED",
                "blocked_error": blocked_error,
            })
            break

    return current, elapsed_ms, blocked_error, loop_trace


def _evaluate_baselines(case: EvaluationCase, runtime: _CaseRuntime) -> tuple[dict[str, Any], dict[str, Any]]:
    sp_start = time.perf_counter()
    sp_prediction = run_single_prompt(
        project_id=case.project_id,
        text=case.initial_input,
        modality=case.modality,
        repository=runtime.repository,
        llm_client=runtime.cached_llm,
    )
    single_prompt = _score_baseline(case, sp_prediction, runtime, (time.perf_counter() - sp_start) * 1000.0)

    fnl_start = time.perf_counter()
    fnl_prediction = run_fixed_no_loop(
        project_id=case.project_id,
        case_id=f"FIXED-{case.case_id}",
        text=case.initial_input,
        modality=case.modality,
        repository=runtime.repository,
        llm_client=runtime.cached_llm,
    )
    fixed_no_loop = _score_baseline(case, fnl_prediction, runtime, (time.perf_counter() - fnl_start) * 1000.0)
    return single_prompt, fixed_no_loop


def _evaluate_case(case: EvaluationCase, runtime: _CaseRuntime) -> dict[str, Any]:
    first_detail, first_latency_ms, first_blocked_error = _run_first_turn(case, runtime)
    initial_missing = (
        [entry.evidence_id for entry in first_detail["evidence"] if entry.status is EvidenceStatus.MISSING]
        if first_detail is not None
        else []
    )
    first_turn_scored = _score_coordinator_state(
        case,
        first_detail,
        runtime,
        initial_missing=initial_missing,
        latency_ms=first_latency_ms,
        blocked_error=first_blocked_error,
    )

    final_detail, loop_latency_ms, loop_blocked_error, loop_trace = _run_needs_info_loop(
        case, first_detail, runtime,
    )
    final_scored = _score_coordinator_state(
        case,
        final_detail,
        runtime,
        initial_missing=initial_missing,
        latency_ms=first_latency_ms + loop_latency_ms,
        blocked_error=loop_blocked_error or first_blocked_error,
    )
    single_prompt_scored, fixed_no_loop_scored = _evaluate_baselines(case, runtime)

    return {
        "case_id": case.case_id,
        "split": runtime.split,
        "project_id": case.project_id,
        "language": case.language,
        "modality": case.modality.value,
        "confidence_threshold": runtime.confidence_threshold,
        "ground_truth": case.ground_truth.model_dump(mode="json"),
        "loop_trace": loop_trace,
        "systems": {
            "full_final": final_scored,
            "full_first_turn": first_turn_scored,
            "single_prompt": single_prompt_scored,
            "fixed_no_loop": fixed_no_loop_scored,
        },
    }


def _aggregate_system_metrics(case_outcomes: list[dict[str, Any]], system_name: str) -> dict[str, Any]:
    count = len(case_outcomes)
    if count == 0:
        raise ValueError("Cannot aggregate metrics for zero cases")

    entries = [outcome["systems"][system_name] for outcome in case_outcomes]
    metrics = [entry["metrics"] for entry in entries]
    positives = [m for m in metrics if m["expected_possibly_additional"]]
    recall = (
        sum(1 for m in positives if m["predicted_possibly_additional"]) / len(positives)
        if positives
        else None
    )
    return {
        "extraction_accuracy": sum(m["extraction_accuracy"] for m in metrics) / count,
        "scope_accuracy": sum(1 for m in metrics if m["scope_correct"]) / count,
        "possibly_additional_recall": recall,
        "evidence_completeness": sum(m["evidence_completeness"] for m in metrics) / count,
        "initial_missing_evidence_recall": sum(m["initial_missing_evidence_recall"] for m in metrics) / count,
        "invalid_action_rate": sum(1 for m in metrics if m["invalid_action"]) / count,
        "human_intervention_rate": sum(1 for m in metrics if m["human_intervention"]) / count,
        "avg_latency_ms": sum(m["latency_ms"] for m in metrics) / count,
        "blocked_citation_count": sum(1 for entry in entries if entry.get("citation_blocked")),
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _run_single_threshold(spec: _ThresholdRunSpec) -> dict[str, Any]:
    cached_llm = _build_cached_client(spec)
    project, clauses, boq_items = _load_seed_project(spec.data_root)

    with tempfile.TemporaryDirectory(prefix="siteproof_eval_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        connection = connect(tmp_path / "eval.db")
        try:
            repository = Repository(connection)
            index_project(project, clauses, boq_items, repository, chroma_path=str(tmp_path / "chroma"))
            runtime = _CaseRuntime(
                coordinator=CoordinatorService(
                    repository,
                    InstructionAgent(cached_llm),
                    ScopeAgent(cached_llm, repository),
                    VariationAgent(),
                    confidence_threshold=spec.confidence_threshold,
                ),
                repository=repository,
                cached_llm=cached_llm,
                valid_clauses={clause.clause_id for clause in clauses},
                valid_boq={boq_item.item_code for boq_item in boq_items},
                confidence_threshold=spec.confidence_threshold,
                split=spec.split,
            )

            case_outcomes: list[dict[str, Any]] = []
            case_files: list[str] = []
            cases_dir = spec.run_output_dir / "cases"
            for case in spec.cases:
                outcome = _evaluate_case(case, runtime)
                case_path = cases_dir / f"{case.case_id}.json"
                _write_json(case_path, outcome)
                case_outcomes.append(outcome)
                case_files.append(str(case_path.relative_to(spec.run_output_dir).as_posix()))
        finally:
            # Close SQLite before TemporaryDirectory cleanup so Windows releases file locks.
            connection.close()

    summary = {
        "split": spec.split,
        "case_count": len(case_outcomes),
        "case_ids": [outcome["case_id"] for outcome in case_outcomes],
        "confidence_threshold": spec.confidence_threshold,
        "offline": spec.offline,
        "provider": spec.settings.llm_provider,
        "cache_dir": str(spec.cache_dir),
        "systems": {
            system_name: _aggregate_system_metrics(case_outcomes, system_name)
            for system_name in SYSTEM_NAMES
        },
        "case_files": case_files,
    }
    _write_json(spec.run_output_dir / "summary.json", summary)
    return summary


def _select_best_threshold(runs: dict[str, dict[str, Any]]) -> float:
    def score(run_pair: tuple[str, dict[str, Any]]) -> tuple[float, float, float, float]:
        full = run_pair[1]["systems"]["full_final"]
        recall = full["possibly_additional_recall"]
        return (
            recall if recall is not None else -1.0,
            full["scope_accuracy"],
            full["evidence_completeness"],
            -full["human_intervention_rate"],
        )

    best_key, _ = max(runs.items(), key=score)
    return float(best_key)


def _validate_threshold(candidate: float) -> float:
    threshold = float(candidate)
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"confidence threshold must be between 0 and 1, got {candidate}")
    return threshold


def run_evaluation(
    *,
    split: str,
    data_root: str | Path = "data",
    cache_dir: str | Path = ".eval_cache",
    output_dir: str | Path = "eval/results",
    confidence_threshold: float | None = None,
    sweep_thresholds: Sequence[float] | None = None,
    offline: bool = False,
    llm_client: Any = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    if split not in {"dev", "test"}:
        raise ValueError("split must be 'dev' or 'test'")
    if sweep_thresholds is not None:
        if split != "dev":
            raise ValueError("--sweep-thresholds is restricted to --split dev to prevent test-set leakage")
        if not sweep_thresholds:
            raise ValueError("sweep_thresholds must contain at least one threshold")
        validated_sweep = [_validate_threshold(candidate) for candidate in sweep_thresholds]
    else:
        validated_sweep = None

    resolved_settings = settings or Settings()
    data_path = Path(data_root)
    cache_path = Path(cache_dir)
    out_path = Path(output_dir)
    cases = load_cases(split, data_root=data_path)

    if validated_sweep is not None:
        runs: dict[str, dict[str, Any]] = {}
        for threshold in validated_sweep:
            label = f"{threshold:g}"
            runs[label] = _run_single_threshold(_ThresholdRunSpec(
                split=split,
                cases=cases,
                data_root=data_path,
                cache_dir=cache_path,
                run_output_dir=out_path / split / f"threshold_{label}",
                confidence_threshold=threshold,
                offline=offline,
                settings=resolved_settings,
                llm_client=llm_client,
            ))
        sweep_summary = {
            "split": split,
            "case_count": len(cases),
            "case_ids": [case.case_id for case in cases],
            "sweep_thresholds": validated_sweep,
            "recommended_threshold": _select_best_threshold(runs),
            "offline": offline,
            "provider": resolved_settings.llm_provider,
            "cache_dir": str(cache_path),
            "runs": runs,
        }
        _write_json(out_path / split / "summary.json", sweep_summary)
        return sweep_summary

    threshold = _validate_threshold(
        resolved_settings.confidence_threshold if confidence_threshold is None else confidence_threshold,
    )
    return _run_single_threshold(_ThresholdRunSpec(
        split=split,
        cases=cases,
        data_root=data_path,
        cache_dir=cache_path,
        run_output_dir=out_path / split,
        confidence_threshold=threshold,
        offline=offline,
        settings=resolved_settings,
        llm_client=llm_client,
    ))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the SiteProof AI evaluation harness.")
    parser.add_argument("--split", required=True, choices=("dev", "test"), help="Dataset split to evaluate.")
    parser.add_argument("--confidence-threshold", type=float, default=None, help="Override confidence threshold.")
    parser.add_argument(
        "--sweep-thresholds",
        type=float,
        nargs="+",
        default=None,
        help="Dev-only threshold sweep values (e.g. 0.65 0.75 0.85).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Require all LLM responses to be served from disk cache; fail loudly on any miss.",
    )
    parser.add_argument("--cache-dir", default=".eval_cache", help="Directory for disk-cached LLM responses.")
    parser.add_argument("--output-dir", default="eval/results", help="Directory for per-case and summary JSONs.")
    parser.add_argument("--data-root", default="data", help="Root directory containing seed_project, dev_set, test_set.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    summary = run_evaluation(
        split=args.split,
        data_root=args.data_root,
        cache_dir=args.cache_dir,
        output_dir=args.output_dir,
        confidence_threshold=args.confidence_threshold,
        sweep_thresholds=args.sweep_thresholds,
        offline=args.offline,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
