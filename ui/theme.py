"""Visual tokens, single-stylesheet CSS builder, status pills, bars, and feedback helpers."""

from __future__ import annotations

import html
from typing import Any

from ui.i18n import (
    is_rtl,
    normalize_lang,
    role_label,
    status_label,
    t,
    to_latin_digits,
)

STATUS_META: dict[str, dict[str, str]] = {
    "RECEIVED": {"bg": "#F1F5F9", "fg": "#334155", "border": "#CBD5E1", "dot": "#64748B"},
    "NEEDS_INFO": {"bg": "#FEF3C7", "fg": "#92400E", "border": "#F59E0B", "dot": "#D97706"},
    "UNDER_REVIEW": {"bg": "#E0E7FF", "fg": "#3730A3", "border": "#818CF8", "dot": "#4F46E5"},
    "PM_APPROVAL": {"bg": "#F3E8FF", "fg": "#6B21A8", "border": "#C084FC", "dot": "#9333EA"},
    "SUBMITTED": {"bg": "#E0F2FE", "fg": "#075985", "border": "#38BDF8", "dot": "#0284C7"},
    "AWAITING_CLIENT": {"bg": "#CCFBF1", "fg": "#115E59", "border": "#2DD4BF", "dot": "#0D9488"},
    "CLOSED": {"bg": "#DCFCE7", "fg": "#166534", "border": "#4ADE80", "dot": "#16A34A"},
}

FLOW_STAGES: tuple[tuple[str, str], ...] = (
    ("NEEDS_INFO", "flow_NEEDS_INFO"),
    ("UNDER_REVIEW", "flow_UNDER_REVIEW"),
    ("PM_APPROVAL", "flow_PM_APPROVAL"),
    ("AWAITING_CLIENT", "flow_AWAITING_CLIENT"),
    ("CLOSED", "flow_CLOSED"),
)

_STATUS_TO_STAGE_INDEX = {
    "RECEIVED": 0,
    "NEEDS_INFO": 0,
    "UNDER_REVIEW": 1,
    "PM_APPROVAL": 2,
    "SUBMITTED": 3,
    "AWAITING_CLIENT": 3,
    "CLOSED": 4,
}


def mono_span(value: Any) -> str:
    safe = html.escape(to_latin_digits(value))
    return f'<span class="sp-mono" dir="ltr">{safe}</span>'


def status_pill_html(status: str, lang: str = "en", *, changed: bool = False) -> str:
    code = str(status or "RECEIVED")
    label = html.escape(status_label(code, lang))
    code_safe = html.escape(code)
    anim_cls = " sp-pill--changed" if changed else ""
    return (
        f'<span class="sp-pill sp-pill--{code_safe}{anim_cls}" data-status="{code_safe}">'
        f'<span class="sp-pill-dot" aria-hidden="true"></span>'
        f"<span>{label}</span>"
        f"</span>"
    )


def confidence_bar_html(value: float | None, label: str, lang: str = "en") -> str:
    numeric = 0.0 if value is None else max(0.0, min(1.0, float(value)))
    pct = int(round(numeric * 100))
    fill_class = "sp-conf-fill--high" if pct >= 75 else ("sp-conf-fill--mid" if pct >= 50 else "sp-conf-fill--low")
    safe_label = html.escape(str(label))
    return (
        f'<div class="sp-conf-row">'
        f'<div class="sp-conf-head">'
        f'<span class="sp-conf-label">{safe_label}</span>'
        f'<span class="sp-conf-pct sp-num" dir="ltr">{pct}%</span>'
        f"</div>"
        f'<div class="sp-conf-track" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" aria-valuemax="100">'
        f'<div class="sp-conf-fill {fill_class}" style="width: {pct}%;"></div>'
        f"</div>"
        f"</div>"
    )


def case_header_html(
    case_record: dict[str, Any],
    project_name: str,
    lang: str = "en",
    *,
    changed: bool = False,
) -> str:
    case_id = str(case_record.get("case_id", ""))
    project_id = str(case_record.get("project_id", ""))
    status = str(case_record.get("status", "RECEIVED"))
    auto_round = int(case_record.get("auto_round_count", 0) or 0)
    active_stage_idx = _STATUS_TO_STAGE_INDEX.get(status, 0)

    stepper_items: list[str] = []
    for idx, (_stage_code, stage_key) in enumerate(FLOW_STAGES):
        state_cls = "sp-step--done" if idx < active_stage_idx else ("sp-step--active" if idx == active_stage_idx else "sp-step--todo")
        step_num = to_latin_digits(idx + 1)
        stage_text = html.escape(t(stage_key, lang))
        stepper_items.append(
            f'<div class="sp-step {state_cls}">'
            f'<span class="sp-step-idx sp-num" dir="ltr">{step_num}</span>'
            f'<span class="sp-step-label">{stage_text}</span>'
            f"</div>"
        )

    proj_display = html.escape(project_name or project_id)
    round_label = html.escape(t("case_header_round", lang))
    project_lbl = html.escape(t("case_header_project", lang))
    flow_lbl = html.escape(t("case_header_flow", lang))
    pill_html = status_pill_html(status, lang, changed=changed)
    offline_chip = (
        f'<span class="sp-round-chip">{html.escape(t("offline_mode_chip", lang))}</span>'
        if str(case_record.get("ai_mode", "live")) == "offline" else ""
    )

    return (
        f'<div class="sp-case-header sp-enter">'
        f'<div class="sp-case-header-top">'
        f'<div class="sp-case-id-group">'
        f'<span class="sp-case-kicker">{project_lbl}: {proj_display} ({mono_span(project_id)})</span>'
        f'<h3 class="sp-case-title">{mono_span(case_id)}</h3>'
        f"</div>"
        f'<div class="sp-case-meta-group">'
        f"{offline_chip}"
        f'<span class="sp-round-chip">{round_label}: <span class="sp-num" dir="ltr">{auto_round}/3</span></span>'
        f"{pill_html}"
        f"</div>"
        f"</div>"
        f'<div class="sp-flow-label">{flow_lbl}</div>'
        f'<div class="sp-stepper">{"".join(stepper_items)}</div>'
        f"</div>"
    )


def workspace_header_html(
    role_code: str,
    project_name: str,
    project_id: str,
    cases: list[dict[str, Any]],
    lang: str = "en",
) -> str:
    title_key = {"SITE_ENGINEER": "eng_title", "QS": "qs_title", "PM": "pm_title"}[role_code]
    sub_key = {"SITE_ENGINEER": "eng_subtitle", "QS": "qs_subtitle", "PM": "pm_subtitle"}[role_code]

    total = len(cases)
    target_statuses = {
        "SITE_ENGINEER": {"NEEDS_INFO"},
        "QS": {"UNDER_REVIEW"},
        "PM": {"PM_APPROVAL"},
    }[role_code]
    action_count = sum(1 for item in cases if (item.get("case") or {}).get("status") in target_statuses)
    client_count = sum(1 for item in cases if (item.get("case") or {}).get("status") in {"SUBMITTED", "AWAITING_CLIENT"})

    return (
        f'<div class="sp-hero sp-enter">'
        f'<div class="sp-hero-main">'
        f'<div class="sp-hero-kicker">{html.escape(role_label(role_code, lang))} &middot; {html.escape(project_name or project_id)} {mono_span(project_id)}</div>'
        f'<h1 class="sp-hero-title">{html.escape(t(title_key, lang))}</h1>'
        f'<p class="sp-hero-sub">{html.escape(t(sub_key, lang))}</p>'
        f"</div>"
        f'<div class="sp-hero-stats">'
        f'<div class="sp-stat"><span class="sp-stat-val sp-num" dir="ltr">{total}</span><span class="sp-stat-lbl">{html.escape(t("workspace_cases_total", lang))}</span></div>'
        f'<div class="sp-stat sp-stat--accent"><span class="sp-stat-val sp-num" dir="ltr">{action_count}</span><span class="sp-stat-lbl">{html.escape(t("workspace_action_needed", lang))}</span></div>'
        f'<div class="sp-stat"><span class="sp-stat-val sp-num" dir="ltr">{client_count}</span><span class="sp-stat-lbl">{html.escape(t("workspace_in_client", lang))}</span></div>'
        f"</div>"
        f"</div>"
    )


def empty_state_html(title: str, body: str, hint: str = "") -> str:
    hint_html = f'<p class="sp-empty-hint">{html.escape(hint)}</p>' if hint else ""
    return (
        f'<div class="sp-empty sp-enter">'
        f'<div class="sp-empty-title">{html.escape(title)}</div>'
        f'<p class="sp-empty-body">{html.escape(body)}</p>'
        f"{hint_html}"
        f"</div>"
    )


def render_field_helper(text: str) -> None:
    import streamlit as st

    st.markdown(f'<p class="sp-helper">{html.escape(text)}</p>', unsafe_allow_html=True)


def render_ai_mode_notice(case_record: dict[str, Any] | None, lang: str = "en") -> None:
    """Explain when a case was assessed by the deterministic offline engine."""
    import streamlit as st

    if not case_record or str(case_record.get("ai_mode", "live")) != "offline":
        return
    st.info(t("offline_mode_notice", lang))


def track_status_change(case_id: str, current_status: str) -> bool:
    import streamlit as st

    prev_map = st.session_state.setdefault("sp_prev_statuses", {})
    prev_status = prev_map.get(case_id)
    prev_map[case_id] = current_status
    return prev_status is not None and prev_status != current_status


def set_feedback(
    kind: str,
    title: str = "",
    body: str = "",
    *,
    next_role: str | None = None,
    case_id: str | None = None,
    title_key: str | None = None,
    body_key: str | None = None,
    params: dict[str, Any] | None = None,
) -> None:
    import streamlit as st

    st.session_state["sp_feedback"] = {
        "kind": kind,
        "title": title,
        "body": body,
        "title_key": title_key,
        "body_key": body_key,
        "params": params or {},
        "next_role": next_role,
        "case_id": case_id,
    }


def _switch_role_callback(target_role: str) -> None:
    import streamlit as st

    st.session_state["sp_pending_role"] = target_role
    st.session_state.pop("sp_feedback", None)


def render_feedback_banner(lang: str) -> None:
    import streamlit as st

    feedback = st.session_state.get("sp_feedback")
    if not feedback:
        return

    kind = str(feedback.get("kind", "info"))
    params = feedback.get("params") or {}
    raw_title = t(feedback["title_key"], lang, **params) if feedback.get("title_key") else str(feedback.get("title", ""))
    raw_body = t(feedback["body_key"], lang, **params) if feedback.get("body_key") else str(feedback.get("body", ""))
    title = html.escape(raw_title)
    body = html.escape(raw_body)
    next_role = feedback.get("next_role")

    st.markdown(
        f'<div class="sp-banner sp-banner--{html.escape(kind)} sp-enter">'
        f'<div class="sp-banner-title">{title}</div>'
        f'<div class="sp-banner-body">{body}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )
    if next_role:
        btn_label = t("open_in_role_btn", lang, role=role_label(next_role, lang))
        st.button(
            btn_label,
            key="sp_handoff_role_btn",
            type="secondary",
            on_click=_switch_role_callback,
            args=(next_role,),
        )


def build_stylesheet(lang: str = "en") -> str:
    norm = normalize_lang(lang)
    rtl = is_rtl(norm)
    direction = "rtl" if rtl else "ltr"
    align = "right" if rtl else "left"
    bar_origin = "right center" if rtl else "left center"
    body_font = (
        "'IBM Plex Sans Arabic', 'Inter', system-ui, sans-serif"
        if rtl
        else "'Inter', 'IBM Plex Sans Arabic', system-ui, sans-serif"
    )

    status_rules = "\n".join(
        f"""
        .sp-pill--{code} {{
            background: {meta["bg"]};
            color: {meta["fg"]};
            border-color: {meta["border"]};
        }}
        .sp-pill--{code} .sp-pill-dot {{
            background: {meta["dot"]};
        }}
        """
        for code, meta in STATUS_META.items()
    )

    rtl_rules = """
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stSidebar"],
        [data-testid="stMainBlockContainer"],
        [data-testid="stHeading"],
        [data-testid="stHeadingWithActionElements"],
        [data-testid="stAlert"],
        .stMarkdown,
        .stTextInput,
        .stTextArea,
        .stSelectbox,
        .stMultiSelect,
        .stNumberInput,
        .stFileUploader,
        .stExpander,
        h1, h2, h3, h4 {
            direction: rtl;
            text-align: right;
        }
        [data-testid="stHeadingWithActionElements"] {
            justify-content: flex-start;
            width: 100%;
        }
        .st-key-selected_project_id [role="group"],
        .st-key-selected_project_id input[role="combobox"],
        [data-testid="stSidebar"] [data-testid="stSelectbox"] [role="group"],
        [data-testid="stSidebar"] [data-testid="stSelectbox"] input[role="combobox"],
        [data-testid="stSidebar"] [data-baseweb="select"],
        [data-testid="stSidebar"] [data-baseweb="select"] * {
            direction: ltr !important;
            text-align: left !important;
            text-overflow: ellipsis;
            unicode-bidi: plaintext;
        }
        [data-testid="stSidebar"] .stRadio label,
        [data-testid="stSidebar"] .stSelectbox label,
        [data-testid="stSidebar"] .stExpander summary {
            text-align: right;
        }
        .sp-table th,
        .sp-table td {
            text-align: right;
        }
        .sp-table td.sp-num-cell,
        .sp-table th.sp-num-cell {
            text-align: left;
        }
    """ if rtl else """
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stSidebar"] {
            direction: ltr;
            text-align: left;
        }
        .sp-table td.sp-num-cell,
        .sp-table th.sp-num-cell {
            text-align: right;
        }
    """

    return f"""
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {{
    --sp-accent: #C2410C;
    --sp-accent-hover: #9A3412;
    --sp-accent-soft: #FFF7ED;
    --sp-accent-border: #FDBA74;
    --sp-bg: #F8FAFC;
    --sp-surface: #FFFFFF;
    --sp-surface-muted: #F1F5F9;
    --sp-border: #E2E8F0;
    --sp-text: #0F172A;
    --sp-text-muted: #475569;
    --sp-text-subtle: #64748B;
    --sp-sidebar-bg: #0F172A;
    --sp-sidebar-surface: #1E293B;
    --sp-sidebar-border: #334155;
    --sp-sidebar-text: #F8FAFC;
    --sp-sidebar-muted: #CBD5E1;
}}

html, body, .stApp {{
    font-family: {body_font};
    color: var(--sp-text);
    background-color: var(--sp-bg);
    direction: {direction};
    text-align: {align};
}}

[data-testid="stAppViewContainer"] {{
    background-color: var(--sp-bg);
}}

[data-testid="stMainBlockContainer"],
.stMainBlockContainer {{
    max-width: 1180px;
    padding-top: 4.5rem !important;
    padding-bottom: 3rem;
}}

h1, h2, h3, h4,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3, .stMarkdown h4 {{
    color: var(--sp-text) !important;
    font-family: {body_font};
    letter-spacing: -0.015em;
}}

h1, .stMarkdown h1 {{ font-size: 1.65rem; font-weight: 700; line-height: 1.25; margin: 0 0 0.35rem 0; }}
h2, .stMarkdown h2 {{ font-size: 1.22rem; font-weight: 600; line-height: 1.3; margin: 1.1rem 0 0.5rem 0; }}
h3, .stMarkdown h3 {{ font-size: 1.02rem; font-weight: 600; line-height: 1.35; margin: 0.75rem 0 0.35rem 0; }}

/* Dark slate sidebar */
[data-testid="stSidebar"] {{
    background: linear-gradient(180deg, #0F172A 0%, #111C33 100%);
    border-inline-end: 1px solid var(--sp-sidebar-border);
}}

[data-testid="stSidebar"] *,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] span {{
    color: var(--sp-sidebar-text);
}}

[data-testid="stSidebar"] [data-baseweb="select"] > div,
[data-testid="stSidebar"] input,
[data-testid="stSidebar"] textarea {{
    background-color: var(--sp-sidebar-surface) !important;
    border-color: var(--sp-sidebar-border) !important;
    color: var(--sp-sidebar-text) !important;
}}

[data-testid="stSidebar"] .stExpander {{
    background-color: rgba(30, 41, 59, 0.72);
    border: 1px solid var(--sp-sidebar-border);
    border-radius: 10px;
}}

[data-testid="stSidebar"] .sp-helper {{
    color: var(--sp-sidebar-muted);
}}

.sp-brand {{
    padding: 0.35rem 0.2rem 0.85rem 0.2rem;
    border-bottom: 1px solid var(--sp-sidebar-border);
    margin-bottom: 0.85rem;
}}
.sp-brand-name {{
    font-size: 1.25rem;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.02em;
}}
.sp-brand-tag {{
    font-size: 0.8rem;
    color: var(--sp-sidebar-muted);
    margin-top: 0.15rem;
}}

/* Cards and containers */
[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--sp-surface);
    border: 1px solid var(--sp-border) !important;
    border-radius: 12px !important;
    padding: 0.35rem 0.45rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
}}

[data-testid="stVerticalBlockBorderWrapper"]:hover {{
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06);
}}

.sp-card {{
    background: var(--sp-surface);
    border: 1px solid var(--sp-border);
    border-radius: 12px;
    padding: 1.05rem 1.2rem;
    margin-bottom: 0.85rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    transition: transform 160ms ease, box-shadow 160ms ease;
}}

.sp-card:hover {{
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06);
}}

.sp-card-title {{
    font-size: 0.95rem;
    font-weight: 600;
    color: var(--sp-text);
    margin-bottom: 0.65rem;
}}

/* Buttons */
.stButton > button,
.stDownloadButton > button {{
    border-radius: 8px;
    font-weight: 600;
    transition: transform 150ms ease, box-shadow 150ms ease, background-color 150ms ease;
}}

.stButton > button:hover,
.stDownloadButton > button:hover {{
    transform: translateY(-1px);
    box-shadow: 0 4px 10px rgba(15, 23, 42, 0.09);
}}

.stButton > button[kind="primary"] {{
    background-color: var(--sp-accent) !important;
    border-color: var(--sp-accent) !important;
    color: #FFFFFF !important;
}}

.stButton > button[kind="primary"]:hover {{
    background-color: var(--sp-accent-hover) !important;
    border-color: var(--sp-accent-hover) !important;
}}

/* Hero header */
.sp-hero {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    background: var(--sp-surface);
    border: 1px solid var(--sp-border);
    border-radius: 14px;
    padding: 1.15rem 1.35rem;
    margin-bottom: 1rem;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
}}

.sp-hero-kicker {{
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--sp-accent);
    margin-bottom: 0.25rem;
}}

.sp-hero-title {{
    font-size: 1.55rem;
    font-weight: 700;
    color: var(--sp-text);
    margin: 0 0 0.2rem 0;
}}

.sp-hero-sub {{
    font-size: 0.9rem;
    color: var(--sp-text-muted);
    margin: 0;
}}

.sp-hero-stats {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.65rem;
}}

.sp-stat {{
    min-width: 96px;
    background: var(--sp-bg);
    border: 1px solid var(--sp-border);
    border-radius: 10px;
    padding: 0.55rem 0.8rem;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
}}

.sp-stat--accent {{
    background: var(--sp-accent-soft);
    border-color: var(--sp-accent-border);
}}

.sp-stat-val {{
    font-size: 1.2rem;
    font-weight: 700;
    color: var(--sp-text);
}}

.sp-stat-lbl {{
    font-size: 0.74rem;
    color: var(--sp-text-subtle);
}}

/* Case header + stepper */
.sp-case-header {{
    background: var(--sp-surface);
    border: 1px solid var(--sp-border);
    border-radius: 12px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.9rem;
}}

.sp-case-header-top {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 0.75rem;
}}

.sp-case-kicker {{
    font-size: 0.8rem;
    color: var(--sp-text-subtle);
    display: block;
    margin-bottom: 0.15rem;
}}

.sp-case-title {{
    margin: 0;
    font-size: 1.12rem;
    font-weight: 700;
    color: var(--sp-text);
}}

.sp-case-meta-group {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
}}

.sp-round-chip {{
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--sp-text-muted);
    background: var(--sp-surface-muted);
    border: 1px solid var(--sp-border);
    border-radius: 999px;
    padding: 0.24rem 0.65rem;
}}

.sp-flow-label {{
    font-size: 0.75rem;
    font-weight: 600;
    color: var(--sp-text-subtle);
    margin: 0.8rem 0 0.4rem 0;
}}

.sp-stepper {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
}}

.sp-step {{
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.3rem 0.65rem;
    border-radius: 8px;
    font-size: 0.78rem;
    border: 1px solid var(--sp-border);
    background: var(--sp-bg);
    color: var(--sp-text-subtle);
}}

.sp-step--done {{
    background: #F0FDF4;
    border-color: #BBF7D0;
    color: #166534;
}}

.sp-step--active {{
    background: var(--sp-accent-soft);
    border-color: var(--sp-accent);
    color: var(--sp-accent);
    font-weight: 600;
}}

.sp-step-idx {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.2rem;
    height: 1.2rem;
    border-radius: 999px;
    background: rgba(15, 23, 42, 0.08);
    font-size: 0.72rem;
    font-weight: 700;
}}

/* Status pills */
.sp-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.25rem 0.68rem;
    border-radius: 999px;
    border: 1px solid transparent;
    font-size: 0.78rem;
    font-weight: 600;
    line-height: 1.2;
    transition: background-color 220ms ease, color 220ms ease, border-color 220ms ease;
}}

.sp-pill-dot {{
    width: 7px;
    height: 7px;
    border-radius: 999px;
    display: inline-block;
}}

.sp-pill-code {{
    font-size: 0.7rem;
    opacity: 0.85;
}}

.sp-pill--changed {{
    animation: sp-pill-change 0.65s ease-out 1;
}}

{status_rules}

/* Monospace & tabular numbers */
.sp-mono {{
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.85em;
    direction: ltr;
    unicode-bidi: isolate;
    background: var(--sp-surface-muted);
    color: var(--sp-text);
    padding: 0.08rem 0.35rem;
    border-radius: 5px;
}}

.sp-num {{
    font-variant-numeric: tabular-nums;
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    direction: ltr;
    unicode-bidi: isolate;
}}

/* Tables */
.sp-table-wrap {{
    width: 100%;
    overflow-x: auto;
    border: 1px solid var(--sp-border);
    border-radius: 10px;
    background: var(--sp-surface);
}}

.sp-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.86rem;
}}

.sp-table th {{
    background: var(--sp-surface-muted);
    color: var(--sp-text-muted);
    font-weight: 600;
    font-size: 0.78rem;
    padding: 0.6rem 0.75rem;
    border-bottom: 1px solid var(--sp-border);
}}

.sp-table td {{
    padding: 0.58rem 0.75rem;
    border-bottom: 1px solid var(--sp-border);
    color: var(--sp-text);
    vertical-align: top;
}}

.sp-table tr:last-child td {{
    border-bottom: none;
}}

/* Confidence bars */
.sp-conf-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 0.65rem 1rem;
    margin-top: 0.5rem;
}}

.sp-conf-row {{
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
}}

.sp-conf-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 0.8rem;
}}

.sp-conf-label {{
    color: var(--sp-text-muted);
    font-weight: 500;
}}

.sp-conf-pct {{
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--sp-text);
}}

.sp-conf-track {{
    width: 100%;
    height: 8px;
    background: var(--sp-surface-muted);
    border-radius: 999px;
    overflow: hidden;
}}

.sp-conf-fill {{
    height: 100%;
    border-radius: 999px;
    transform-origin: {bar_origin};
    animation: sp-bar-fill 0.55s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}}

.sp-conf-fill--high {{ background: #16A34A; }}
.sp-conf-fill--mid {{ background: #D97706; }}
.sp-conf-fill--low {{ background: #DC2626; }}

/* Empty states, helpers & feedback banners */
.sp-empty {{
    background: var(--sp-surface);
    border: 1px dashed #CBD5E1;
    border-radius: 12px;
    padding: 1.6rem 1.4rem;
    text-align: center;
    margin: 0.65rem 0;
}}

.sp-empty-title {{
    font-size: 1.02rem;
    font-weight: 600;
    color: var(--sp-text);
    margin-bottom: 0.35rem;
}}

.sp-empty-body {{
    font-size: 0.9rem;
    color: var(--sp-text-muted);
    margin: 0 auto 0.35rem auto;
    max-width: 560px;
}}

.sp-empty-hint {{
    font-size: 0.8rem;
    color: var(--sp-text-subtle);
    margin: 0;
}}

.sp-helper {{
    font-size: 0.78rem;
    color: var(--sp-text-subtle);
    margin: -0.25rem 0 0.65rem 0;
    line-height: 1.35;
}}

.sp-banner {{
    border-radius: 10px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.85rem;
    border: 1px solid var(--sp-border);
}}

.sp-banner--success {{ background: #F0FDF4; border-color: #86EFAC; color: #14532D; }}
.sp-banner--info {{ background: #EFF6FF; border-color: #93C5FD; color: #1E3A8A; }}
.sp-banner--warning {{ background: #FFFBEB; border-color: #FCD34D; color: #78350F; }}

.sp-banner-title {{ font-weight: 700; font-size: 0.94rem; margin-bottom: 0.15rem; }}
.sp-banner-body {{ font-size: 0.86rem; }}

.sp-badge-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    align-items: center;
    margin: 0.35rem 0;
}}

.sp-audit-item {{
    padding: 0.65rem 0.85rem;
    border: 1px solid var(--sp-border);
    border-radius: 9px;
    background: var(--sp-surface);
    margin-bottom: 0.5rem;
}}

/* Non-looping subtle animations */
.sp-enter {{
    animation: sp-enter 0.26s ease-out 1;
}}

@keyframes sp-enter {{
    from {{ opacity: 0; transform: translateY(6px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}

@keyframes sp-pill-change {{
    0% {{ transform: scale(1); box-shadow: 0 0 0 0 rgba(194, 65, 12, 0.35); }}
    45% {{ transform: scale(1.04); box-shadow: 0 0 0 6px rgba(194, 65, 12, 0.12); }}
    100% {{ transform: scale(1); box-shadow: 0 0 0 0 rgba(194, 65, 12, 0); }}
}}

@keyframes sp-bar-fill {{
    from {{ transform: scaleX(0); }}
    to {{ transform: scaleX(1); }}
}}

@media (prefers-reduced-motion: reduce) {{
    .sp-enter, .sp-pill--changed, .sp-conf-fill {{
        animation: none !important;
    }}
    [data-testid="stVerticalBlockBorderWrapper"], .sp-card, .stButton > button {{
        transition: none !important;
    }}
}}

@media (max-width: 1180px) {{
    [data-testid="stMainBlockContainer"] {{
        padding-left: 1rem;
        padding-right: 1rem;
    }}
    .sp-hero {{
        padding: 0.95rem 1rem;
    }}
    .sp-step {{
        font-size: 0.74rem;
        padding: 0.24rem 0.5rem;
    }}
}}

{rtl_rules}
"""


def inject_stylesheet(lang: str = "en") -> None:
    import streamlit as st

    st.markdown(f"<style>{build_stylesheet(lang)}</style>", unsafe_allow_html=True)
