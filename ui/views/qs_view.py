"""Quantity Surveyor (QS) review view: overrides, waivers, drafting, send-back, and client tracking."""

from __future__ import annotations

import html
from typing import Any

from ui.components.case_timeline import render_case_timeline
from ui.i18n import (
    evidence_item_label,
    outcome_label,
    scope_label_text,
    t,
)
from ui.theme import (
    case_header_html,
    confidence_bar_html,
    empty_state_html,
    mono_span,
    render_ai_mode_notice,
    render_feedback_banner,
    render_field_helper,
    set_feedback,
    track_status_change,
    workspace_header_html,
)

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


def _render_under_review_controls(
    api_client,
    case_detail: dict[str, Any],
    lang: str,
    project_name: str,
) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    scope = case_detail.get("scope") or {}
    draft = case_detail.get("draft") or {}

    changed = track_status_change(case_id, case_record["status"])
    st.markdown(
        case_header_html(case_record, project_name, lang, changed=changed),
        unsafe_allow_html=True,
    )
    render_ai_mode_notice(case_record, lang)

    if case_record.get("max_rounds_reached"):
        st.error(t("qs_max_rounds_banner", lang))

    cited_clauses = scope.get("cited_clause_ids") or []
    cited_boq = scope.get("cited_boq_ids") or []
    clauses_html = (
        " ".join(mono_span(cid) for cid in cited_clauses)
        if cited_clauses
        else html.escape(t("tl_no_matching_clause", lang))
    )
    boq_html = (
        " ".join(mono_span(bid) for bid in cited_boq)
        if cited_boq
        else html.escape(t("tl_no_matching_boq", lang))
    )
    st.markdown(
        f'<div class="sp-card sp-enter">'
        f'<div class="sp-badge-row"><strong>{html.escape(t("qs_scope_label", lang))}:</strong> '
        f'<span class="sp-round-chip">{html.escape(scope_label_text(str(scope.get("scope_label", "-")), lang))}</span></div>'
        f"{confidence_bar_html(scope.get('confidence'), t('tl_scope_confidence', lang), lang)}"
        f'<div class="sp-badge-row"><strong>{html.escape(t("tl_cited_clauses", lang))}:</strong> {clauses_html}</div>'
        f'<div class="sp-badge-row"><strong>{html.escape(t("tl_cited_boq", lang))}:</strong> {boq_html}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        st.subheader(t("qs_decision_heading", lang))
        waivables = waivable_evidence_ids(case_record, case_detail.get("evidence") or [])
        selected_waivers = (
            st.multiselect(
                t("qs_waive_label", lang),
                waivables,
                format_func=lambda eid: evidence_item_label(eid, lang),
                key=f"qs_waive_{case_id}_{lang}",
            )
            if waivables
            else []
        )
        if waivables:
            render_field_helper(t("qs_waive_help", lang))
        waiver_reason = (
            st.text_input(t("qs_waive_reason_label", lang), key=f"qs_waive_reason_{case_id}")
            if selected_waivers
            else ""
        )
        if selected_waivers:
            render_field_helper(t("qs_waive_reason_help", lang))

        if st.button(t("qs_approve_btn", lang), key=f"qs_approve_pm_{case_id}", type="primary", width="stretch"):
            try:
                with st.spinner(t("spinner_processing", lang)):
                    api_client.qs_action(
                        case_id,
                        build_qs_approve_payload(waive_evidence_ids=selected_waivers, reason=waiver_reason),
                    )
                set_feedback(
                    "success",
                    title=case_id,
                    body_key="qs_feedback_approved",
                    params={"case_id": case_id},
                    next_role="PM",
                    case_id=case_id,
                )
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        render_field_helper(t("qs_approve_help", lang))

        col_close, col_reject, col_return = st.columns(3)
        with col_close:
            if st.button(t("qs_confirm_btn", lang), key=f"qs_confirm_{case_id}", width="stretch"):
                try:
                    with st.spinner(t("spinner_processing", lang)):
                        api_client.qs_action(case_id, {"actor_role": "QS", "action": "CONFIRM_WITHIN_SCOPE_CLOSE"})
                    set_feedback("success", title=case_id, body_key="qs_feedback_closed_within", params={"case_id": case_id}, case_id=case_id)
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
            render_field_helper(t("qs_confirm_help", lang))
        with col_reject:
            reject_reason = st.text_input(t("qs_reject_reason_label", lang), key=f"qs_rej_reason_{case_id}")
            render_field_helper(t("qs_reject_reason_help", lang))
            if st.button(t("qs_reject_btn", lang), key=f"qs_reject_{case_id}", width="stretch"):
                try:
                    with st.spinner(t("spinner_processing", lang)):
                        api_client.qs_action(case_id, {"actor_role": "QS", "action": "REJECT_CLOSE", "reason": reject_reason})
                    set_feedback("warning", title=case_id, body_key="qs_feedback_rejected", params={"case_id": case_id}, case_id=case_id)
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        with col_return:
            return_reason = st.text_input(t("qs_return_reason_label", lang), key=f"qs_ret_reason_{case_id}")
            render_field_helper(t("qs_return_reason_help", lang))
            if st.button(t("qs_return_btn", lang), key=f"qs_return_{case_id}", width="stretch"):
                try:
                    with st.spinner(t("spinner_processing", lang)):
                        api_client.qs_action(case_id, {"actor_role": "QS", "action": "RETURN_TO_ENGINEER", "reason": return_reason})
                    set_feedback(
                        "info",
                        title=case_id,
                        body_key="qs_feedback_returned",
                        params={"case_id": case_id},
                        next_role="SITE_ENGINEER",
                        case_id=case_id,
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with st.expander(t("qs_override_heading", lang), expanded=False):
        current_label = scope.get("scope_label", "Possibly additional")
        default_index = SCOPE_OPTIONS.index(current_label) if current_label in SCOPE_OPTIONS else 1
        new_label = st.selectbox(
            t("qs_scope_label", lang),
            SCOPE_OPTIONS,
            index=default_index,
            format_func=lambda s: scope_label_text(s, lang),
            key=f"qs_scope_{case_id}_{lang}",
        )
        render_field_helper(t("qs_scope_help", lang))
        clauses_csv = st.text_input(
            t("qs_clauses_label", lang),
            value=", ".join(cited_clauses),
            key=f"qs_clauses_{case_id}",
        )
        render_field_helper(t("qs_clauses_help", lang))
        boq_csv = st.text_input(
            t("qs_boq_label", lang),
            value=", ".join(cited_boq),
            key=f"qs_boq_{case_id}",
        )
        render_field_helper(t("qs_boq_help", lang))
        draft_md = st.text_area(
            t("qs_draft_label", lang),
            value=draft.get("body_markdown", ""),
            key=f"qs_draft_{case_id}",
        )
        render_field_helper(t("qs_draft_help", lang))
        override_reason = st.text_input(t("qs_override_reason_label", lang), key=f"qs_override_reason_{case_id}")
        render_field_helper(t("qs_override_reason_help", lang))
        if st.button(t("qs_override_btn", lang), key=f"qs_override_btn_{case_id}"):
            try:
                with st.spinner(t("spinner_processing", lang)):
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
                set_feedback("success", title=case_id, body_key="qs_feedback_overridden", params={"case_id": case_id}, case_id=case_id)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


def _render_client_tracking_controls(
    api_client,
    case_detail: dict[str, Any],
    actor_role: str,
    lang: str,
    project_name: str,
) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    status = case_record["status"]
    changed = track_status_change(case_id, status)
    st.markdown(
        case_header_html(case_record, project_name, lang, changed=changed),
        unsafe_allow_html=True,
    )
    render_ai_mode_notice(case_record, lang)

    if status == "SUBMITTED":
        if st.button(t("pm_mark_sent_btn", lang), key=f"{actor_role}_mark_sent_{case_id}", type="primary"):
            try:
                with st.spinner(t("spinner_processing", lang)):
                    api_client.mark_sent_to_client(case_id, {"actor_role": actor_role})
                set_feedback("success", title=case_id, body_key="pm_feedback_marked_sent", params={"case_id": case_id}, case_id=case_id)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        render_field_helper(t("pm_mark_sent_help", lang))
    elif status == "AWAITING_CLIENT":
        outcome = st.selectbox(
            t("pm_outcome_label", lang),
            CLIENT_OUTCOMES,
            format_func=lambda o: outcome_label(o, lang),
            key=f"{actor_role}_outcome_{case_id}_{lang}",
        )
        render_field_helper(t("pm_outcome_help", lang))
        reopen = False
        if outcome == "Revised":
            reopen = st.checkbox(t("pm_reopen_label", lang), key=f"{actor_role}_reopen_{case_id}")
            render_field_helper(t("pm_reopen_help", lang))
        notes = st.text_input(t("pm_notes_label", lang), key=f"{actor_role}_notes_{case_id}")
        render_field_helper(t("pm_notes_help", lang))
        if st.button(t("pm_record_resp_btn", lang), key=f"{actor_role}_client_resp_{case_id}", type="primary"):
            try:
                with st.spinner(t("spinner_processing", lang)):
                    api_client.record_client_response(
                        case_id,
                        {"actor_role": actor_role, "outcome": outcome, "reopen_for_revision": reopen, "notes": notes},
                    )
                set_feedback("success", title=case_id, body_key="pm_feedback_client_resp", params={"case_id": case_id}, case_id=case_id)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


def render_qs_view(
    api_client,
    project_id: str,
    *,
    lang: str = "en",
    project_name: str = "",
) -> None:
    import streamlit as st

    cases = api_client.list_cases(project_id)
    st.markdown(
        workspace_header_html("QS", project_name, project_id, cases, lang),
        unsafe_allow_html=True,
    )
    render_feedback_banner(lang)

    st.subheader(t("qs_queue_heading", lang))
    review_queue = filter_qs_queue(cases)
    if not review_queue:
        st.markdown(
            empty_state_html(
                t("qs_empty_title", lang),
                t("qs_empty_body", lang),
                t("qs_empty_hint", lang),
            ),
            unsafe_allow_html=True,
        )
    for case_detail in review_queue:
        with st.container(border=True):
            _render_under_review_controls(api_client, case_detail, lang, project_name)
            render_case_timeline(case_detail, lang=lang, project_name=project_name)

    client_cases = [c for c in cases if (c.get("case") or {}).get("status") in {"SUBMITTED", "AWAITING_CLIENT"}]
    if client_cases:
        st.subheader(t("qs_client_heading", lang))
        for case_detail in client_cases:
            with st.container(border=True):
                _render_client_tracking_controls(api_client, case_detail, "QS", lang, project_name)
                render_case_timeline(case_detail, lang=lang, project_name=project_name)
