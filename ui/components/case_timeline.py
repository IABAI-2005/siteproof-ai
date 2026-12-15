"""Shared UI components for evidence checklists, warnings, draft history, audit timeline, and agent traces."""

from __future__ import annotations

from typing import Any


def format_evidence_rows(evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in evidence:
        status = str(item.get("status", ""))
        waived_reason = item.get("waived_reason")
        attachment = item.get("attachment_path")
        if waived_reason:
            detail = f"Waived: {waived_reason}"
        elif attachment:
            detail = f"Attached: {attachment}"
        else:
            detail = str(item.get("detail", ""))
        rows.append({
            "evidence_id": str(item.get("evidence_id", "")),
            "name": str(item.get("name", "")),
            "source": str(item.get("source", "")),
            "status": status,
            "detail": detail,
        })
    return rows


def collect_case_warnings(case_detail: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    case_record = case_detail.get("case") or {}
    scope = case_detail.get("scope") or {}
    draft = case_detail.get("draft") or {}

    for warning in draft.get("warnings") or []:
        if warning not in warnings:
            warnings.append(str(warning))
    if case_record.get("max_rounds_reached"):
        warnings.append("Max automatic NEEDS_INFO rounds (3) reached; escalated for QS review.")
    if scope.get("conflict_detected"):
        summary = scope.get("conflict_summary") or "Contract clause and BOQ conflict detected."
        warnings.append(f"Document conflict: {summary}")
    if scope.get("zero_match") or draft.get("zero_boq_match_notice"):
        warnings.append("No matching BOQ item found; verify scope basis manually.")
    return warnings


def format_override_diff(event: dict[str, Any]) -> dict[str, Any] | None:
    original = event.get("original_value_json")
    updated = event.get("new_value_json")
    if not original and not updated:
        return None
    orig_scope = (original or {}).get("scope") or {}
    new_scope = (updated or {}).get("scope") or {}
    return {
        "original_scope": orig_scope.get("scope_label"),
        "new_scope": new_scope.get("scope_label"),
        "original_clauses": orig_scope.get("cited_clause_ids", []),
        "new_clauses": new_scope.get("cited_clause_ids", []),
        "original_boq": orig_scope.get("cited_boq_ids", []),
        "new_boq": new_scope.get("cited_boq_ids", []),
        "reason": event.get("reason") or "",
    }


def format_audit_timeline(audit_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    for event in audit_events:
        timeline.append({
            "action": str(event.get("action", "")),
            "actor_role": str(event.get("actor_role", "")),
            "from_status": event.get("from_status"),
            "to_status": event.get("to_status"),
            "blocked": bool(event.get("blocked", False)),
            "reason": event.get("reason") or "",
            "created_at": str(event.get("created_at", "")),
            "override_diff": format_override_diff(event),
        })
    return timeline


def render_case_timeline(case_detail: dict[str, Any]) -> None:
    import streamlit as st

    warnings = collect_case_warnings(case_detail)
    if warnings:
        st.subheader("Warnings")
        for warning in warnings:
            st.warning(warning)

    st.subheader("Evidence Checklist")
    evidence_rows = format_evidence_rows(case_detail.get("evidence") or [])
    if evidence_rows:
        st.table(evidence_rows)
    else:
        st.info("No evidence items recorded.")

    drafts = case_detail.get("drafts") or ([case_detail["draft"]] if case_detail.get("draft") else [])
    if drafts:
        st.subheader("Variation Draft History")
        for draft in drafts:
            with st.expander(f"Draft v{draft.get('version', 1)} — {draft.get('title', 'Variation Request')}"):
                st.markdown(draft.get("body_markdown", ""))

    st.subheader("Audit Timeline")
    timeline = format_audit_timeline(case_detail.get("audit_events") or [])
    if not timeline:
        st.info("No audit events recorded yet.")
    for entry in timeline:
        prefix = "[BLOCKED] " if entry["blocked"] else ""
        transition = f"{entry['from_status'] or 'START'} -> {entry['to_status'] or '-'}"
        st.markdown(f"- **{prefix}{entry['action']}** ({entry['actor_role']}) `{transition}` {entry['reason']}")
        if entry["override_diff"]:
            diff = entry["override_diff"]
            st.caption(
                f"AI Original: {diff['original_scope']} -> QS Override: {diff['new_scope']} | Reason: {diff['reason']}"
            )

    st.subheader("Agent Message Trace")
    messages = case_detail.get("messages") or []
    if not messages:
        st.info("No internal agent messages recorded.")
    for message in messages:
        st.json({
            "round": message.get("round_num", 0),
            "sender": message.get("sender"),
            "recipient": message.get("recipient"),
            "type": message.get("message_type"),
            "payload": message.get("payload_json"),
        })
