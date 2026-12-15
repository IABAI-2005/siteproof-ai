"""UI payload formatting, helper, and Streamlit AppTest smoke tests."""

from __future__ import annotations

from ui.components.case_timeline import (
    collect_case_warnings,
    format_audit_timeline,
    format_evidence_rows,
    format_override_diff,
)


def test_timeline_component_formats_evidence_warnings_override_diff_and_messages():
    case_detail = {
        "case": {
            "case_id": "CASE-100",
            "status": "UNDER_REVIEW",
            "auto_round_count": 3,
            "max_rounds_reached": True,
            "needs_info_prompts": [],
        },
        "scope": {
            "scope_label": "Possibly additional",
            "conflict_detected": True,
            "conflict_summary": "Contract 20 m vs BOQ 10 m.",
            "zero_match": True,
            "cited_clause_ids": ["Clause-1.1"],
            "cited_boq_ids": [],
        },
        "evidence": [
            {"evidence_id": "written_instruction", "name": "Written instruction", "source": "contract", "status": "missing"},
            {"evidence_id": "photo", "name": "Site photo", "source": "case intake", "status": "waived", "waived_reason": "Unavailable after 3 rounds"},
        ],
        "draft": {
            "version": 2,
            "warnings": ["Missing written instruction; verbal instruction warning recorded."],
            "zero_boq_match_notice": True,
            "body_markdown": "# Header\nVariation Request",
        },
        "drafts": [
            {"version": 1, "body_markdown": "v1"},
            {"version": 2, "body_markdown": "v2"},
        ],
        "audit_events": [
            {
                "action": "OVERRIDE_AND_DRAFT",
                "actor_role": "QS",
                "from_status": "UNDER_REVIEW",
                "to_status": "UNDER_REVIEW",
                "reason": "QS confirmed additional work",
                "blocked": False,
                "original_value_json": {"scope": {"scope_label": "Ambiguous"}},
                "new_value_json": {"scope": {"scope_label": "Possibly additional"}},
            }
        ],
        "messages": [
            {"round_num": 0, "sender": "Coordinator", "recipient": "CaseState", "message_type": "instruction_assessed", "payload_json": {"scope_label": "Ambiguous"}},
        ],
    }

    evidence_rows = format_evidence_rows(case_detail["evidence"])
    assert len(evidence_rows) == 2
    assert evidence_rows[1]["detail"] == "Waived: Unavailable after 3 rounds"

    warnings = collect_case_warnings(case_detail)
    assert any("written instruction" in warning.lower() for warning in warnings)
    assert any("max" in warning.lower() for warning in warnings)
    assert any("conflict" in warning.lower() for warning in warnings)

    diff = format_override_diff(case_detail["audit_events"][0])
    assert diff is not None
    assert diff["original_scope"] == "Ambiguous"
    assert diff["new_scope"] == "Possibly additional"
    assert diff["reason"] == "QS confirmed additional work"

    timeline = format_audit_timeline(case_detail["audit_events"])
    assert len(timeline) == 1
    assert timeline[0]["override_diff"] == diff


def test_engineer_view_payload_builders_and_read_only_stage_guard():
    from ui.views.engineer_view import (
        build_intake_request,
        build_needs_info_request,
        engineer_can_respond,
    )

    text_payload = build_intake_request("seed-project-01", "TEXT", raw_text="Add 10 outlets")
    assert text_payload["actor_role"] == "SITE_ENGINEER"
    assert text_payload["modality"] == "TEXT"
    assert text_payload["raw_text"] == "Add 10 outlets"

    voice_payload = build_intake_request("seed-project-01", "VOICE", transcript_text="Edited transcript")
    assert voice_payload["modality"] == "VOICE"
    assert voice_payload["transcript_text"] == "Edited transcript"

    ni_payload = build_needs_info_request(
        requester="Eng. Tarek", installed_quantity="12", additional_text="",
    )
    assert ni_payload == {
        "actor_role": "SITE_ENGINEER",
        "structured_updates": {"requester": "Eng. Tarek", "installed_quantity": 12.0},
        "additional_text": None,
    }

    assert engineer_can_respond({"status": "NEEDS_INFO"}) is True
    for locked_status in ("UNDER_REVIEW", "PM_APPROVAL", "SUBMITTED", "AWAITING_CLIENT", "CLOSED"):
        assert engineer_can_respond({"status": locked_status}) is False


def test_qs_view_queue_filtering_override_and_waiver_payloads():
    from ui.views.qs_view import (
        build_qs_override_payload,
        build_qs_approve_payload,
        filter_qs_queue,
        waivable_evidence_ids,
    )

    cases = [
        {"case": {"case_id": "C-1", "status": "UNDER_REVIEW", "max_rounds_reached": True}},
        {"case": {"case_id": "C-2", "status": "NEEDS_INFO", "max_rounds_reached": False}},
        {"case": {"case_id": "C-3", "status": "AWAITING_CLIENT", "max_rounds_reached": False}},
    ]
    assert [c["case"]["case_id"] for c in filter_qs_queue(cases)] == ["C-1"]

    override = build_qs_override_payload(
        scope_label="Possibly additional",
        clause_ids_csv="Clause-1.1, Clause-2.1",
        boq_ids_csv="",
        draft_markdown=None,
        reason="Confirmed additional scope with no BOQ match.",
    )
    assert override["actor_role"] == "QS"
    assert override["action"] == "OVERRIDE_AND_DRAFT"
    assert override["override_clause_ids"] == ["Clause-1.1", "Clause-2.1"]
    assert override["override_boq_ids"] == []
    assert override["reason"] == "Confirmed additional scope with no BOQ match."

    evidence = [
        {"evidence_id": "photo", "status": "missing"},
        {"evidence_id": "requester_identity", "status": "present"},
    ]
    assert waivable_evidence_ids({"max_rounds_reached": False}, evidence) == []
    assert waivable_evidence_ids({"max_rounds_reached": True}, evidence) == ["photo"]

    approve = build_qs_approve_payload(waive_evidence_ids=["photo"], reason="Photo unavailable after 3 rounds")
    assert approve == {
        "actor_role": "QS",
        "action": "APPROVE_TO_PM",
        "waive_evidence_ids": ["photo"],
        "reason": "Photo unavailable after 3 rounds",
    }


def test_pm_view_queue_filtering_and_action_payloads():
    from ui.views.pm_view import (
        build_client_response_payload,
        build_pm_action_payload,
        can_download_exports,
        filter_pm_queue,
    )

    cases = [
        {"case": {"case_id": "C-1", "status": "PM_APPROVAL"}},
        {"case": {"case_id": "C-2", "status": "UNDER_REVIEW"}},
        {"case": {"case_id": "C-3", "status": "SUBMITTED"}},
    ]
    assert [c["case"]["case_id"] for c in filter_pm_queue(cases)] == ["C-1"]
    assert can_download_exports({"status": "PM_APPROVAL"}) is False
    assert can_download_exports({"status": "SUBMITTED"}) is True
    assert can_download_exports({"status": "AWAITING_CLIENT"}) is True

    assert build_pm_action_payload("APPROVE_AND_SUBMIT") == {"actor_role": "PM", "action": "APPROVE_AND_SUBMIT"}
    assert build_client_response_payload("Revised", reopen_for_revision=True, notes="Revise qty") == {
        "actor_role": "PM",
        "outcome": "Revised",
        "reopen_for_revision": True,
        "notes": "Revise qty",
    }


def test_streamlit_shell_helpers_and_api_client_adapter(tmp_path):
    from fastapi.testclient import TestClient
    from app.api.main import create_app
    from app.db.database import connect
    from app.db.repository import Repository
    from ui.streamlit_app import SiteProofAPIClient, build_column_mapping_json

    mapping_str = build_column_mapping_json(
        item_code="code", description="desc", unit="unit",
        quantity="qty", unit_rate="rate", section="loc",
    )
    import json
    assert json.loads(mapping_str) == {
        "item_code": "code",
        "description": "desc",
        "unit": "unit",
        "quantity": "qty",
        "unit_rate": "rate",
        "section": "loc",
    }

    repository = Repository(connect(tmp_path / "ui_shell.db"))
    try:
        app = create_app(repository=repository, seed_on_startup=True, chroma_path=str(tmp_path / "chroma"))
        with TestClient(app) as client:
            api = SiteProofAPIClient(http_client=client)
            projects = api.list_projects()
            assert [p["project_id"] for p in projects] == ["seed-project-01"]
            assert api.list_reminders("seed-project-01") == []
    finally:
        repository.connection.close()


def _run_app_for_test():
    from fastapi.testclient import TestClient
    from app.api.main import create_app, ensure_seed_project
    from app.coordinator.coordinator import CoordinatorService
    from app.db.database import connect
    from app.db.repository import Repository
    from app.domain.enums import EvidenceStatus, InstructionForm, ScopeLabel
    from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment
    from ui.streamlit_app import SiteProofAPIClient, render_app

    repository = Repository(connect(":memory:"))
    ensure_seed_project(repository)

    class StubInstruction:
        def extract(self, text, modality):
            return InstructionRecord(
                work="Synthetic work item 1", requested_quantity=15, installed_quantity=15,
                boq_quantity=10, location="Floor 1", requester="Eng. A", form=InstructionForm.WRITTEN,
                field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
            )

    class StubScope:
        def assess(self, project_id, case_id, instruction):
            return ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9, rationale="Exceeds BOQ.",
                cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
            ), [
                EvidenceItem(evidence_id=eid, case_id=case_id, name=eid, source="test", status=EvidenceStatus.PRESENT)
                for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
            ]

    service = CoordinatorService(repository, StubInstruction(), StubScope())
    app = create_app(service, repository=repository)
    http_client = TestClient(app)
    render_app(SiteProofAPIClient(http_client=http_client))


def test_streamlit_apptest_renders_all_three_roles_and_reminder_trigger():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_run_app_for_test)
    at.run()
    assert not at.exception
    assert any("Site Engineer workspace" in md.value for md in at.markdown)

    # Switch to QS role
    at.sidebar.radio(key="active_role_switcher").set_value("QS").run()
    assert not at.exception
    assert any("Quantity Surveyor (QS) workspace" in md.value for md in at.markdown)

    # Switch to PM role and click Simulate +N days / Check Reminders
    at.sidebar.radio(key="active_role_switcher").set_value("PM").run()
    assert not at.exception
    assert any("Project Manager (PM) workspace" in md.value for md in at.markdown)

    at.sidebar.button(key="check_reminders_btn").click().run()
    assert not at.exception


def test_streamlit_apptest_bilingual_toggle_switches_to_arabic_rtl():
    from streamlit.testing.v1 import AppTest
    from ui.theme import build_stylesheet

    at = AppTest.from_function(_run_app_for_test)
    at.run()
    assert not at.exception

    at.sidebar.segmented_control(key="ui_language").set_value("ar").run()
    assert not at.exception
    rendered_md = "\n".join(md.value for md in at.markdown)
    assert "مساحة عمل مهندس الموقع" in rendered_md
    assert "direction: rtl;" in rendered_md
    assert 'dir="ltr"' in rendered_md
    assert "seed-project-01" in rendered_md

    # Toggling back from Arabic to English must preserve the active Site Engineer role
    at.sidebar.segmented_control(key="ui_language").set_value("en").run()
    assert not at.exception
    assert any("Site Engineer workspace" in md.value for md in at.markdown)

    ar_css = build_stylesheet("ar")
    assert "direction: rtl;" in ar_css
    assert "transform-origin: right center;" in ar_css
    assert ".st-key-selected_project_id input[role=\"combobox\"]" in ar_css


def test_theme_status_pills_confidence_bars_and_no_looping_animations():
    from ui.theme import build_stylesheet, confidence_bar_html, status_pill_html

    for status_code in ("NEEDS_INFO", "UNDER_REVIEW", "PM_APPROVAL", "AWAITING_CLIENT", "CLOSED"):
        pill_en = status_pill_html(status_code, "en")
        pill_ar = status_pill_html(status_code, "ar", changed=True)
        assert f"sp-pill--{status_code}" in pill_en
        assert "sp-pill--changed" in pill_ar
        assert status_code in pill_en and status_code in pill_ar

    bar_en = confidence_bar_html(0.91, "Scope confidence", "en")
    assert "91%" in bar_en
    assert "0.91" not in bar_en
    bar_ar = confidence_bar_html(0.42, "ثقة النطاق", "ar")
    assert "42%" in bar_ar
    assert "0.42" not in bar_ar

    for lang in ("en", "ar"):
        css = build_stylesheet(lang)
        assert "infinite" not in css.lower()


def test_ui_fixes_timeout_recovery_human_labels_and_reminders_default():
    import httpx
    import pytest
    from streamlit.testing.v1 import AppTest
    from ui.i18n import evidence_item_label
    from ui.streamlit_app import SiteProofAPIClient
    from ui.views.engineer_view import build_needs_info_request, submit_case_with_timeout_recovery

    client = SiteProofAPIClient()
    assert client._client.timeout.read >= 180.0

    # Timeout recovery returns newly created case without raising TimeoutException
    class RecoveringAPI:
        def __init__(self):
            self.calls = 0

        def list_cases(self, project_id):
            self.calls += 1
            if self.calls == 1:
                return [{"case": {"case_id": "CASE-OLD", "status": "UNDER_REVIEW"}}]
            return [
                {"case": {"case_id": "CASE-OLD", "status": "UNDER_REVIEW"}},
                {"case": {"case_id": "CASE-NEW", "status": "NEEDS_INFO"}},
            ]

        def submit_case(self, payload, *, files=None):
            raise httpx.ReadTimeout("timed out")

    recovered = submit_case_with_timeout_recovery(
        RecoveringAPI(), "seed-project-01", {"project_id": "seed-project-01"},
    )
    assert recovered["case"]["case_id"] == "CASE-NEW"

    # Real timeout when no case was created still propagates
    class FailingAPI:
        def list_cases(self, project_id):
            return []

        def submit_case(self, payload, *, files=None):
            raise httpx.ReadTimeout("timed out")

    with pytest.raises(httpx.ReadTimeout):
        submit_case_with_timeout_recovery(FailingAPI(), "seed-project-01", {"project_id": "seed-project-01"})

    # Human-readable labels in EN and AR
    assert evidence_item_label("written_instruction", "en") == "Written instruction"
    assert evidence_item_label("inspection_record", "en") == "Inspection record"
    assert evidence_item_label("written_instruction", "ar") == "تعليمة مكتوبة"
    assert evidence_item_label("inspection_record", "ar") == "محضر الفحص والاستلام"

    # Needs-info builder forwards evidence_confirmations
    ni = build_needs_info_request(
        requester="Eng. A",
        installed_quantity="20",
        evidence_confirmations={"written_instruction": "Email #14", "inspection_record": "Sheet #3"},
    )
    assert ni["evidence_confirmations"] == {
        "written_instruction": "Email #14",
        "inspection_record": "Sheet #3",
    }

    # Simulate +N days defaults to 0 and hides stale alerts until Check reminders is pressed
    at = AppTest.from_function(_run_app_for_test)
    at.run()
    assert not at.exception
    assert at.sidebar.number_input(key="sim_days").value == 0
    assert not at.sidebar.warning
    assert any("Press Check reminders" in cap.value for cap in at.sidebar.caption)


def test_evidence_attachment_display_hides_raw_evidence_id_prefix():
    from ui.components.case_timeline import _localize_detail

    # Subdirectory storage path displays only the clean filename
    assert _localize_detail(
        r"Attached: C:\tmp\CASE-1\inspection_record\inspection.pdf",
        "en",
        evidence_id="inspection_record",
    ) == "Attached: inspection.pdf"
    # Legacy prefixed filename still strips the raw evidence_id prefix
    assert _localize_detail(
        r"Attached: C:\tmp\CASE-1\inspection_record_inspection.pdf (Signed 12/15)",
        "en",
        evidence_id="inspection_record",
    ) == "Attached: inspection.pdf (Signed 12/15)"
    # Arabic localized attachment label
    assert _localize_detail(
        r"Attached: C:\tmp\CASE-1\inspection_record\inspection.pdf",
        "ar",
        evidence_id="inspection_record",
    ) == "مرفق: inspection.pdf"
