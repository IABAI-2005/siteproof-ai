"""Deterministic Coordinator for the Phase 3 instruction intake workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from app.agents.fallback import deterministic_assess, deterministic_extract
from app.agents.variation_agent import VariationAgent
from app.domain.enums import CaseStatus, ClientOutcome, ClosureReason, EvidenceStatus, InputModality, InstructionForm, ScopeLabel, UserRole
from app.domain.models import AgentMessage, AuditEvent, CaseRecord, EvidenceItem, InstructionRecord, ScopeAssessment
from app.ingestion.report_parser import extract_report_text
from app.providers.llm_base import is_provider_unavailable


class CitationValidationError(ValueError):
    """Raised when an agent cites a document ID absent from the project index."""


class CoordinatorService:
    CRITICAL_FIELDS = (
        "work", "requested_quantity", "installed_quantity", "location", "requester", "form",
    )
    EXCLUDED_PROMPT_FIELDS = frozenset({"boq_quantity", "deadline"})
    ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}
    ALLOWED_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
    ALLOWED_EVIDENCE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".txt", ".csv", ".xlsx", ".docx"}
    PROVIDER_COOLDOWN_SECONDS = 300

    def __init__(
        self,
        repository,
        instruction_agent,
        scope_agent,
        variation_agent=None,
        confidence_threshold=0.75,
        *,
        transcriber=None,
        evidence_dir: str | Path | None = None,
    ):
        self.repository = repository
        self.instruction_agent = instruction_agent
        self.scope_agent = scope_agent
        self.variation_agent = variation_agent or VariationAgent()
        self.confidence_threshold = confidence_threshold
        self.transcriber = transcriber
        self.evidence_dir = Path(evidence_dir) if evidence_dir is not None else Path(tempfile.gettempdir()) / "siteproof_evidence"
        self._states: dict[str, dict] = {}
        self._qs_sendback_cases: set[str] = set()
        self._exports: dict[tuple[str, int], dict[str, bytes | str]] = {}
        self._supplied_evidence: dict[str, dict[str, str]] = {}
        self._provider_cooldown_until = 0.0

    def transcribe_voice(self, audio_bytes: bytes, filename: str = "audio.wav") -> dict[str, str]:
        if not audio_bytes:
            raise ValueError("Audio file is empty")
        suffix = Path(filename).suffix.lower()
        if suffix not in self.ALLOWED_AUDIO_EXTENSIONS:
            raise ValueError(f"Unsupported audio format '{suffix or 'unknown'}'")
        transcriber = self.transcriber
        if transcriber is None:
            from app.providers.stt_whisper import WhisperTranscriber

            transcriber = WhisperTranscriber()
            self.transcriber = transcriber
        if hasattr(transcriber, "transcribe_with_metadata"):
            return transcriber.transcribe_with_metadata(audio_bytes, filename)
        return {"transcript": transcriber.transcribe(audio_bytes, filename), "detected_language": "unknown"}

    def _store_attachment(self, case_id: str, content: bytes, filename: str, *, subdir: str | None = None) -> str:
        safe_name = Path(filename).name or f"attachment-{uuid4().hex[:8]}"
        target_dir = self.evidence_dir / case_id
        if subdir:
            safe_subdir = Path(subdir).name
            if safe_subdir and safe_subdir not in {".", ".."}:
                target_dir = target_dir / safe_subdir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / safe_name
        target.write_bytes(content)
        return str(target)

    def _validate_photo(self, photo_bytes: bytes | None, photo_filename: str | None) -> tuple[bytes, str]:
        if not photo_bytes:
            raise ValueError("Photo attachment is empty")
        filename = photo_filename or "photo.jpg"
        suffix = Path(filename).suffix.lower()
        if suffix not in self.ALLOWED_PHOTO_EXTENSIONS:
            raise ValueError(f"Unsupported photo format '{suffix or 'unknown'}'")
        return photo_bytes, filename

    def _validate_evidence_file(self, content: bytes | None, filename: str | None) -> tuple[bytes, str]:
        if not content:
            raise ValueError("Evidence attachment is empty")
        name = filename or "evidence.pdf"
        suffix = Path(name).suffix.lower()
        if suffix not in self.ALLOWED_EVIDENCE_EXTENSIONS:
            raise ValueError(f"Unsupported evidence file format '{suffix or 'unknown'}'")
        return content, name

    @staticmethod
    def _apply_supplied_evidence(
        evidence: list[EvidenceItem],
        supplied: dict[str, str] | None,
    ) -> list[EvidenceItem]:
        if not supplied:
            return evidence
        return [
            item.model_copy(update={"status": EvidenceStatus.PRESENT, "attachment_path": supplied[item.evidence_id]})
            if item.evidence_id in supplied else item
            for item in evidence
        ]

    @staticmethod
    def _apply_photo_evidence(evidence: list[EvidenceItem], photo_path: str | None) -> list[EvidenceItem]:
        if not photo_path:
            return evidence
        return [
            item.model_copy(update={"status": EvidenceStatus.PRESENT, "attachment_path": photo_path})
            if item.evidence_id == "photo" else item
            for item in evidence
        ]

    @classmethod
    def _existing_photo_path(cls, attachment_paths: list[str]) -> str | None:
        for path in reversed(attachment_paths):
            if Path(path).suffix.lower() in cls.ALLOWED_PHOTO_EXTENSIONS:
                return path
        return None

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
        for field in cls.CRITICAL_FIELDS:
            if field in instruction.missing_fields:
                return True
            field_val = getattr(instruction, field)
            if field == "form":
                if field_val is InstructionForm.UNKNOWN or confidences.get("form", 1.0) < threshold:
                    return True
            elif field_val in (None, "") or confidences.get(field, 0.0) < threshold:
                return True
        return False

    @staticmethod
    def _missing_non_verbal_evidence(instruction: InstructionRecord, evidence: list[EvidenceItem]) -> bool:
        return any(
            item.status.value == "missing"
            and not (instruction.form.value == "verbal" and item.evidence_id == "written_instruction")
            for item in evidence
        )

    def _provider_in_cooldown(self) -> bool:
        return time.monotonic() < self._provider_cooldown_until

    def _engage_provider_cooldown(self) -> None:
        self._provider_cooldown_until = time.monotonic() + self.PROVIDER_COOLDOWN_SECONDS

    def _provider_recovered(self) -> None:
        self._provider_cooldown_until = 0.0

    def _extract_instruction(self, text: str, modality: InputModality) -> tuple[InstructionRecord, str]:
        """Run the configured extraction agent, degrading to deterministic extraction.

        Only provider outages fall back; malformed inputs and programming errors still raise.
        The returned mode is ``"offline"`` when the deterministic fallback was used so the
        UI and audit trail can label the case as a demo/offline assessment.
        """
        if self._provider_in_cooldown():
            return deterministic_extract(text, modality), "offline"
        try:
            instruction = self.instruction_agent.extract(text, modality)
            self._provider_recovered()
            return instruction, "live"
        except Exception as error:
            if not is_provider_unavailable(error):
                raise
            self._engage_provider_cooldown()
            return deterministic_extract(text, modality), "offline"

    def _assess_scope(
        self,
        project_id: str,
        case_id: str,
        instruction: InstructionRecord,
    ) -> tuple[ScopeAssessment, list[EvidenceItem], str]:
        """Run the configured scope agent, degrading to retrieval-only assessment on outage."""
        if self._provider_in_cooldown():
            scope, evidence = deterministic_assess(self.repository, project_id, case_id, instruction)
            return scope, evidence, "offline"
        try:
            scope, evidence = self.scope_agent.assess(project_id, case_id, instruction)
            self._provider_recovered()
            return scope, evidence, "live"
        except Exception as error:
            if not is_provider_unavailable(error):
                raise
            self._engage_provider_cooldown()
            scope, evidence = deterministic_assess(self.repository, project_id, case_id, instruction)
            return scope, evidence, "offline"

    @staticmethod
    def _combine_modes(*modes: str) -> str:
        return "offline" if any(mode == "offline" for mode in modes) else "live"

    def _needs_info(self, instruction: InstructionRecord, scope: ScopeAssessment, evidence: list[EvidenceItem]) -> bool:
        if self._low_confidence_critical_field(instruction, self.confidence_threshold):
            return True
        if self._missing_non_verbal_evidence(instruction, evidence):
            return True
        # FR-009 & FR-011: complete site evidence with a genuine document conflict or low scope
        # confidence escalates directly to UNDER_REVIEW rather than burning NEEDS_INFO rounds.
        if scope.conflict_detected:
            return False
        return scope.scope_label in {ScopeLabel.AMBIGUOUS, ScopeLabel.INSUFFICIENT_INFO}

    @classmethod
    def _prompts(
        cls,
        instruction: InstructionRecord,
        evidence: list[EvidenceItem],
        threshold: float = 0.75,
    ) -> list[str]:
        prompts: list[str] = []
        for field in instruction.missing_fields:
            if field in cls.CRITICAL_FIELDS and field not in cls.EXCLUDED_PROMPT_FIELDS and field not in prompts:
                prompts.append(field)
        for field in cls.CRITICAL_FIELDS:
            if field in prompts:
                continue
            val = getattr(instruction, field)
            conf = instruction.field_confidences.get(field, 1.0 if field == "form" else 0.0)
            if (field == "form" and (val is InstructionForm.UNKNOWN or conf < threshold)) or (
                field != "form" and (val in (None, "") or conf < threshold)
            ):
                prompts.append(field)
        for item in evidence:
            if item.status.value != "missing":
                continue
            if instruction.form is InstructionForm.VERBAL and item.evidence_id == "written_instruction":
                continue
            if item.evidence_id == "requester_identity" and "requester" in prompts:
                continue
            if item.evidence_id not in prompts:
                prompts.append(item.evidence_id)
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
        return {
            **self._detail(case_id),
            "drafts": self.repository.list_drafts(case_id),
            "messages": self.repository.list_messages(case_id),
            "audit_events": self.repository.list_audits(case_id),
        }

    def list_cases(self, project_id: str | None = None) -> list[dict]:
        return [
            self.get_case(case_id)
            for case_id, state in self._states.items()
            if project_id is None or state["case"].project_id == project_id
        ]

    def _persist_state(self, case: CaseRecord, instruction: InstructionRecord, scope: ScopeAssessment, evidence: list[EvidenceItem], draft=None) -> None:
        self.repository.save_case(case)
        for item in evidence:
            self.repository.save_evidence(item)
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
        photo_bytes: bytes | None = None,
        photo_filename: str | None = None,
        report_bytes: bytes | None = None,
        report_filename: str | None = None,
        **kwargs,
    ) -> dict:
        case_id = self._new_case_id()
        if actor_role is not UserRole.SITE_ENGINEER:
            self._blocked(case_id, actor_role, "submit_instruction", "Only SITE_ENGINEER may submit an instruction")
            raise PermissionError("Only SITE_ENGINEER may submit an instruction")

        attachments: list[str] = []
        photo_path: str | None = None
        if modality is InputModality.SITE_REPORT and (report_bytes is not None or report_filename is not None):
            text = extract_report_text(report_bytes or b"", report_filename or "")
            attachments.append(self._store_attachment(case_id, report_bytes or b"", report_filename or "report.txt"))
        else:
            if photo_bytes is not None or photo_filename is not None:
                validated_bytes, validated_name = self._validate_photo(photo_bytes, photo_filename)
                photo_path = self._store_attachment(case_id, validated_bytes, validated_name)
                attachments.append(photo_path)
            text = (transcript_text if modality is InputModality.VOICE else None) or raw_text or transcript_text or ""

        if not text.strip():
            self._blocked(case_id, actor_role, "submit_instruction", "Instruction text is required")
            raise ValueError("Instruction text is required")

        instruction, extract_mode = self._extract_instruction(text, modality)
        scope, evidence, assess_mode = self._assess_scope(project_id, case_id, instruction)
        ai_mode = self._combine_modes(extract_mode, assess_mode)
        evidence = self._apply_photo_evidence(evidence, photo_path)
        self._validate_citations(project_id, case_id, actor_role, scope)
        status = CaseStatus.NEEDS_INFO if self._needs_info(instruction, scope, evidence) else CaseStatus.UNDER_REVIEW
        case = CaseRecord(
            case_id=case_id, project_id=project_id, status=status,
            raw_input_text=text, transcript_text=transcript_text, modality=modality,
            attachment_paths=attachments, ai_mode=ai_mode,
            needs_info_prompts=self._prompts(instruction, evidence, self.confidence_threshold) if status is CaseStatus.NEEDS_INFO else [],
        )
        draft = self.variation_agent.generate(case_id, instruction, scope, evidence) if status is CaseStatus.UNDER_REVIEW else None
        self._persist_state(case, instruction, scope, evidence, draft)
        self._record_agent_message(case, "instruction_assessed", {"scope_label": scope.scope_label.value, "ai_mode": ai_mode})
        self._save_audit(case_id, actor_role, "submit_instruction", to_status=status)
        return self._detail(case_id)

    def submit_needs_info(
        self,
        case_id: str,
        actor_role: UserRole,
        structured_updates: dict,
        additional_text: str | None = None,
        photo_bytes: bytes | None = None,
        photo_filename: str | None = None,
        evidence_confirmations: dict[str, str] | None = None,
        evidence_files: dict[str, tuple[bytes, str]] | None = None,
        **kwargs,
    ) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role is not UserRole.SITE_ENGINEER:
            self._blocked(case_id, actor_role, "submit_needs_info", "Only SITE_ENGINEER may answer NEEDS_INFO")
            raise PermissionError("Only SITE_ENGINEER may answer NEEDS_INFO")
        if case.status is not CaseStatus.NEEDS_INFO:
            raise ValueError("Case is not awaiting information")

        attachments = list(case.attachment_paths)
        supplied = dict(self._supplied_evidence.get(case_id, {}))
        photo_path = self._existing_photo_path(attachments)
        if photo_bytes is not None or photo_filename is not None:
            validated_bytes, validated_name = self._validate_photo(photo_bytes, photo_filename)
            photo_path = self._store_attachment(case_id, validated_bytes, validated_name)
            attachments.append(photo_path)
            supplied["photo"] = photo_path

        for ev_id, file_tuple in (evidence_files or {}).items():
            raw_bytes, raw_name = file_tuple
            validated_bytes, validated_name = self._validate_evidence_file(raw_bytes, raw_name)
            stored_path = self._store_attachment(case_id, validated_bytes, validated_name, subdir=ev_id)
            attachments.append(stored_path)
            supplied[ev_id] = stored_path

        for ev_id, note in (evidence_confirmations or {}).items():
            cleaned_note = str(note or "").strip()
            if not cleaned_note:
                continue
            if ev_id in supplied and not supplied[ev_id].startswith("Confirmed:"):
                supplied[ev_id] = f"{supplied[ev_id]} ({cleaned_note})"
            else:
                supplied[ev_id] = f"Confirmed: {cleaned_note}"

        instruction = state["instruction"]
        extract_mode = "live"
        if additional_text and additional_text.strip():
            # Re-extract from the original instruction plus the follow-up. Extracting the
            # follow-up alone would discard fields the first pass already resolved.
            combined_text = "\n".join(
                part for part in (case.raw_input_text, additional_text.strip()) if part
            )
            instruction, extract_mode = self._extract_instruction(combined_text, case.modality)
        if structured_updates:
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

        self._supplied_evidence[case_id] = supplied
        scope, evidence, assess_mode = self._assess_scope(case.project_id, case_id, instruction)
        ai_mode = self._combine_modes(extract_mode, assess_mode)
        evidence = self._apply_photo_evidence(evidence, photo_path)
        evidence = self._apply_supplied_evidence(evidence, supplied)
        self._validate_citations(case.project_id, case_id, actor_role, scope)
        sendback = case_id in self._qs_sendback_cases
        round_count = case.auto_round_count if sendback else case.auto_round_count + 1
        max_rounds = round_count >= 3
        status = CaseStatus.UNDER_REVIEW if max_rounds or not self._needs_info(instruction, scope, evidence) else CaseStatus.NEEDS_INFO
        updated_case = case.model_copy(update={
            "status": status, "auto_round_count": min(round_count, 3), "max_rounds_reached": max_rounds,
            "attachment_paths": attachments, "ai_mode": ai_mode,
            "needs_info_prompts": self._prompts(instruction, evidence, self.confidence_threshold) if status is CaseStatus.NEEDS_INFO else [],
            "updated_at": self._now(),
        })
        draft = self.variation_agent.generate(case_id, instruction, scope, evidence) if status is CaseStatus.UNDER_REVIEW else state.get("draft")
        self._persist_state(updated_case, instruction, scope, evidence, draft)
        self._record_agent_message(updated_case, "needs_info_assessed", {"round": round_count, "ai_mode": ai_mode})
        self._save_audit(case_id, actor_role, "submit_needs_info", from_status=case.status, to_status=status)
        return self._detail(case_id)

    @staticmethod
    def _draft_contradicts_instruction(markdown: str, instruction: InstructionRecord) -> bool:
        """Reject explicit summary fields that disagree with the recorded instruction."""
        import re

        fields = {
            "work": instruction.work,
            "requested quantity": str(instruction.requested_quantity),
            "installed quantity": str(instruction.installed_quantity),
            "location": instruction.location,
            "requester": instruction.requester,
        }
        for label, expected in fields.items():
            match = re.search(rf"(?im)^\s*{re.escape(label)}\s*:\s*(.*?)\s*$", markdown)
            if match:
                actual = match.group(1).strip()
                if label.endswith("quantity"):
                    try:
                        if float(actual) != float(expected):
                            return True
                    except (TypeError, ValueError):
                        return True
                elif actual != expected:
                    return True
        return False

    def qs_review_action(
        self,
        case_id: str,
        actor_role: UserRole,
        action: str,
        *,
        override_scope_label: ScopeLabel | str | None = None,
        override_clause_ids: list[str] | None = None,
        override_boq_ids: list[str] | None = None,
        draft_markdown: str | None = None,
        waive_evidence_ids: list[str] | None = None,
        reason: str | None = None,
        **forbidden_edits,
    ) -> dict:
        state = self._states[case_id]
        case = state["case"]
        if actor_role is not UserRole.QS:
            self._blocked(case_id, actor_role, "qs_review_action", "Only QS may perform QS review")
            raise PermissionError("Only QS may perform QS review")
        if case.status is not CaseStatus.UNDER_REVIEW:
            self._blocked(case_id, actor_role, action, "Case is not ready for QS review")
            raise ValueError("Case is not ready for QS review")

        def reject(message: str):
            self._blocked(case_id, actor_role, action, message)
            raise ValueError(message)

        if forbidden_edits:
            self._blocked(case_id, actor_role, action, f"QS action cannot edit protected case data: {sorted(forbidden_edits)}")
            raise PermissionError("QS actions cannot edit raw inputs, extracted fields, or audit/message history")

        if action == "CONFIRM_WITHIN_SCOPE_CLOSE":
            if state["scope"].scope_label is not ScopeLabel.WITHIN_SCOPE:
                reject("Only within-scope cases can be confirmed and closed")
            target = CaseStatus.CLOSED
            updated_case = case.model_copy(update={"status": target, "closure_reason": ClosureReason.CONFIRMED_WITHIN_SCOPE, "updated_at": self._now()})
            self._persist_state(updated_case, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
            self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target)
            return self._detail(case_id)
        elif action == "REJECT_CLOSE":
            target = CaseStatus.CLOSED
            updated_case = case.model_copy(update={"status": target, "closure_reason": ClosureReason.QS_REJECTED, "updated_at": self._now()})
            self._persist_state(updated_case, state["instruction"], state["scope"], state["evidence"], state.get("draft"))
            self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target, reason=reason)
            return self._detail(case_id)
        elif action == "RETURN_TO_ENGINEER":
            if any(value is not None for value in (override_scope_label, override_clause_ids, override_boq_ids, draft_markdown)) or waive_evidence_ids:
                reject("QS send-back cannot edit scope, draft, or evidence")
            self._qs_sendback_cases.add(case_id)
            target = CaseStatus.NEEDS_INFO
        elif action == "OVERRIDE_AND_DRAFT":
            if not reason or not reason.strip():
                reject("A reason is required for QS overrides")
            original_scope = state["scope"].model_dump(mode="json")
            original_draft = state.get("draft").body_markdown if state.get("draft") else None
            updates = {}
            if override_scope_label is not None:
                try:
                    updates["scope_label"] = ScopeLabel(override_scope_label)
                except ValueError:
                    reject("Invalid scope label")
            if override_clause_ids is not None:
                updates["cited_clause_ids"] = list(override_clause_ids)
            if override_boq_ids is not None:
                updates["cited_boq_ids"] = list(override_boq_ids)
            if updates:
                if updates.get("scope_label") is ScopeLabel.POSSIBLY_ADDITIONAL and "cited_boq_ids" not in updates and state["scope"].zero_match:
                    updates["cited_boq_ids"] = []
                if updates.get("scope_label") is ScopeLabel.POSSIBLY_ADDITIONAL and not updates.get("cited_boq_ids", state["scope"].cited_boq_ids):
                    updates["zero_match"] = True
                resolved_scope = state["scope"].model_copy(update=updates)
            else:
                resolved_scope = state["scope"]
            self._validate_citations(case.project_id, case_id, actor_role, resolved_scope)
            generated = self.variation_agent.generate(case_id, state["instruction"], resolved_scope, state["evidence"])
            if generated is None:
                reject("QS override must resolve the scope to Possibly additional to draft a variation")
            version = state["draft"].version if state.get("draft") else 1
            generated = generated.model_copy(update={"draft_id": f"{case_id}-draft-{version}", "version": version, "created_by_role": UserRole.QS})
            if draft_markdown is not None:
                if self._draft_contradicts_instruction(draft_markdown, state["instruction"]):
                    reject("Variation draft contradicts the recorded instruction")
                generated = generated.model_copy(update={"body_markdown": draft_markdown})
            self._persist_state(case, state["instruction"], resolved_scope, state["evidence"], generated)
            self._save_audit(
                case_id, actor_role, action, from_status=case.status, to_status=case.status,
                reason=reason.strip(), original={"scope": original_scope, "draft_markdown": original_draft},
                new={"scope": resolved_scope.model_dump(mode="json"), "draft_markdown": generated.body_markdown},
            )
            return self._detail(case_id)
        elif action == "APPROVE_TO_PM":
            if draft_markdown is not None or override_scope_label is not None or override_clause_ids is not None or override_boq_ids is not None:
                reject("Use OVERRIDE_AND_DRAFT to edit scope or draft")
            evidence = list(state["evidence"])
            requested_waivers = set(waive_evidence_ids or [])
            missing_ids = {item.evidence_id for item in evidence if item.status is EvidenceStatus.MISSING}
            if requested_waivers - missing_ids:
                reject(f"Cannot waive non-missing evidence: {sorted(requested_waivers - missing_ids)}")
            if requested_waivers:
                if not case.max_rounds_reached:
                    reject("Evidence may be waived only after maximum NEEDS_INFO rounds")
                if not reason or not reason.strip():
                    reject("A reason is required to waive evidence")
                evidence = [
                    item.model_copy(update={"status": EvidenceStatus.WAIVED, "waived_reason": reason.strip()})
                    if item.evidence_id in requested_waivers else item
                    for item in evidence
                ]
            still_missing = [
                item.evidence_id for item in evidence
                if item.status is EvidenceStatus.MISSING
                and not (state["instruction"].form.value == "verbal" and item.evidence_id == "written_instruction")
            ]
            if still_missing:
                reject(f"Unwaived evidence is missing: {still_missing}")
            if state["scope"].scope_label is not ScopeLabel.POSSIBLY_ADDITIONAL or state.get("draft") is None:
                reject("Only drafted possibly-additional cases can go to PM")
            if self._draft_contradicts_instruction(state["draft"].body_markdown, state["instruction"]):
                reject("Variation draft contradicts the recorded instruction")
            target = CaseStatus.PM_APPROVAL
        else:
            reject(f"Unsupported QS action: {action}")
        updated_case = case.model_copy(update={"status": target, "updated_at": self._now()})
        evidence = evidence if action == "APPROVE_TO_PM" else state["evidence"]
        self._persist_state(updated_case, state["instruction"], state["scope"], evidence, state.get("draft"))
        self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target, reason=reason)
        return self._detail(case_id)

    def pm_review_action(self, case_id: str, actor_role: UserRole, action: str, reason: str | None = None) -> dict:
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
        self._save_audit(case_id, actor_role, action, from_status=case.status, to_status=target, reason=reason)
        return self._detail(case_id)

    def get_export(self, case_id: str, format: str = "md", version: int | None = None):
        state = self._states[case_id]
        if state["case"].status not in {CaseStatus.SUBMITTED, CaseStatus.AWAITING_CLIENT, CaseStatus.CLOSED}:
            raise ValueError("Exports are available after submission")
        draft = state.get("draft")
        version = version or (draft.version if draft else None)
        artifact = self._exports.get((case_id, version), {}).get(format)
        if artifact is None and version is not None:
            target_draft = next(
                (item for item in self.repository.list_drafts(case_id) if item.version == version),
                draft if draft and draft.version == version else None,
            )
            if target_draft is not None:
                from app.export.variation_exporter import VariationExporter

                exporter = VariationExporter()
                self._exports[(case_id, version)] = {
                    "md": exporter.to_markdown(target_draft),
                    "pdf": exporter.to_pdf(target_draft),
                }
                artifact = self._exports[(case_id, version)].get(format)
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

    def check_reminders(self, project_id: str | None = None, simulated_days_offset: int = 0):
        from app.coordinator.reminders import check_reminders as evaluate_reminders

        return evaluate_reminders(
            self.repository, project_id=project_id, simulated_days_offset=simulated_days_offset,
        )
