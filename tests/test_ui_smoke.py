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
