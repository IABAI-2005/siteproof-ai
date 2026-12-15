"""Project Manager (PM) approval, Markdown/PDF export download, and client response view."""

from __future__ import annotations

from typing import Any

from ui.components.case_timeline import render_case_timeline
from ui.i18n import outcome_label, t
from ui.theme import (
    case_header_html,
    empty_state_html,
    render_ai_mode_notice,
    render_feedback_banner,
    render_field_helper,
    set_feedback,
    track_status_change,
    workspace_header_html,
)

CLIENT_OUTCOMES = ("Accepted", "Rejected", "Revised")
EXPORTABLE_STATUSES = {"SUBMITTED", "AWAITING_CLIENT", "CLOSED"}


def filter_pm_queue(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [case for case in cases if (case.get("case") or {}).get("status") == "PM_APPROVAL"]


def can_download_exports(case_record: dict[str, Any]) -> bool:
    return case_record.get("status") in EXPORTABLE_STATUSES


def build_pm_action_payload(action: str, reason: str = "") -> dict[str, str]:
    payload = {"actor_role": "PM", "action": action}
    if reason.strip():
        payload["reason"] = reason.strip()
    return payload


def build_client_response_payload(
    outcome: str,
    *,
    reopen_for_revision: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    return {
        "actor_role": "PM",
        "outcome": outcome,
        "reopen_for_revision": reopen_for_revision,
        "notes": notes,
    }


def _render_exports_and_client_controls(
    api_client,
    case_detail: dict[str, Any],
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

    if can_download_exports(case_record) and case_detail.get("draft"):
        with st.container(border=True):
            st.markdown(f"**{t('pm_export_card_title', lang)}**")
            try:
                md_bytes = api_client.download_export(case_id, "md")
                pdf_bytes = api_client.download_export(case_id, "pdf")
                col_md, col_pdf = st.columns(2)
                with col_md:
                    st.download_button(
                        t("pm_dl_md_btn", lang),
                        data=md_bytes,
                        file_name=f"{case_id}.md",
                        mime="text/markdown",
                        key=f"pm_dl_md_{case_id}",
                        width="stretch",
                    )
                with col_pdf:
                    st.download_button(
                        t("pm_dl_pdf_btn", lang),
                        data=pdf_bytes,
                        file_name=f"{case_id}.pdf",
                        mime="application/pdf",
                        key=f"pm_dl_pdf_{case_id}",
                        width="stretch",
                    )
            except Exception as exc:
                st.warning(str(exc))

    if status == "SUBMITTED":
        if st.button(t("pm_mark_sent_btn", lang), key=f"pm_mark_sent_{case_id}", type="primary"):
            try:
                with st.spinner(t("spinner_processing", lang)):
                    api_client.mark_sent_to_client(case_id, {"actor_role": "PM"})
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
            key=f"pm_outcome_{case_id}_{lang}",
        )
        render_field_helper(t("pm_outcome_help", lang))
        reopen = False
        if outcome == "Revised":
            reopen = st.checkbox(t("pm_reopen_label", lang), key=f"pm_reopen_{case_id}")
            render_field_helper(t("pm_reopen_help", lang))
        notes = st.text_input(t("pm_notes_label", lang), key=f"pm_notes_{case_id}")
        render_field_helper(t("pm_notes_help", lang))
        if st.button(t("pm_record_resp_btn", lang), key=f"pm_client_resp_{case_id}", type="primary"):
            try:
                with st.spinner(t("spinner_processing", lang)):
                    api_client.record_client_response(
                        case_id,
                        build_client_response_payload(outcome, reopen_for_revision=reopen, notes=notes),
                    )
                set_feedback("success", title=case_id, body_key="pm_feedback_client_resp", params={"case_id": case_id}, case_id=case_id)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


def render_pm_view(
    api_client,
    project_id: str,
    *,
    lang: str = "en",
    project_name: str = "",
) -> None:
    import streamlit as st

    cases = api_client.list_cases(project_id)
    st.markdown(
        workspace_header_html("PM", project_name, project_id, cases, lang),
        unsafe_allow_html=True,
    )
    render_feedback_banner(lang)

    st.subheader(t("pm_queue_heading", lang))
    pm_queue = filter_pm_queue(cases)
    if not pm_queue:
        st.markdown(
            empty_state_html(
                t("pm_empty_title", lang),
                t("pm_empty_body", lang),
                t("pm_empty_hint", lang),
            ),
            unsafe_allow_html=True,
        )

    for case_detail in pm_queue:
        case_record = case_detail["case"]
        case_id = case_record["case_id"]
        with st.container(border=True):
            changed = track_status_change(case_id, case_record["status"])
            st.markdown(
                case_header_html(case_record, project_name, lang, changed=changed),
                unsafe_allow_html=True,
            )
            render_ai_mode_notice(case_record, lang)
            col_ret, col_approve = st.columns(2, vertical_alignment="bottom")
            with col_ret:
                return_reason = st.text_input(t("pm_return_reason_label", lang), key=f"pm_ret_reason_{case_id}")
                render_field_helper(t("pm_return_reason_help", lang))
                if st.button(t("pm_return_btn", lang), key=f"pm_return_{case_id}", width="stretch"):
                    try:
                        with st.spinner(t("spinner_processing", lang)):
                            api_client.pm_action(case_id, build_pm_action_payload("RETURN_TO_QS", return_reason))
                        set_feedback(
                            "info",
                            title=case_id,
                            body_key="pm_feedback_returned",
                            params={"case_id": case_id},
                            next_role="QS",
                            case_id=case_id,
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
            with col_approve:
                if st.button(t("pm_approve_btn", lang), key=f"pm_approve_{case_id}", type="primary", width="stretch"):
                    try:
                        with st.spinner(t("spinner_processing", lang)):
                            api_client.pm_action(case_id, build_pm_action_payload("APPROVE_AND_SUBMIT"))
                        set_feedback(
                            "success",
                            title=case_id,
                            body_key="pm_feedback_submitted",
                            params={"case_id": case_id},
                            case_id=case_id,
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
                render_field_helper(t("pm_approve_help", lang))
            render_case_timeline(case_detail, lang=lang, project_name=project_name)

    submitted_or_awaiting = [
        c for c in cases if (c.get("case") or {}).get("status") in {"SUBMITTED", "AWAITING_CLIENT"}
    ]
    if submitted_or_awaiting:
        st.subheader(t("pm_exports_heading", lang))
        for case_detail in submitted_or_awaiting:
            with st.container(border=True):
                _render_exports_and_client_controls(api_client, case_detail, lang, project_name)
                render_case_timeline(case_detail, lang=lang, project_name=project_name)

    closed_cases = [c for c in cases if (c.get("case") or {}).get("status") == "CLOSED"]
    if closed_cases:
        st.subheader(t("pm_closed_heading", lang))
        for case_detail in closed_cases:
            with st.container(border=True):
                _render_exports_and_client_controls(api_client, case_detail, lang, project_name)
                render_case_timeline(case_detail, lang=lang, project_name=project_name)
