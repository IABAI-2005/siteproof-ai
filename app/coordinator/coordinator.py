"""Deterministic Coordinator for the Phase 3 instruction intake workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.agents.variation_agent import VariationAgent
from app.domain.enums import CaseStatus, ClientOutcome, ClosureReason, InputModality, ScopeLabel, UserRole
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
        self._exports: dict[tuple[str, int], dict[str, bytes | str]] = {}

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

    def get_case(self, case_id: str) -> dict:
        if case_id not in self._states:
            raise KeyError(f"Unknown case: {case_id}")
        return {**self._detail(case_id), "drafts": self.repository.list_drafts(case_id)}

    def list_cases(self, project_id: str | None = None) -> list[dict]:
        return [
            self.get_case(case_id)
            for case_id, state in self._states.items()
            if project_id is None or state["case"].project_id == project_id
        ]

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
        if action == "RETURN_TO_ENGINEER":
            self._qs_sendback_cases.add(case_id)
            target = CaseStatus.NEEDS_INFO
        elif action == "APPROVE_TO_PM":
            if state["scope"].scope_label is not ScopeLabel.POSSIBLY_ADDITIONAL or state.get("draft") is None:
                raise ValueError("Only drafted possibly-additional cases can go to PM")
            target = CaseStatus.PM_APPROVAL
        else:
            raise ValueError(f"Unsupported QS action: {action}")
        updated_case = case.model_copy(update={"status": target, "updated_at": self._now()})
        self._persist_state(updated_case, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
        self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target)
        return self._detail(case_id)

    def pm_review_action(self, case_id: str, actor_role: UserRole, action: str) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role is not UserRole.PM:
            self._blocked(case_id, actor_role, "pm_review_action", "Only PM may perform PM review")
            raise PermissionError("Only PM may perform PM review")
        if case.status is not CaseStatus.PM_APPROVAL:
            raise ValueError("Case is not awaiting PM approval")
        if action == "RETURN_TO_QS":
            target = CaseStatus.UNDER_REVIEW
        elif action == "APPROVE_AND_SUBMIT":
            target = CaseStatus.SUBMITTED
            from app.export.variation_exporter import VariationExporter

            exporter = VariationExporter()
            draft = state["draft"]
            self._exports[(case_id, draft.version)] = {
                "md": exporter.to_markdown(draft), "pdf": exporter.to_pdf(draft),
            }
        else:
            raise ValueError(f"Unsupported PM action: {action}")
        updated_case = case.model_copy(update={"status": target, "updated_at": self._now()})
        self._persist_state(updated_case, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
        self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target)
        return self._detail(case_id)

    def get_export(self, case_id: str, format: str = "md", version: int | None = None):
        state = self._states[case_id]
        if state["case"].status not in {CaseStatus.SUBMITTED, CaseStatus.AWAITING_CLIENT, CaseStatus.CLOSED}:
            raise ValueError("Exports are available after submission")
        draft = state.get("draft")
        version = version or (draft.version if draft else None)
        artifact = self._exports.get((case_id, version), {}).get(format)
        if artifact is None:
            raise ValueError("Requested export does not exist")
        return artifact

    def mark_sent_to_client(self, case_id: str, actor_role: UserRole) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role not in {UserRole.PM, UserRole.QS}:
            self._blocked(case_id, actor_role, "mark_sent_to_client", "Only PM or QS may mark sent")
            raise PermissionError("Only PM or QS may mark sent")
        if case.status is not CaseStatus.SUBMITTED:
            raise ValueError("Case is not submitted")
        updated = case.model_copy(update={"status": CaseStatus.AWAITING_CLIENT, "client_sent_at": self._now(), "updated_at": self._now()})
        self._persist_state(updated, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
        self._save_audit(case_id, actor_role, "mark_sent_to_client", from_status=case.status, to_status=updated.status)
        return self._detail(case_id)

    def record_client_response(self, case_id: str, actor_role: UserRole, outcome: ClientOutcome, reopen_for_revision: bool = False, notes: str = "") -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role not in {UserRole.PM, UserRole.QS}:
            self._blocked(case_id, actor_role, "record_client_response", "Only PM or QS may record client responses")
            raise PermissionError("Only PM or QS may record client responses")
        if case.status is not CaseStatus.AWAITING_CLIENT:
            raise ValueError("Case is not awaiting a client response")
        if outcome is ClientOutcome.REVISED and reopen_for_revision:
            target, reason = CaseStatus.UNDER_REVIEW, None
        else:
            target = CaseStatus.CLOSED
            reason = ClosureReason.CLIENT_ACCEPTED if outcome is ClientOutcome.ACCEPTED else (
                ClosureReason.CLIENT_REJECTED if outcome is ClientOutcome.REJECTED else ClosureReason.CLIENT_REVISED_CLOSED
            )
        updated = case.model_copy(update={"status": target, "client_outcome": outcome, "closure_reason": reason, "updated_at": self._now()})
        draft = state.get("draft")
        if target is CaseStatus.UNDER_REVIEW and draft is not None:
            draft = draft.model_copy(update={"draft_id": f"{case_id}-draft-{draft.version + 1}", "version": draft.version + 1})
        self._persist_state(updated, state["instruction"], state["scope"], state["evidence"], draft)
        self._save_audit(case_id, actor_role, "record_client_response", from_status=case.status, to_status=target, reason=notes)
        return {**self._detail(case_id), "drafts": self.repository.list_drafts(case_id)}
