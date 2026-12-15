"""Shared UI components for evidence checklists, warnings, draft history, audit timeline, and agent traces."""

from __future__ import annotations

import html
from pathlib import Path
import re
from typing import Any

from ui.i18n import (
    agent_name_label,
    audit_action_label,
    evidence_item_label,
    evidence_source_label,
    evidence_status_label,
    field_label,
    message_type_label,
    role_label,
    scope_label_text,
    status_label,
    t,
    to_latin_digits,
)
from ui.theme import (
    confidence_bar_html,
    mono_span,
    status_pill_html,
)

_CLAUSE_OR_BOQ_RE = re.compile(r"^(?:Clause-|Page-\d+-Chunk-|BOQ-)", re.IGNORECASE)


def format_evidence_rows(evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in evidence:
        status = str(item.get("status", ""))
        waived_reason = item.get("waived_reason")
        attachment = item.get("attachment_path")
        if waived_reason:
            detail = f"Waived: {waived_reason}"
        elif attachment:
            text_att = str(attachment)
            if text_att.startswith("Confirmed:"):
                detail = text_att
            else:
                detail = f"Attached: {text_att}"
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


def _clean_attachment_display_name(raw_val: str, evidence_id: str = "") -> str:
    suffix_note = ""
    path_part = raw_val
    if raw_val.endswith(")") and " (" in raw_val:
        candidate_path, candidate_note = raw_val.rsplit(" (", 1)
        if "\\" in candidate_path or "/" in candidate_path:
            path_part = candidate_path
            suffix_note = f" ({candidate_note}"
    display_name = Path(path_part).name if ("\\" in path_part or "/" in path_part) else path_part
    prefix = f"{evidence_id}_"
    if evidence_id and display_name.startswith(prefix) and len(display_name) > len(prefix):
        display_name = display_name[len(prefix):]
    return f"{display_name}{suffix_note}"


def _localize_detail(detail: str, lang: str, evidence_id: str = "") -> str:
    if not detail:
        return "—"
    if detail.startswith("Waived: "):
        return t("detail_waived", lang, value=to_latin_digits(detail[len("Waived: "):]))
    if detail.startswith("Confirmed: "):
        return t("detail_confirmed", lang, value=to_latin_digits(detail[len("Confirmed: "):]))
    if detail.startswith("Attached: "):
        display_name = _clean_attachment_display_name(detail[len("Attached: "):], evidence_id=evidence_id)
        return t("detail_attached", lang, value=to_latin_digits(display_name))
    return to_latin_digits(detail)


def collect_case_warnings(case_detail: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    case_record = case_detail.get("case") or {}
    scope = case_detail.get("scope") or {}
    draft = case_detail.get("draft") or {}

    for warning in draft.get("warnings") or []:
        if warning not in warnings:
            warnings.append(str(warning))
    if case_record.get("max_rounds_reached"):
        warnings.append("Max automatic clarification rounds (3) reached; escalated for QS review.")
    if scope.get("conflict_detected"):
        summary = scope.get("conflict_summary") or "Contract clause and BOQ conflict detected."
        warnings.append(f"Document conflict: {summary}")
    if scope.get("zero_match") or draft.get("zero_boq_match_notice") or not (scope.get("cited_boq_ids") or []):
        if scope:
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


def _localize_warning(warning: str, lang: str) -> str:
    if lang != "ar":
        return warning
    lower = warning.lower()
    if "written instruction" in lower:
        return t("warn_verbal_missing_written", lang)
    if "max automatic" in lower or ("3" in lower and "round" in lower):
        return t("warn_max_rounds", lang)
    if "no matching boq" in lower:
        return t("warn_zero_boq", lang)
    return warning


def _format_num(value: Any) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, float) and value.is_integer():
        return to_latin_digits(int(value))
    return to_latin_digits(value)


def _evidence_badge_html(status: str, lang: str) -> str:
    palette = {
        "present": ("#DCFCE7", "#166534", "#4ADE80"),
        "missing": ("#FEF3C7", "#92400E", "#F59E0B"),
        "warning": ("#FFEDD5", "#9A3412", "#FB923C"),
        "waived": ("#E0E7FF", "#3730A3", "#818CF8"),
    }
    bg, fg, border = palette.get(status, ("#F1F5F9", "#334155", "#CBD5E1"))
    label = html.escape(evidence_status_label(status, lang))
    return (
        f'<span class="sp-pill" style="background:{bg};color:{fg};border-color:{border};">'
        f"<span>{label}</span>"
        f"</span>"
    )


def _format_message_payload_html(payload: dict[str, Any], lang: str) -> str:
    if not isinstance(payload, dict) or not payload:
        return ""
    chips: list[str] = []
    for key, val in payload.items():
        lbl = t(f"msg_key_{key}", lang)
        if lbl == f"msg_key_{key}":
            lbl = evidence_item_label(key, lang)
        if key == "scope_label":
            val_text = scope_label_text(str(val), lang)
        else:
            val_text = to_latin_digits(val)
        chips.append(
            f'<span class="sp-round-chip">{html.escape(lbl)}: '
            f'<span class="sp-num" dir="ltr">{html.escape(str(val_text))}</span></span>'
        )
    return f'<div class="sp-badge-row" style="margin-top:0.3rem;">{"".join(chips)}</div>'


def render_case_timeline(
    case_detail: dict[str, Any],
    *,
    lang: str = "en",
    project_name: str = "",
) -> None:
    import streamlit as st

    instruction = case_detail.get("instruction") or {}
    scope = case_detail.get("scope") or {}

    if instruction:
        st.subheader(t("tl_instruction_heading", lang))
        form_val = str(instruction.get("form", "unknown"))
        form_text = t(f"form_{form_val}", lang) if form_val in {"verbal", "written", "unknown"} else form_val
        rows_html = [
            (field_label("work", lang), html.escape(str(instruction.get("work") or "—")), False),
            (field_label("location", lang), html.escape(str(instruction.get("location") or "—")), False),
            (field_label("requester", lang), html.escape(str(instruction.get("requester") or "—")), False),
            (field_label("form", lang), html.escape(form_text), False),
            (field_label("requested_quantity", lang), _format_num(instruction.get("requested_quantity")), True),
            (field_label("installed_quantity", lang), _format_num(instruction.get("installed_quantity")), True),
            (field_label("boq_quantity", lang), _format_num(instruction.get("boq_quantity")), True),
            (field_label("deadline", lang), html.escape(to_latin_digits(instruction.get("deadline") or "—")), False),
        ]
        table_body = "".join(
            f"<tr>"
            f"<td><strong>{html.escape(label)}</strong></td>"
            f'<td class="{"sp-num-cell sp-num" if is_num else ""}" {"dir=\"ltr\"" if is_num else ""}>{val}</td>'
            f"</tr>"
            for label, val, is_num in rows_html
        )
        st.markdown(
            f'<div class="sp-table-wrap sp-enter">'
            f'<table class="sp-table">'
            f"<thead><tr><th>{html.escape(t('tbl_field', lang))}</th><th>{html.escape(t('tbl_value', lang))}</th></tr></thead>"
            f"<tbody>{table_body}</tbody>"
            f"</table></div>",
            unsafe_allow_html=True,
        )

        confidences = instruction.get("field_confidences") or {}
        if confidences:
            bars = "".join(
                confidence_bar_html(score, field_label(fname, lang), lang)
                for fname, score in confidences.items()
            )
            st.markdown(
                f'<div class="sp-card sp-enter">'
                f'<div class="sp-card-title">{html.escape(t("tl_field_confidence", lang))}</div>'
                f'<div class="sp-conf-grid">{bars}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    if scope:
        st.subheader(t("tl_scope_heading", lang))
        scope_text = scope_label_text(str(scope.get("scope_label", "-")), lang)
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
        scope_bar = confidence_bar_html(scope.get("confidence"), t("tl_scope_confidence", lang), lang)
        rationale = html.escape(str(scope.get("rationale") or ""))
        st.markdown(
            f'<div class="sp-card sp-enter">'
            f'<div class="sp-badge-row">'
            f'<span class="sp-round-chip">{html.escape(scope_text)}</span>'
            f"</div>"
            f"{scope_bar}"
            f'<div class="sp-badge-row"><strong>{html.escape(t("tl_cited_clauses", lang))}:</strong> {clauses_html}</div>'
            f'<div class="sp-badge-row"><strong>{html.escape(t("tl_cited_boq", lang))}:</strong> {boq_html}</div>'
            f'<p style="margin:0.55rem 0 0 0;"><strong>{html.escape(t("tl_rationale", lang))}:</strong> {rationale}</p>'
            f"</div>",
            unsafe_allow_html=True,
        )

    warnings = collect_case_warnings(case_detail)
    if warnings:
        st.subheader(t("tl_warnings_heading", lang))
        for warning in warnings:
            st.warning(_localize_warning(warning, lang))

    st.subheader(t("tl_evidence_heading", lang))
    evidence_rows = format_evidence_rows(case_detail.get("evidence") or [])
    if evidence_rows:
        ev_body_parts: list[str] = []
        for row in evidence_rows:
            item_label = evidence_item_label(row["evidence_id"], lang)
            src_raw = row["source"]
            src_html = (
                mono_span(src_raw)
                if _CLAUSE_OR_BOQ_RE.match(src_raw)
                else html.escape(evidence_source_label(src_raw, lang))
            )
            detail_text = _localize_detail(row["detail"], lang, evidence_id=row["evidence_id"])
            ev_body_parts.append(
                f"<tr>"
                f"<td><strong>{html.escape(item_label)}</strong></td>"
                f"<td>{src_html}</td>"
                f"<td>{_evidence_badge_html(row['status'], lang)}</td>"
                f"<td>{html.escape(detail_text)}</td>"
                f"</tr>"
            )
        st.markdown(
            f'<div class="sp-table-wrap sp-enter">'
            f'<table class="sp-table">'
            f"<thead><tr>"
            f"<th>{html.escape(t('tbl_ev_item', lang))}</th>"
            f"<th>{html.escape(t('tbl_ev_source', lang))}</th>"
            f"<th>{html.escape(t('tbl_ev_status', lang))}</th>"
            f"<th>{html.escape(t('tbl_ev_detail', lang))}</th>"
            f"</tr></thead>"
            f"<tbody>{''.join(ev_body_parts)}</tbody>"
            f"</table></div>",
            unsafe_allow_html=True,
        )
    else:
        st.info(t("tl_no_evidence", lang))

    drafts = case_detail.get("drafts") or ([case_detail["draft"]] if case_detail.get("draft") else [])
    if drafts:
        st.subheader(t("tl_drafts_heading", lang))
        for draft in drafts:
            ver = to_latin_digits(draft.get("version", 1))
            title = str(draft.get("title", "Variation Request"))
            with st.expander(f"v{ver} — {title}"):
                st.markdown(draft.get("body_markdown", ""))

    st.subheader(t("tl_audit_heading", lang))
    timeline = format_audit_timeline(case_detail.get("audit_events") or [])
    if not timeline:
        st.info(t("tl_no_audit", lang))
    for entry in timeline:
        blocked_html = (
            f' <span class="sp-pill" style="background:#FEE2E2;color:#991B1B;border-color:#FCA5A5;">'
            f'{html.escape(t("tl_blocked_tag", lang))}</span>'
            if entry["blocked"]
            else ""
        )
        action_text = html.escape(audit_action_label(entry["action"], lang))
        actor_text = html.escape(role_label(entry["actor_role"], lang))
        from_label = status_label(entry["from_status"] or "START", lang)
        to_pill = status_pill_html(entry["to_status"], lang) if entry["to_status"] else ""
        transition_html = (
            f'<span style="color:#64748B;font-size:0.82rem;">{html.escape(from_label)} &rarr;</span> {to_pill}'
            if entry["to_status"]
            else ""
        )
        reason_html = (
            f'<div style="margin-top:0.25rem;color:#475569;font-size:0.84rem;">'
            f'{html.escape(to_latin_digits(entry["reason"]))}</div>'
            if entry["reason"]
            else ""
        )
        diff_html = ""
        if entry["override_diff"]:
            diff = entry["override_diff"]
            diff_text = t(
                "tl_ai_vs_qs",
                lang,
                orig=scope_label_text(str(diff["original_scope"]), lang),
                new=scope_label_text(str(diff["new_scope"]), lang),
                reason=to_latin_digits(diff["reason"]),
            )
            diff_html = f'<div style="margin-top:0.25rem;color:#334155;font-size:0.82rem;">{html.escape(diff_text)}</div>'

        st.markdown(
            f'<div class="sp-audit-item sp-enter">'
            f'<div class="sp-badge-row">'
            f"<strong>{action_text}</strong>"
            f'<span class="sp-round-chip">{actor_text}</span>'
            f"{transition_html}{blocked_html}"
            f"</div>"
            f"{reason_html}{diff_html}"
            f"</div>",
            unsafe_allow_html=True,
        )

    messages = case_detail.get("messages") or []
    with st.expander(t("tl_messages_heading", lang), expanded=False):
        if not messages:
            st.info(t("tl_no_messages", lang))
        for message in messages:
            rnd = to_latin_digits(message.get("round_num", 0))
            sender = html.escape(agent_name_label(str(message.get("sender", "")), lang))
            recipient = html.escape(agent_name_label(str(message.get("recipient", "")), lang))
            mtype = html.escape(message_type_label(str(message.get("message_type", "")), lang))
            payload_html = _format_message_payload_html(message.get("payload_json") or {}, lang)
            st.markdown(
                f'<div class="sp-audit-item">'
                f'<div class="sp-badge-row">'
                f'<span class="sp-round-chip sp-num" dir="ltr">R{rnd}</span>'
                f"<strong>{mtype}</strong>"
                f'<span style="color:#64748B;font-size:0.82rem;">{sender} &rarr; {recipient}</span>'
                f"</div>"
                f"{payload_html}"
                f"</div>",
                unsafe_allow_html=True,
            )
