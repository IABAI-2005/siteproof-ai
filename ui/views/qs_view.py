"""Quantity Surveyor (QS) review view: overrides, waivers, drafting, send-back, and client tracking."""

from __future__ import annotations

from typing import Any

from ui.components.case_timeline import render_case_timeline

SCOPE_OPTIONS = ("Within scope", "Possibly additional", "Ambiguous", "Insufficient information")
CLIENT_OUTCOMES = ("Accepted", "Rejected", "Revised")


def _parse_csv_ids(raw_csv: str) -> list[str]:
    return [token.strip() for token in raw_csv.split(",") if token.strip()]


def filter_qs_queue(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [case for case in cases if (case.get("case") or {}).get("status") == "UNDER_REVIEW"]


def waivable_evidence_ids(case_record: dict[str, Any], evidence: list[dict[str, Any]]) -> list[str]:
    if not case_record.get("max_rounds_reached"):
        return []
    return [item["evidence_id"] for item in evidence if item.get("status") == "missing"]


def build_qs_override_payload(
    *,
    scope_label: str,
    clause_ids_csv: str,
    boq_ids_csv: str,
    draft_markdown: str | None,
    reason: str,
) -> dict[str, Any]:
    return {
        "actor_role": "QS",
        "action": "OVERRIDE_AND_DRAFT",
        "override_scope_label": scope_label,
        "override_clause_ids": _parse_csv_ids(clause_ids_csv),
        "override_boq_ids": _parse_csv_ids(boq_ids_csv),
        "draft_markdown": draft_markdown if draft_markdown and draft_markdown.strip() else None,
        "reason": reason.strip(),
    }


def build_qs_approve_payload(
    *,
    waive_evidence_ids: list[str] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "actor_role": "QS",
        "action": "APPROVE_TO_PM",
    }
    if waive_evidence_ids:
        payload["waive_evidence_ids"] = list(waive_evidence_ids)
    if reason and reason.strip():
        payload["reason"] = reason.strip()
    return payload


def _render_under_review_controls(api_client, case_detail: dict[str, Any]) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    scope = case_detail.get("scope") or {}
    draft = case_detail.get("draft") or {}

    if case_record.get("max_rounds_reached"):
        st.error("Escalated: maximum automatic NEEDS_INFO rounds (3) reached.")

    st.markdown(
        f"**Scope:** `{scope.get('scope_label', '-')}` | "
        f"**Clauses:** `{', '.join(scope.get('cited_clause_ids') or []) or 'None'}` | "
        f"**BOQ:** `{', '.join(scope.get('cited_boq_ids') or []) or 'None'}`"
    )

    col_close, col_reject, col_return = st.columns(3)
    with col_close:
        if st.button("Confirm Within Scope & Close", key=f"qs_confirm_{case_id}"):
            api_client.qs_action(case_id, {"actor_role": "QS", "action": "CONFIRM_WITHIN_SCOPE_CLOSE"})
            st.success("Closed as within scope.")
    with col_reject:
        reject_reason = st.text_input("Reject Reason", key=f"qs_rej_reason_{case_id}")
        if st.button("Reject & Close", key=f"qs_reject_{case_id}"):
            api_client.qs_action(case_id, {"actor_role": "QS", "action": "REJECT_CLOSE", "reason": reject_reason})
            st.success("Closed as rejected.")
    with col_return:
        return_reason = st.text_input("Return Note", key=f"qs_ret_reason_{case_id}")
        if st.button("Return to Engineer", key=f"qs_return_{case_id}"):
            api_client.qs_action(case_id, {"actor_role": "QS", "action": "RETURN_TO_ENGINEER", "reason": return_reason})
            st.success("Returned to Site Engineer (round counter preserved).")

    st.markdown("#### Override Scope / Citations / Draft")
    current_label = scope.get("scope_label", "Possibly additional")
    default_index = SCOPE_OPTIONS.index(current_label) if current_label in SCOPE_OPTIONS else 1
    new_label = st.selectbox("Override Scope Label", SCOPE_OPTIONS, index=default_index, key=f"qs_scope_{case_id}")
    clauses_csv = st.text_input("Cited Clause IDs (comma-separated)", value=", ".join(scope.get("cited_clause_ids") or []), key=f"qs_clauses_{case_id}")
    boq_csv = st.text_input("Cited BOQ IDs (comma-separated)", value=", ".join(scope.get("cited_boq_ids") or []), key=f"qs_boq_{case_id}")
    draft_md = st.text_area("Variation Draft Markdown (optional edit)", value=draft.get("body_markdown", ""), key=f"qs_draft_{case_id}")
    override_reason = st.text_input("Mandatory Override Reason", key=f"qs_override_reason_{case_id}")
    if st.button("Save Override & Generate Draft", key=f"qs_override_btn_{case_id}"):
        api_client.qs_action(
            case_id,
            build_qs_override_payload(
                scope_label=new_label,
                clause_ids_csv=clauses_csv,
                boq_ids_csv=boq_csv,
                draft_markdown=draft_md,
                reason=override_reason,
            ),
        )
        st.success("Override and draft saved.")

    waivables = waivable_evidence_ids(case_record, case_detail.get("evidence") or [])
    selected_waivers = st.multiselect("Waive Missing Evidence (max-rounds only)", waivables, key=f"qs_waive_{case_id}") if waivables else []
    waiver_reason = st.text_input("Waiver Reason (required if waiving)", key=f"qs_waive_reason_{case_id}") if selected_waivers else ""
    if st.button("Approve to PM", key=f"qs_approve_pm_{case_id}"):
        api_client.qs_action(
            case_id,
            build_qs_approve_payload(waive_evidence_ids=selected_waivers, reason=waiver_reason),
        )
        st.success("Case advanced to PM_APPROVAL.")


def _render_client_tracking_controls(api_client, case_detail: dict[str, Any], actor_role: str) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    status = case_record["status"]
    if status == "SUBMITTED":
        if st.button("Mark Sent to Client", key=f"{actor_role}_mark_sent_{case_id}"):
            api_client.mark_sent_to_client(case_id, {"actor_role": actor_role})
            st.success("Case marked as sent to client (AWAITING_CLIENT).")
    elif status == "AWAITING_CLIENT":
        outcome = st.selectbox("Client Outcome", CLIENT_OUTCOMES, key=f"{actor_role}_outcome_{case_id}")
        reopen = st.checkbox("Reopen to UNDER_REVIEW (Revised only)", key=f"{actor_role}_reopen_{case_id}")
        notes = st.text_input("Client Response Notes", key=f"{actor_role}_notes_{case_id}")
        if st.button("Record Client Response", key=f"{actor_role}_client_resp_{case_id}"):
            api_client.record_client_response(
                case_id,
                {"actor_role": actor_role, "outcome": outcome, "reopen_for_revision": reopen, "notes": notes},
            )
            st.success("Client response recorded.")


def render_qs_view(api_client, project_id: str) -> None:
    import streamlit as st

    st.header("Quantity Surveyor (QS) Review Queue")
    cases = api_client.list_cases(project_id)
    review_queue = filter_qs_queue(cases)
    if not review_queue:
        st.info("No cases currently in UNDER_REVIEW.")
    for case_detail in review_queue:
        case_record = case_detail["case"]
        flag = " [MAX ROUNDS]" if case_record.get("max_rounds_reached") else ""
        with st.expander(f"{case_record['case_id']} — UNDER_REVIEW{flag}", expanded=True):
            _render_under_review_controls(api_client, case_detail)
            render_case_timeline(case_detail)

    client_cases = [c for c in cases if (c.get("case") or {}).get("status") in {"SUBMITTED", "AWAITING_CLIENT"}]
    if client_cases:
        st.divider()
        st.subheader("Client Submission & Response Tracking")
        for case_detail in client_cases:
            case_record = case_detail["case"]
            with st.expander(f"{case_record['case_id']} — {case_record['status']}"):
                _render_client_tracking_controls(api_client, case_detail, "QS")
                render_case_timeline(case_detail)
