"""Pydantic domain records with the constraints used by the data model."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import (
    CaseStatus,
    ClientOutcome,
    ClosureReason,
    EvidenceStatus,
    InputModality,
    InstructionForm,
    ScopeLabel,
    UserRole,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DomainModel(BaseModel):
    model_config = ConfigDict(use_enum_values=False, extra="forbid")


class Project(DomainModel):
    project_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    contract_filename: str = ""
    boq_filename: str = ""
    is_seed: bool = False
    created_at: datetime = Field(default_factory=_now)


class ContractClause(DomainModel):
    clause_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    title: str = ""
    text: str = Field(min_length=1)
    page_num: int | None = Field(default=None, ge=1)
    required_evidence_hints: list[str] = Field(default_factory=list)


class BOQItem(DomainModel):
    item_code: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    quantity: float = Field(ge=0)
    unit_rate: float = Field(ge=0)
    section: str = Field(min_length=1)


class CaseRecord(DomainModel):
    case_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    status: CaseStatus = CaseStatus.RECEIVED
    auto_round_count: int = Field(default=0, ge=0, le=3)
    max_rounds_reached: bool = False
    created_by_role: UserRole = UserRole.SITE_ENGINEER
    raw_input_text: str = ""
    transcript_text: str | None = None
    modality: InputModality = InputModality.TEXT
    attachment_paths: list[str] = Field(default_factory=list)
    needs_info_prompts: list[str] = Field(default_factory=list)
    ai_mode: str = "live"
    client_sent_at: datetime | None = None
    client_outcome: ClientOutcome | None = None
    closure_reason: ClosureReason | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class InstructionRecord(DomainModel):
    work: str = Field(min_length=1)
    requested_quantity: float | None = Field(default=None, ge=0)
    installed_quantity: float | None = Field(default=None, ge=0)
    boq_quantity: float | None = Field(default=None, ge=0)
    location: str = Field(min_length=1)
    deadline: str | None = None
    requester: str = Field(min_length=1)
    form: InstructionForm = InstructionForm.UNKNOWN
    field_confidences: dict[str, float] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)

    @field_validator("field_confidences")
    @classmethod
    def confidence_values_are_bounded(cls, value: dict[str, float]) -> dict[str, float]:
        if any(not 0 <= score <= 1 for score in value.values()):
            raise ValueError("field confidence scores must be between 0 and 1")
        return value


class ScopeAssessment(DomainModel):
    scope_label: ScopeLabel
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(min_length=1)
    conflict_detected: bool = False
    conflict_summary: str | None = None
    zero_match: bool = False
    cited_clause_ids: list[str] = Field(default_factory=list)
    cited_boq_ids: list[str] = Field(default_factory=list)


class EvidenceItem(DomainModel):
    evidence_id: str = Field(min_length=1)
    case_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    source: str = Field(min_length=1)
    status: EvidenceStatus
    detail: str = ""
    attachment_path: str | None = None
    waived_reason: str | None = None


class VariationDraft(DomainModel):
    draft_id: str = Field(min_length=1)
    case_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    title: str = Field(min_length=1)
    body_markdown: str = ""
    zero_boq_match_notice: bool = False
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = Field(min_length=1)
    created_by_role: UserRole = UserRole.SYSTEM
    created_at: datetime = Field(default_factory=_now)
    is_active: bool = True


class AgentMessage(DomainModel):
    message_id: str = Field(min_length=1)
    case_id: str = Field(min_length=1)
    round_num: int = Field(ge=0)
    sender: str = Field(min_length=1)
    recipient: str = Field(min_length=1)
    message_type: str = Field(min_length=1)
    payload_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_now)


class AuditEvent(DomainModel):
    event_id: str = Field(min_length=1)
    case_id: str = Field(min_length=1)
    actor_role: UserRole
    action: str = Field(min_length=1)
    from_status: CaseStatus | None = None
    to_status: CaseStatus | None = None
    original_value_json: dict[str, Any] | None = None
    new_value_json: dict[str, Any] | None = None
    reason: str | None = None
    blocked: bool = False
    created_at: datetime = Field(default_factory=_now)


class ReminderRecord(DomainModel):
    reminder_id: str = Field(min_length=1)
    case_id: str = Field(min_length=1)
    target_status: CaseStatus
    days_elapsed: int = Field(ge=0)
    message: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=_now)
