"""Deterministic Coordinator for the Phase 3 instruction intake workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.agents.variation_agent import VariationAgent
from app.domain.enums import CaseStatus, InputModality, ScopeLabel, UserRole
from app.domain.models import AgentMessage, AuditEvent, CaseRecord, EvidenceItem, InstructionRecord, ScopeAssessment


class CitationValidationError(ValueError):
    """Raised when an agent cites a document ID absent from the project index."""


class CoordinatorService:
    CRITICAL_FIELDS = (
        "work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester",
    )

    def __init__(self, repository, instruction_agent, scope_agent, variation_agent=None, confidence_threshold=0.75):
        self.repository = repository
        self.instruction_agent = instruction_agent
        self.scope_agent = scope_agent
        self.variation_agent = variation_agent or VariationAgent()
        self.confidence_threshold = confidence_threshold
        self._states: dict[str, dict] = {}
        self._qs_sendback_cases: set[str] = set()

    @staticmethod
    def _new_case_id() -> str:
        return f"CASE-{uuid4().hex[:10]}"

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _save_audit(
        self,
        case_id: str,
        actor_role: UserRole,
        action: str,
        *,
        from_status: CaseStatus | None = None,
        to_status: CaseStatus | None = None,
        blocked: bool = False,
        reason: str | None = None,
        original=None,
        new=None,
    ) -> None:
        self.repository.save_audit(AuditEvent(
            event_id=f"AUDIT-{uuid4().hex}", case_id=case_id, actor_role=actor_role,
            action=action, from_status=from_status, to_status=to_status,
            blocked=blocked, reason=reason,
            original_value_json=original, new_value_json=new,
        ))

    def _blocked(self, case_id: str, actor_role: UserRole, action: str, reason: str) -> None:
        self._save_audit(case_id, actor_role, action, blocked=True, reason=reason)

    def _validate_citations(self, project_id: str, case_id: str, actor_role: UserRole, scope: ScopeAssessment) -> None:
        clauses = {
            row[0] for row in self.repository.connection.execute(
                "SELECT clause_id FROM clauses WHERE project_id = ?", (project_id,)
            ).fetchall()
        }
        boq_items = {
            row[0] for row in self.repository.connection.execute(
                "SELECT item_code FROM boq_items WHERE project_id = ?", (project_id,)
            ).fetchall()
        }
        missing_clauses = sorted(set(scope.cited_clause_ids) - clauses)
        missing_boq = sorted(set(scope.cited_boq_ids) - boq_items)
        if missing_clauses or missing_boq:
            reason = f"Invalid citations: clauses={missing_clauses}, boq_items={missing_boq}"
            self._blocked(case_id, actor_role, "citation_validation", reason)
            raise CitationValidationError(reason)

    @classmethod
    def _low_confidence_critical_field(cls, instruction: InstructionRecord, threshold: float) -> bool:
        confidences = instruction.field_confidences
        return any(
            field in instruction.missing_fields
            or getattr(instruction, field) in (None, "")
            or confidences.get(field, 0.0) < threshold
            for field in cls.CRITICAL_FIELDS
        )

    @staticmethod
    def _missing_non_verbal_evidence(instruction: InstructionRecord, evidence: list[EvidenceItem]) -> bool:
        return any(
            item.status.value == "missing"
            and not (instruction.form.value == "verbal" and item.evidence_id == "written_instruction")
            for item in evidence
        )

    def _needs_info(self, instruction: InstructionRecord, scope: ScopeAssessment, evidence: list[EvidenceItem]) -> bool:
        if self._low_confidence_critical_field(instruction, self.confidence_threshold):
            return True
        if scope.confidence < self.confidence_threshold:
            return True
        if scope.scope_label in {ScopeLabel.AMBIGUOUS, ScopeLabel.INSUFFICIENT_INFO}:
            return True
        return self._missing_non_verbal_evidence(instruction, evidence)

    @staticmethod
    def _prompts(instruction: InstructionRecord, evidence: list[EvidenceItem]) -> list[str]:
        prompts = list(instruction.missing_fields)
        prompts.extend(item.evidence_id for item in evidence if item.status.value == "missing" and item.evidence_id not in prompts)
        return prompts

    def _detail(self, case_id: str) -> dict:
        state = self._states[case_id]
        return {
            "case": state["case"], "instruction": state["instruction"],
            "scope": state["scope"], "evidence": state["evidence"], "draft": state.get("draft"),
        }

    def _persist_state(self, case: CaseRecord, instruction: InstructionRecord, scope: ScopeAssessment, evidence: list[EvidenceItem], draft=None) -> None:
        self.repository.save_case(case)
        if draft is not None:
            self.repository.save_draft(draft)
        self._states[case.case_id] = {
            "case": case, "instruction": instruction, "scope": scope,
            "evidence": evidence, "draft": draft,
        }

    def _record_agent_message(self, case: CaseRecord, message_type: str, payload: dict) -> None:
        self.repository.save_message(AgentMessage(
            message_id=f"MSG-{uuid4().hex}", case_id=case.case_id, round_num=case.auto_round_count,
            sender="Coordinator", recipient="CaseState", message_type=message_type, payload_json=payload,
        ))

    def submit_instruction(
        self,
        project_id: str,
        actor_role: UserRole,
        modality: InputModality,
        raw_text: str | None = None,
        transcript_text: str | None = None,
        **kwargs,
    ) -> dict:
        case_id = self._new_case_id()
        if actor_role is not UserRole.SITE_ENGINEER:
            self._blocked(case_id, actor_role, "submit_instruction", "Only SITE_ENGINEER may submit an instruction")
            raise PermissionError("Only SITE_ENGINEER may submit an instruction")
        text = raw_text or transcript_text or ""
        if not text.strip():
            self._blocked(case_id, actor_role, "submit_instruction", "Instruction text is required")
            raise ValueError("Instruction text is required")

        instruction = self.instruction_agent.extract(text, modality)
        scope, evidence = self.scope_agent.assess(project_id, case_id, instruction)
        self._validate_citations(project_id, case_id, actor_role, scope)
        status = CaseStatus.NEEDS_INFO if self._needs_info(instruction, scope, evidence) else CaseStatus.UNDER_REVIEW
        case = CaseRecord(
            case_id=case_id, project_id=project_id, status=status,
            raw_input_text=text, transcript_text=transcript_text, modality=modality,
            needs_info_prompts=self._prompts(instruction, evidence) if status is CaseStatus.NEEDS_INFO else [],
        )
        draft = self.variation_agent.generate(case_id, instruction, scope, evidence) if status is CaseStatus.UNDER_REVIEW else None
        self._persist_state(case, instruction, scope, evidence, draft)
        self._record_agent_message(case, "instruction_assessed", {"scope_label": scope.scope_label.value})
        self._save_audit(case_id, actor_role, "submit_instruction", to_status=status)
        return self._detail(case_id)

    def submit_needs_info(
        self,
        case_id: str,
        actor_role: UserRole,
        structured_updates: dict,
        additional_text: str | None = None,
        **kwargs,
    ) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role is not UserRole.SITE_ENGINEER:
            self._blocked(case_id, actor_role, "submit_needs_info", "Only SITE_ENGINEER may answer NEEDS_INFO")
            raise PermissionError("Only SITE_ENGINEER may answer NEEDS_INFO")
        if case.status is not CaseStatus.NEEDS_INFO:
            raise ValueError("Case is not awaiting information")

        instruction = state["instruction"]
        if additional_text and additional_text.strip():
            instruction = self.instruction_agent.extract(additional_text, case.modality)
        elif structured_updates:
            allowed = set(InstructionRecord.model_fields)
            updates = {key: value for key, value in structured_updates.items() if key in allowed}
            confidences = dict(instruction.field_confidences)
            for key in updates:
                if key in self.CRITICAL_FIELDS:
                    confidences[key] = 1.0
            updates["field_confidences"] = confidences
            updates["missing_fields"] = [
                field for field in instruction.missing_fields
                if field not in updates or updates[field] in (None, "")
            ]
            instruction = instruction.model_copy(update=updates)

        scope, evidence = self.scope_agent.assess(case.project_id, case_id, instruction)
        self._validate_citations(case.project_id, case_id, actor_role, scope)
        sendback = case_id in self._qs_sendback_cases
        round_count = case.auto_round_count if sendback else case.auto_round_count + 1
        max_rounds = round_count >= 3
        status = CaseStatus.UNDER_REVIEW if max_rounds or not self._needs_info(instruction, scope, evidence) else CaseStatus.NEEDS_INFO
        updated_case = case.model_copy(update={
            "status": status, "auto_round_count": min(round_count, 3), "max_rounds_reached": max_rounds,
            "needs_info_prompts": self._prompts(instruction, evidence) if status is CaseStatus.NEEDS_INFO else [],
            "updated_at": self._now(),
        })
        draft = self.variation_agent.generate(case_id, instruction, scope, evidence) if status is CaseStatus.UNDER_REVIEW else state.get("draft")
        self._persist_state(updated_case, instruction, scope, evidence, draft)
        self._record_agent_message(updated_case, "needs_info_assessed", {"round": round_count})
        self._save_audit(case_id, actor_role, "submit_needs_info", from_status=case.status, to_status=status)
        return self._detail(case_id)

    def qs_review_action(self, case_id: str, actor_role: UserRole, action: str, **kwargs) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role is not UserRole.QS:
            self._blocked(case_id, actor_role, "qs_review_action", "Only QS may perform QS review")
            raise PermissionError("Only QS may perform QS review")
        if case.status is not CaseStatus.UNDER_REVIEW:
            raise ValueError("Case is not ready for QS review")
        if action != "RETURN_TO_ENGINEER":
            raise ValueError(f"Unsupported Phase 3 QS action: {action}")
        self._qs_sendback_cases.add(case_id)
        updated_case = case.model_copy(update={"status": CaseStatus.NEEDS_INFO, "updated_at": self._now()})
        self._persist_state(updated_case, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
        self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=CaseStatus.NEEDS_INFO)
        return self._detail(case_id)
