import pytest

from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import CaseStatus, EvidenceStatus, InputModality, InstructionForm, ScopeLabel, UserRole
from app.domain.models import AuditEvent, BOQItem, CaseRecord, ContractClause, EvidenceItem, InstructionRecord, Project, ScopeAssessment, VariationDraft
from app.domain.transitions import can_perform, can_transition
from app.coordinator.coordinator import CitationValidationError, CoordinatorService


def test_case_statuses_match_lifecycle_contract():
    assert {status.value for status in CaseStatus} == {"RECEIVED", "NEEDS_INFO", "UNDER_REVIEW", "PM_APPROVAL", "SUBMITTED", "AWAITING_CLIENT", "CLOSED"}


def test_received_case_allows_needs_info_transition():
    assert can_transition(CaseStatus.RECEIVED, CaseStatus.NEEDS_INFO)
    assert not can_transition(CaseStatus.RECEIVED, CaseStatus.SUBMITTED)


def test_qs_can_review_but_pm_cannot():
    assert can_perform("qs_review", UserRole.QS)
    assert not can_perform("qs_review", UserRole.PM)


def test_constrained_models():
    case = CaseRecord(case_id="CASE-1", project_id="P-1")
    assert case.auto_round_count == 0
    try:
        CaseRecord(case_id="CASE-2", project_id="P-1", auto_round_count=4)
    except ValueError:
        pass
    else:
        raise AssertionError("round count constraint not enforced")


def test_repository_crud_and_draft_versions():
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test"))
    repository.save_case(CaseRecord(case_id="CASE-1", project_id="P-1"))
    repository.save_draft(VariationDraft(draft_id="D-1", case_id="CASE-1", version=1, title="Draft", disclaimer="Decision support only"))
    repository.save_draft(VariationDraft(draft_id="D-2", case_id="CASE-1", version=2, title="Draft 2", disclaimer="Decision support only"))
    assert repository.get_project("P-1").name == "Test"
    assert repository.get_case("CASE-1").status == CaseStatus.RECEIVED
    assert [draft.version for draft in repository.list_drafts("CASE-1")] == [1, 2]


def _coordinator_setup(instruction=None, scope=None, evidence=None, scope_sequence=None):
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test project"))
    repository.save_clause(ContractClause(
        clause_id="Clause-1.1", project_id="P-1", title="Notice", text="Written notice is required.",
        required_evidence_hints=["written_instruction"],
    ))
    repository.save_boq_item(BOQItem(
        item_code="BOQ-1", project_id="P-1", description="Concrete kerb", unit="m", quantity=10,
        unit_rate=100, section="External works",
    ))
    instruction = instruction or InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
        boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
        field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester")},
    )
    scope = scope or ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
        rationale="Quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
    )
    evidence = evidence or [EvidenceItem(
        evidence_id=evidence_id, case_id="CASE-1", name=evidence_id, source="test", status=EvidenceStatus.PRESENT,
    ) for evidence_id in ("requester_identity", "installed_quantity", "photo", "written_instruction")]

    class InstructionStub:
        def __init__(self, record):
            self.record = record
            self.calls = 0

        def extract(self, text, modality):
            self.calls += 1
            return self.record

    class ScopeStub:
        def __init__(self):
            self.calls = 0

        def assess(self, project_id, case_id, current_instruction):
            if scope_sequence:
                selected_scope = scope_sequence[min(self.calls, len(scope_sequence) - 1)]
                self.calls += 1
            else:
                selected_scope = scope
            return selected_scope, [item.model_copy(update={"case_id": case_id}) for item in evidence]

    instruction_agent = InstructionStub(instruction)
    service = CoordinatorService(
        repository=repository,
        instruction_agent=instruction_agent,
        scope_agent=ScopeStub(),
    )
    return service, repository, instruction_agent


def test_coordinator_escalates_after_three_needs_info_rounds():
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=None, installed_quantity=None,
        boq_quantity=None, location="Zone A", requester="Unknown", form=InstructionForm.WRITTEN,
        field_confidences={"work": 0.95, "location": 0.95, "requester": 0.2},
        missing_fields=["requester", "installed_quantity"],
    )
    scope = ScopeAssessment(
        scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4,
        rationale="Required information is missing.",
    )
    service, _, _ = _coordinator_setup(instruction, scope)
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")

    for _ in range(3):
        result = service.submit_needs_info(result["case"].case_id, UserRole.SITE_ENGINEER, {})

    assert result["case"].status is CaseStatus.UNDER_REVIEW
    assert result["case"].auto_round_count == 3
    assert result["case"].max_rounds_reached is True


def test_qs_send_back_does_not_count_or_reset_automatic_round_counter():
    needs_info_scope = ScopeAssessment(
        scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4, rationale="Need more details.",
    )
    ready_scope = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
        rationale="Quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
    )
    service, _, _ = _coordinator_setup(scope_sequence=[needs_info_scope, needs_info_scope, ready_scope, ready_scope])
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")
    case_id = result["case"].case_id

    result = service.submit_needs_info(case_id, UserRole.SITE_ENGINEER, {})
    assert result["case"].auto_round_count == 1
    result = service.submit_needs_info(case_id, UserRole.SITE_ENGINEER, {})
    assert result["case"].auto_round_count == 2
    assert result["case"].status is CaseStatus.UNDER_REVIEW

    result = service.qs_review_action(case_id, UserRole.QS, "RETURN_TO_ENGINEER")
    assert result["case"].status is CaseStatus.NEEDS_INFO
    assert result["case"].auto_round_count == 2

    result = service.submit_needs_info(case_id, UserRole.SITE_ENGINEER, {"requester": "Ahmed"})
    assert result["case"].auto_round_count == 2


@pytest.mark.parametrize(
    ("clause_ids", "boq_ids"),
    [(["Clause-hallucinated"], []), ([], ["BOQ-hallucinated"])],
)
def test_coordinator_blocks_hallucinated_citations(clause_ids, boq_ids):
    scope = ScopeAssessment(
        scope_label=ScopeLabel.AMBIGUOUS, confidence=0.9, rationale="Invalid citation.",
        cited_clause_ids=clause_ids, cited_boq_ids=boq_ids,
    )
    service, _, _ = _coordinator_setup(scope=scope)

    with pytest.raises(CitationValidationError):
        service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")


def test_coordinator_blocks_role_gate_violation_and_audits_it():
    service, repository, _ = _coordinator_setup()

    with pytest.raises(PermissionError):
        service.submit_instruction("P-1", UserRole.PM, InputModality.TEXT, raw_text="kerb work")

    audit = repository.connection.execute("SELECT payload FROM audit_events").fetchone()
    assert audit is not None
    assert AuditEvent.model_validate_json(audit["payload"]).blocked is True


def test_low_confidence_critical_field_routes_to_needs_info_but_deadline_does_not():
    critical = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
        boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
        field_confidences={"work": 0.6, "requested_quantity": 0.95, "installed_quantity": 0.95, "boq_quantity": 0.95, "location": 0.95, "requester": 0.95},
    )
    service, _, _ = _coordinator_setup(instruction=critical)
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")
    assert result["case"].status is CaseStatus.NEEDS_INFO

    deadline_only = critical.model_copy(update={
        "field_confidences": {"work": 0.95, "requested_quantity": 0.95, "installed_quantity": 0.95, "boq_quantity": 0.95, "location": 0.95, "requester": 0.95, "deadline": 0.2},
        "deadline": "tomorrow",
    })
    service, _, _ = _coordinator_setup(instruction=deadline_only)
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")
    assert result["case"].status is CaseStatus.UNDER_REVIEW


def test_coordinator_preserves_ambiguous_conflict_with_both_passages_cited():
    from unittest.mock import Mock

    from app.agents.scope_agent import ScopeAgent

    service, repository, instruction_agent = _coordinator_setup()
    repository.save_clause(ContractClause(
        clause_id="Clause-1.1", project_id="P-1", title="Contract quantity",
        text="Contract quantity for concrete kerb is 20 m.",
        required_evidence_hints=["written_instruction"],
    ))
    scope_llm = Mock()
    scope_llm.generate_structured.return_value = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE, confidence=0.9, rationale="Initial model assessment.",
    )
    service.scope_agent = ScopeAgent(scope_llm, repository)

    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")

    assert result["scope"].scope_label is ScopeLabel.AMBIGUOUS
    assert result["scope"].cited_clause_ids == ["Clause-1.1"]
    assert result["scope"].cited_boq_ids == ["BOQ-1"]
    assert result["scope"].conflict_detected is True


def test_structured_needs_info_update_skips_instruction_extraction():
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=None,
        boq_quantity=10, location="Zone A", requester="Unknown", form=InstructionForm.WRITTEN,
        field_confidences={"work": 0.95, "requested_quantity": 0.95, "boq_quantity": 0.95, "location": 0.95, "requester": 0.2},
        missing_fields=["requester", "installed_quantity"],
    )
    service, _, instruction_agent = _coordinator_setup(instruction=instruction, scope=ScopeAssessment(
        scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4, rationale="Missing details.",
    ))
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")
    service.scope_agent = type("ReadyScope", (), {
        "assess": lambda self, project_id, case_id, updated: (
            ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
                rationale="Structured details complete the assessment.", cited_boq_ids=["BOQ-1"],
            ),
            [EvidenceItem(evidence_id=evidence_id, case_id=case_id, name=evidence_id, source="test", status=EvidenceStatus.PRESENT)
             for evidence_id in ("requester_identity", "installed_quantity", "photo", "written_instruction")],
        )
    })()
    updated = service.submit_needs_info(
        result["case"].case_id, UserRole.SITE_ENGINEER,
        {"requester": "Ahmed", "installed_quantity": 20},
    )

    assert updated["instruction"].requester == "Ahmed"
    assert updated["instruction"].installed_quantity == 20
    assert updated["case"].status is CaseStatus.UNDER_REVIEW
    assert instruction_agent.calls == 1


def test_us1_verbal_missing_written_instruction_routes_to_under_review_with_draft_and_warning():
    instruction = InstructionRecord(
        work="Install extra sockets", requested_quantity=15, installed_quantity=15,
        boq_quantity=10, location="Floor 3", requester="Eng. Tarek", form=InstructionForm.VERBAL,
        field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
    )
    evidence = [
        EvidenceItem(
            evidence_id=evidence_id, case_id="CASE-1", name=evidence_id, source="test",
            status=EvidenceStatus.MISSING if evidence_id == "written_instruction" else EvidenceStatus.PRESENT,
        )
        for evidence_id in ("requester_identity", "installed_quantity", "photo", "written_instruction")
    ]
    service, _, _ = _coordinator_setup(instruction=instruction, evidence=evidence)

    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="verbal extra sockets")

    assert result["case"].status is CaseStatus.UNDER_REVIEW
    assert result["draft"] is not None
    assert any("written instruction" in warning.lower() for warning in result["draft"].warnings)


def test_us1_low_scope_confidence_with_complete_evidence_escalates_directly_to_under_review():
    low_conf_scope = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.55,
        rationale="Uncertain scope classification despite complete site facts.",
        cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
    )
    service, _, _ = _coordinator_setup(scope=low_conf_scope)

    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")

    assert result["case"].status is CaseStatus.UNDER_REVIEW
    assert result["case"].auto_round_count == 0


def test_us3_qs_confirm_within_scope_and_reject_close():
    within_scope = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE, confidence=0.95, rationale="Covered by the BOQ.",
        cited_boq_ids=["BOQ-1"],
    )
    service, repository, _ = _coordinator_setup(scope=within_scope)
    case_id = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")["case"].case_id
    closed = service.qs_review_action(case_id, UserRole.QS, "CONFIRM_WITHIN_SCOPE_CLOSE")
    assert closed["case"].status is CaseStatus.CLOSED
    assert closed["case"].closure_reason.value == "CONFIRMED_WITHIN_SCOPE"

    service, _, _ = _coordinator_setup()
    case_id = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")["case"].case_id
    closed = service.qs_review_action(case_id, UserRole.QS, "REJECT_CLOSE", reason="No variation warranted")
    assert closed["case"].status is CaseStatus.CLOSED
    assert closed["case"].closure_reason.value == "QS_REJECTED"


def test_us3_qs_override_preserves_original_values_and_zero_boq_notice():
    initial_scope = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE, confidence=0.9, rationale="Initial assessment: within scope.",
        cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
    )
    service, repository, _ = _coordinator_setup(scope=initial_scope)
    case_id = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")["case"].case_id
    result = service.qs_review_action(
        case_id, UserRole.QS, "OVERRIDE_AND_DRAFT",
        override_scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
        override_clause_ids=["Clause-1.1"], override_boq_ids=[],
        reason="QS review confirms additional work; no BOQ match exists.",
    )
    assert result["scope"].scope_label is ScopeLabel.POSSIBLY_ADDITIONAL
    assert result["scope"].zero_match is True
    assert result["draft"].zero_boq_match_notice is True
    assert "No matching BOQ item was found" in result["draft"].body_markdown
    audit = repository.connection.execute("SELECT payload FROM audit_events ORDER BY rowid DESC LIMIT 1").fetchone()
    event = AuditEvent.model_validate_json(audit["payload"])
    assert event.original_value_json["scope"]["scope_label"] == ScopeLabel.WITHIN_SCOPE.value
    assert event.new_value_json["scope"]["scope_label"] == ScopeLabel.POSSIBLY_ADDITIONAL.value
    assert event.reason == "QS review confirms additional work; no BOQ match exists."


def test_us3_qs_blocks_contradictory_draft_and_protected_edits_with_audit():
    service, repository, _ = _coordinator_setup()
    case_id = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")["case"].case_id
    bad_markdown = "# Variation\nWork: Install a different item"
    with pytest.raises(ValueError, match="contradicts"):
        service.qs_review_action(
            case_id, UserRole.QS, "OVERRIDE_AND_DRAFT", draft_markdown=bad_markdown,
            reason="Correcting the draft.",
        )
    with pytest.raises(PermissionError, match="cannot edit raw inputs"):
        service.qs_review_action(case_id, UserRole.QS, "APPROVE_TO_PM", raw_input_text="tampered")
    rows = repository.connection.execute("SELECT payload FROM audit_events ORDER BY rowid DESC LIMIT 2").fetchall()
    assert all(AuditEvent.model_validate_json(row["payload"]).blocked for row in rows)


def test_us3_qs_waives_missing_evidence_only_after_max_rounds_with_reason():
    evidence = [EvidenceItem(
        evidence_id=evidence_id, case_id="CASE-1", name=evidence_id, source="test",
        status=EvidenceStatus.MISSING if evidence_id == "photo" else EvidenceStatus.PRESENT,
    ) for evidence_id in ("requester_identity", "installed_quantity", "photo", "written_instruction")]
    service, _, _ = _coordinator_setup(evidence=evidence)
    result = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")
    case_id = result["case"].case_id
    for _ in range(3):
        result = service.submit_needs_info(case_id, UserRole.SITE_ENGINEER, {})
    assert result["case"].max_rounds_reached
    with pytest.raises(ValueError, match="required to waive"):
        service.qs_review_action(case_id, UserRole.QS, "APPROVE_TO_PM", waive_evidence_ids=["photo"])
    approved = service.qs_review_action(
        case_id, UserRole.QS, "APPROVE_TO_PM", waive_evidence_ids=["photo"], reason="Photo unavailable after three requests.",
    )
    assert approved["case"].status is CaseStatus.PM_APPROVAL
    photo = next(item for item in approved["evidence"] if item.evidence_id == "photo")
    assert photo.status is EvidenceStatus.WAIVED
    assert photo.waived_reason == "Photo unavailable after three requests."


def test_us2_modalities_voice_photo_caption_and_site_report(tmp_path):
    from pathlib import Path

    seen_texts = []

    class RecordingInstruction:
        def extract(self, text, modality):
            seen_texts.append((modality, text))
            return InstructionRecord(
                work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
                boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
                field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
            )

    class StubTranscriber:
        def transcribe_with_metadata(self, audio_bytes, filename):
            assert audio_bytes == b"RIFF-audio"
            assert filename == "voice.wav"
            return {"transcript": "raw voice note", "detected_language": "ar"}

    evidence_missing_photo = [
        EvidenceItem(
            evidence_id=eid, case_id="CASE-1", name=eid, source="test",
            status=EvidenceStatus.MISSING if eid == "photo" else EvidenceStatus.PRESENT,
        )
        for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
    ]
    service, repository, _ = _coordinator_setup(evidence=evidence_missing_photo)
    service.instruction_agent = RecordingInstruction()
    service.transcriber = StubTranscriber()
    service.evidence_dir = tmp_path / "evidence"

    # 1. VOICE: transcribe first without running extraction, then submit edited transcript
    transcript_result = service.transcribe_voice(b"RIFF-audio", "voice.wav")
    assert transcript_result == {"transcript": "raw voice note", "detected_language": "ar"}
    assert seen_texts == []

    voice_case = service.submit_instruction(
        "P-1", UserRole.SITE_ENGINEER, InputModality.VOICE,
        transcript_text="edited voice transcript",
    )
    assert voice_case["case"].transcript_text == "edited voice transcript"
    assert seen_texts[-1] == (InputModality.VOICE, "edited voice transcript")

    # Reject empty or unsupported audio
    with pytest.raises(ValueError, match="empty"):
        service.transcribe_voice(b"", "empty.wav")
    with pytest.raises(ValueError, match="Unsupported"):
        service.transcribe_voice(b"data", "clip.exe")

    # 2. PHOTO_CAPTION: stores photo evidence, marks photo PRESENT, extracts caption only
    photo_case = service.submit_instruction(
        "P-1", UserRole.SITE_ENGINEER, InputModality.PHOTO_CAPTION,
        raw_text="Caption only text for kerb",
        photo_bytes=b"\x89PNG\r\n\x1a\nfake-image",
        photo_filename="site.png",
    )
    assert seen_texts[-1] == (InputModality.PHOTO_CAPTION, "Caption only text for kerb")
    assert len(photo_case["case"].attachment_paths) == 1
    saved_photo = Path(photo_case["case"].attachment_paths[0])
    assert saved_photo.is_file()
    photo_evidence = next(item for item in photo_case["evidence"] if item.evidence_id == "photo")
    assert photo_evidence.status is EvidenceStatus.PRESENT
    assert photo_evidence.attachment_path == str(saved_photo)
    assert photo_case["case"].status is CaseStatus.UNDER_REVIEW

    # Invalid photo upload must fail cleanly without creating a case
    cases_before = repository.count("cases")
    with pytest.raises(ValueError, match="Unsupported"):
        service.submit_instruction(
            "P-1", UserRole.SITE_ENGINEER, InputModality.PHOTO_CAPTION,
            raw_text="caption", photo_bytes=b"abc", photo_filename="bad.exe",
        )
    assert repository.count("cases") == cases_before

    # 3. SITE_REPORT: extracts report text via report_parser and rejects corrupted reports cleanly
    report_case = service.submit_instruction(
        "P-1", UserRole.SITE_ENGINEER, InputModality.SITE_REPORT,
        report_bytes=b"Daily report: install 20m kerb in Zone A",
        report_filename="daily.txt",
    )
    assert seen_texts[-1] == (InputModality.SITE_REPORT, "Daily report: install 20m kerb in Zone A")
    assert len(report_case["case"].attachment_paths) == 1

    cases_before = repository.count("cases")
    with pytest.raises(ValueError, match="Invalid or corrupted PDF"):
        service.submit_instruction(
            "P-1", UserRole.SITE_ENGINEER, InputModality.SITE_REPORT,
            report_bytes=b"corrupt", report_filename="broken.pdf",
        )
    assert repository.count("cases") == cases_before

    # 4. NEEDS_INFO photo upload marks photo PRESENT and resolves case to UNDER_REVIEW
    assert voice_case["case"].status is CaseStatus.NEEDS_INFO
    resolved = service.submit_needs_info(
        voice_case["case"].case_id, UserRole.SITE_ENGINEER, {},
        photo_bytes=b"\xff\xd8\xff\xe0jpeg-bytes", photo_filename="proof.jpg",
    )
    assert resolved["case"].status is CaseStatus.UNDER_REVIEW
    resolved_photo = next(item for item in resolved["evidence"] if item.evidence_id == "photo")
    assert resolved_photo.status is EvidenceStatus.PRESENT
    assert resolved_photo.attachment_path is not None


def test_us5_pm_client_gates_return_exports_and_outcomes():
    from app.domain.enums import ClientOutcome, ClosureReason

    def _case_in_pm_approval():
        service, repository, _ = _coordinator_setup()
        case_id = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="kerb work")["case"].case_id
        service.qs_review_action(case_id, UserRole.QS, "APPROVE_TO_PM")
        return service, repository, case_id

    # PM gate enforcement & RETURN_TO_QS with reason
    service, _, case_id = _case_in_pm_approval()
    with pytest.raises(PermissionError):
        service.pm_review_action(case_id, UserRole.QS, "APPROVE_AND_SUBMIT")
    returned = service.pm_review_action(case_id, UserRole.PM, "RETURN_TO_QS", reason="Clarify clause reference")
    assert returned["case"].status is CaseStatus.UNDER_REVIEW

    # Re-approve to PM -> APPROVE_AND_SUBMIT -> exports + Mark Sent + Client Accepted
    service.qs_review_action(case_id, UserRole.QS, "APPROVE_TO_PM")
    submitted = service.pm_review_action(case_id, UserRole.PM, "APPROVE_AND_SUBMIT")
    assert submitted["case"].status is CaseStatus.SUBMITTED
    assert submitted["case"].client_sent_at is None
    assert service.get_export(case_id, "md").startswith("# Variation Request")
    assert service.get_export(case_id, "pdf").startswith(b"%PDF-")

    with pytest.raises(PermissionError):
        service.mark_sent_to_client(case_id, UserRole.SITE_ENGINEER)
    sent = service.mark_sent_to_client(case_id, UserRole.PM)
    assert sent["case"].status is CaseStatus.AWAITING_CLIENT
    assert sent["case"].client_sent_at is not None

    with pytest.raises(PermissionError):
        service.record_client_response(case_id, UserRole.SITE_ENGINEER, ClientOutcome.ACCEPTED)
    accepted = service.record_client_response(case_id, UserRole.QS, ClientOutcome.ACCEPTED)
    assert accepted["case"].status is CaseStatus.CLOSED
    assert accepted["case"].closure_reason is ClosureReason.CLIENT_ACCEPTED

    # Client Rejected and Client Revised (Close vs Reopen preserving v1 alongside v2)
    for outcome, expected_reason in (
        (ClientOutcome.REJECTED, ClosureReason.CLIENT_REJECTED),
        (ClientOutcome.REVISED, ClosureReason.CLIENT_REVISED_CLOSED),
    ):
        svc, _, cid = _case_in_pm_approval()
        svc.pm_review_action(cid, UserRole.PM, "APPROVE_AND_SUBMIT")
        svc.mark_sent_to_client(cid, UserRole.QS)
        closed = svc.record_client_response(cid, UserRole.PM, outcome, reopen_for_revision=False)
        assert closed["case"].status is CaseStatus.CLOSED
        assert closed["case"].closure_reason is expected_reason

    svc_reopen, _, cid_reopen = _case_in_pm_approval()
    svc_reopen.pm_review_action(cid_reopen, UserRole.PM, "APPROVE_AND_SUBMIT")
    svc_reopen.mark_sent_to_client(cid_reopen, UserRole.PM)
    reopened = svc_reopen.record_client_response(
        cid_reopen, UserRole.PM, ClientOutcome.REVISED, reopen_for_revision=True, notes="Client asked for updated qty",
    )
    assert reopened["case"].status is CaseStatus.UNDER_REVIEW
    assert [draft.version for draft in reopened["drafts"]] == [1, 2]


def test_reminders_reflex_fires_for_needs_info_and_sent_client_only_and_deduplicates():
    from app.coordinator.reminders import check_reminders

    needs_info_scope = ScopeAssessment(
        scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4, rationale="Missing facts.",
    )
    service_ni, repository, _ = _coordinator_setup(scope=needs_info_scope)
    ni_case = service_ni.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="need info")["case"]

    # Reuse the same repository for SUBMITTED (unsent) and AWAITING_CLIENT (sent) cases
    ready_service, _, _ = _coordinator_setup()
    ready_service.repository = repository
    submitted_id = ready_service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="submitted unsent")["case"].case_id
    ready_service.qs_review_action(submitted_id, UserRole.QS, "APPROVE_TO_PM")
    ready_service.pm_review_action(submitted_id, UserRole.PM, "APPROVE_AND_SUBMIT")

    sent_id = ready_service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="sent to client")["case"].case_id
    ready_service.qs_review_action(sent_id, UserRole.QS, "APPROVE_TO_PM")
    ready_service.pm_review_action(sent_id, UserRole.PM, "APPROVE_AND_SUBMIT")
    ready_service.mark_sent_to_client(sent_id, UserRole.PM)

    # At +0 days, no reminders should fire
    assert check_reminders(repository, simulated_days_offset=0) == []

    # At +6 days, NEEDS_INFO and AWAITING_CLIENT fire; SUBMITTED (unsent) must NOT fire
    fired = check_reminders(repository, simulated_days_offset=6)
    assert {(r.case_id, r.target_status) for r in fired} == {
        (ni_case.case_id, CaseStatus.NEEDS_INFO),
        (sent_id, CaseStatus.AWAITING_CLIENT),
    }
    assert all(r.days_elapsed >= 6 for r in fired)

    # Re-running must deduplicate (0 new reminders) and audit events must be logged
    assert check_reminders(repository, simulated_days_offset=7) == []
    reminder_audits = [
        AuditEvent.model_validate_json(row["payload"])
        for row in repository.connection.execute("SELECT payload FROM audit_events").fetchall()
        if AuditEvent.model_validate_json(row["payload"]).action == "reminder_triggered"
    ]
    assert len(reminder_audits) == 2
    assert len(repository.list_reminders("P-1")) == 2


def test_critical_fields_include_form_and_allow_missing_boq_quantity():
    assert set(CoordinatorService.CRITICAL_FIELDS) == {
        "work", "requested_quantity", "installed_quantity", "location", "requester", "form",
    }
    no_boq = InstructionRecord(
        work="Custom unlisted fixture", requested_quantity=5, installed_quantity=5,
        boq_quantity=None, location="Lobby", requester="Eng. A", form=InstructionForm.WRITTEN,
        field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "location", "requester", "form")},
    )
    service, _, _ = _coordinator_setup(instruction=no_boq)
    assert service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="custom")["case"].status is CaseStatus.UNDER_REVIEW

    unknown_form = no_boq.model_copy(update={"form": InstructionForm.UNKNOWN})
    service_unknown, _, _ = _coordinator_setup(instruction=unknown_form)
    assert service_unknown.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="custom")["case"].status is CaseStatus.NEEDS_INFO


def test_needs_info_prompts_never_include_boq_quantity_or_deadline():
    instruction = InstructionRecord(
        work="Pour concrete blinding",
        requested_quantity=45,
        installed_quantity=None,
        boq_quantity=None,
        location="Basement",
        deadline=None,
        requester="Eng. Karim",
        form=InstructionForm.WRITTEN,
        field_confidences={
            "work": 0.95,
            "requested_quantity": 0.95,
            "installed_quantity": 0.0,
            "boq_quantity": 0.0,
            "location": 0.95,
            "deadline": 0.0,
            "requester": 0.95,
            "form": 0.95,
        },
        missing_fields=["installed_quantity", "boq_quantity", "deadline"],
    )
    evidence = [
        EvidenceItem(evidence_id="requester_identity", case_id="C", name="Requester identity", source="instruction", status=EvidenceStatus.PRESENT),
        EvidenceItem(evidence_id="installed_quantity", case_id="C", name="Installed quantity", source="instruction", status=EvidenceStatus.MISSING),
        EvidenceItem(evidence_id="photo", case_id="C", name="Site photo", source="case intake", status=EvidenceStatus.MISSING),
        EvidenceItem(evidence_id="written_instruction", case_id="C", name="Written instruction", source="contract", status=EvidenceStatus.PRESENT),
        EvidenceItem(evidence_id="inspection_record", case_id="C", name="Inspection record", source="Clause-2.1", status=EvidenceStatus.MISSING),
    ]
    service, _, _ = _coordinator_setup(instruction=instruction, evidence=evidence)
    res = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="Pour 45 m3 blinding")
    prompts = res["case"].needs_info_prompts
    assert res["case"].status is CaseStatus.NEEDS_INFO
    assert "boq_quantity" not in prompts
    assert "deadline" not in prompts
    assert {"installed_quantity", "photo", "inspection_record"} <= set(prompts)


def test_needs_info_evidence_confirmations_and_uploads_exit_needs_info_in_round_one(tmp_path):
    instruction = InstructionRecord(
        work="Add extra sockets",
        requested_quantity=25,
        installed_quantity=25,
        boq_quantity=None,
        location="Floor 2",
        deadline=None,
        requester="Eng. Tarek",
        form=InstructionForm.WRITTEN,
        field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "location", "requester", "form")},
        missing_fields=["boq_quantity", "deadline"],
    )
    evidence = [
        EvidenceItem(evidence_id="requester_identity", case_id="C", name="Requester identity", source="instruction", status=EvidenceStatus.PRESENT),
        EvidenceItem(evidence_id="installed_quantity", case_id="C", name="Installed quantity", source="instruction", status=EvidenceStatus.PRESENT),
        EvidenceItem(evidence_id="photo", case_id="C", name="Site photo", source="case intake", status=EvidenceStatus.MISSING),
        EvidenceItem(evidence_id="written_instruction", case_id="C", name="Written instruction", source="contract", status=EvidenceStatus.MISSING),
        EvidenceItem(evidence_id="inspection_record", case_id="C", name="Inspection record", source="Clause-10.1", status=EvidenceStatus.MISSING),
    ]
    service, _, _ = _coordinator_setup(instruction=instruction, evidence=evidence)
    service.evidence_dir = tmp_path
    created = service.submit_instruction("P-1", UserRole.SITE_ENGINEER, InputModality.TEXT, raw_text="Add 25 sockets")
    case_id = created["case"].case_id
    assert created["case"].status is CaseStatus.NEEDS_INFO
    assert {"photo", "written_instruction", "inspection_record"} <= set(created["case"].needs_info_prompts)

    updated = service.submit_needs_info(
        case_id,
        UserRole.SITE_ENGINEER,
        structured_updates={},
        photo_bytes=b"fake-jpg-bytes",
        photo_filename="site.jpg",
        evidence_confirmations={"written_instruction": "Email confirmation #104"},
        evidence_files={"inspection_record": (b"%PDF-1.4\ninspection", "inspection.pdf")},
    )
    assert updated["case"].status is CaseStatus.UNDER_REVIEW
    assert updated["case"].auto_round_count == 1
    assert updated["case"].max_rounds_reached is False
    ev_by_id = {item.evidence_id: item for item in updated["evidence"]}
    assert ev_by_id["photo"].status is EvidenceStatus.PRESENT
    assert ev_by_id["written_instruction"].status is EvidenceStatus.PRESENT
    assert "Email confirmation #104" in (ev_by_id["written_instruction"].attachment_path or "")
    assert ev_by_id["inspection_record"].status is EvidenceStatus.PRESENT
    inspection_path = ev_by_id["inspection_record"].attachment_path
    assert inspection_path is not None
    from pathlib import Path
    assert Path(inspection_path).name == "inspection.pdf"
    assert Path(inspection_path).parent.name == "inspection_record"
    assert Path(inspection_path).exists()
