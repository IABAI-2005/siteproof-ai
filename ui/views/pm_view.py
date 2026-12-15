"""Project Manager (PM) approval, Markdown/PDF export download, and client response view."""

from __future__ import annotations

from typing import Any

from ui.components.case_timeline import render_case_timeline

CLIENT_OUTCOMES = ("Accepted", "Rejected", "Revised")
EXPORTABLE_STATUSES = {"SUBMITTED", "AWAITING_CLIENT", "CLOSED"}


def filter_pm_queue(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [case for case in cases if (case.get("case") or {}).get("status") == "PM_APPROVAL"]


def can_download_exports(case_record: dict[str, Any]) -> bool:
    return case_record.get("status") in EXPORTABLE_STATUSES


def build_pm_action_payload(action: str) -> dict[str, str]:
    return {"actor_role": "PM", "action": action}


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


def _render_exports_and_client_controls(api_client, case_detail: dict[str, Any]) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    status = case_record["status"]

    if can_download_exports(case_record):
        md_bytes = api_client.download_export(case_id, "md")
        pdf_bytes = api_client.download_export(case_id, "pdf")
        col_md, col_pdf = st.columns(2)
        with col_md:
            st.download_button(
                "Download Markdown",
                data=md_bytes,
                file_name=f"{case_id}.md",
                mime="text/markdown",
                key=f"pm_dl_md_{case_id}",
            )
        with col_pdf:
            st.download_button(
                "Download PDF (reportlab)",
                data=pdf_bytes,
                file_name=f"{case_id}.pdf",
                mime="application/pdf",
                key=f"pm_dl_pdf_{case_id}",
            )

    if status == "SUBMITTED":
        if st.button("Mark Sent to Client", key=f"pm_mark_sent_{case_id}"):
            api_client.mark_sent_to_client(case_id, {"actor_role": "PM"})
            st.success("Marked sent to client (AWAITING_CLIENT).")
    elif status == "AWAITING_CLIENT":
        outcome = st.selectbox("Client Outcome", CLIENT_OUTCOMES, key=f"pm_outcome_{case_id}")
        reopen = st.checkbox("Reopen to UNDER_REVIEW (Revised only)", key=f"pm_reopen_{case_id}")
        notes = st.text_input("Client Response Notes", key=f"pm_notes_{case_id}")
        if st.button("Record Client Response", key=f"pm_client_resp_{case_id}"):
            api_client.record_client_response(
                case_id,
                build_client_response_payload(outcome, reopen_for_revision=reopen, notes=notes),
            )
            st.success("Client response recorded.")


def render_pm_view(api_client, project_id: str) -> None:
    import streamlit as st

    st.header("Project Manager (PM) Approval Queue")
    cases = api_client.list_cases(project_id)
    pm_queue = filter_pm_queue(cases)
    if not pm_queue:
        st.info("No cases currently awaiting PM approval.")

    for case_detail in pm_queue:
        case_record = case_detail["case"]
        case_id = case_record["case_id"]
        with st.expander(f"{case_id} — PM_APPROVAL", expanded=True):
            col_ret, col_approve = st.columns(2)
            with col_ret:
                if st.button("Return to QS", key=f"pm_return_{case_id}"):
                    api_client.pm_action(case_id, build_pm_action_payload("RETURN_TO_QS"))
                    st.success("Returned to QS.")
            with col_approve:
                if st.button("Approve & Submit", key=f"pm_approve_{case_id}"):
                    api_client.pm_action(case_id, build_pm_action_payload("APPROVE_AND_SUBMIT"))
                    st.success("Approved and submitted; Markdown & PDF exports generated.")
            render_case_timeline(case_detail)

    submitted_or_awaiting = [
        c for c in cases if (c.get("case") or {}).get("status") in {"SUBMITTED", "AWAITING_CLIENT"}
    ]
    if submitted_or_awaiting:
        st.divider()
        st.subheader("Submitted Variations & Client Follow-Up")
        for case_detail in submitted_or_awaiting:
            case_record = case_detail["case"]
            with st.expander(f"{case_record['case_id']} — {case_record['status']}", expanded=True):
                _render_exports_and_client_controls(api_client, case_detail)
                render_case_timeline(case_detail)
