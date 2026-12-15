"""Site Engineer view: 4-modality intake, transcript editor, NEEDS_INFO form, and read-only tracker."""

from __future__ import annotations

import html
import json
from typing import Any

from ui.components.case_timeline import render_case_timeline
from ui.i18n import (
    modality_label,
    scope_label_text,
    t,
    to_latin_digits,
)
from ui.theme import (
    case_header_html,
    empty_state_html,
    mono_span,
    render_feedback_banner,
    render_field_helper,
    set_feedback,
    status_pill_html,
    track_status_change,
    workspace_header_html,
)

MODALITIES = ("TEXT", "VOICE", "PHOTO_CAPTION", "SITE_REPORT")


def engineer_can_respond(case_record: dict[str, Any]) -> bool:
    return case_record.get("status") == "NEEDS_INFO"


def build_intake_request(
    project_id: str,
    modality: str,
    *,
    raw_text: str | None = None,
    transcript_text: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "project_id": project_id,
        "actor_role": "SITE_ENGINEER",
        "modality": modality,
    }
    if raw_text:
        payload["raw_text"] = raw_text
    if transcript_text:
        payload["transcript_text"] = transcript_text
    return payload


def build_needs_info_request(
    *,
    requester: str = "",
    installed_quantity: str | float | None = None,
    location: str = "",
    additional_text: str = "",
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if requester.strip():
        updates["requester"] = requester.strip()
    if installed_quantity not in (None, ""):
        updates["installed_quantity"] = float(installed_quantity)
    if location.strip():
        updates["location"] = location.strip()
    return {
        "actor_role": "SITE_ENGINEER",
        "structured_updates": updates,
        "additional_text": additional_text.strip() or None,
    }


def _handle_intake_success(res: dict[str, Any], lang: str) -> None:
    import streamlit as st

    case_record = res["case"]
    case_id = case_record["case_id"]
    status = case_record["status"]
    st.session_state["eng_selected_case_id"] = case_id
    if status == "UNDER_REVIEW":
        set_feedback(
            "success",
            t("eng_submitted_title", lang, case_id=case_id),
            t("eng_submitted_under_review", lang),
            next_role="QS",
            case_id=case_id,
        )
    else:
        set_feedback(
            "info",
            t("eng_submitted_title", lang, case_id=case_id),
            t("eng_submitted_needs_info", lang),
            case_id=case_id,
        )
    st.rerun()


def _render_intake_panel(api_client, project_id: str, lang: str) -> None:
    import streamlit as st

    with st.container(border=True):
        st.subheader(t("eng_intake_heading", lang))
        modality = st.selectbox(
            t("eng_modality_label", lang),
            MODALITIES,
            format_func=lambda m: modality_label(m, lang),
            key="eng_modality",
        )
        render_field_helper(t("eng_modality_help", lang))

        if modality == "TEXT":
            raw_text = st.text_area(t("eng_raw_text_label", lang), key="eng_raw_text")
            render_field_helper(t("eng_raw_text_help", lang))
            if st.button(t("eng_submit_text_btn", lang), key="eng_submit_text", type="primary"):
                if not raw_text.strip():
                    st.error(t("eng_text_required_err", lang))
                else:
                    try:
                        res = api_client.submit_case(build_intake_request(project_id, "TEXT", raw_text=raw_text))
                        _handle_intake_success(res, lang)
                    except Exception as exc:
                        st.error(str(exc))

        elif modality == "VOICE":
            audio_file = st.file_uploader(
                t("eng_voice_file_label", lang),
                type=["wav", "mp3", "m4a", "ogg"],
                key="eng_voice_file",
            )
            render_field_helper(t("eng_voice_file_help", lang))
            if audio_file is not None and st.button(t("eng_transcribe_btn", lang), key="eng_transcribe_btn"):
                try:
                    transcript = api_client.transcribe_voice(audio_file.getvalue(), audio_file.name)
                    st.session_state["eng_transcript"] = transcript.get("transcript", "")
                    st.info(t("eng_detected_lang", lang, lang=transcript.get("detected_language", "unknown")))
                except Exception as exc:
                    st.error(str(exc))
            edited = st.text_area(
                t("eng_transcript_label", lang),
                value=st.session_state.get("eng_transcript", ""),
                key="eng_transcript_editor",
            )
            render_field_helper(t("eng_transcript_help", lang))
            if st.button(t("eng_submit_voice_btn", lang), key="eng_submit_voice", type="primary"):
                if not edited.strip():
                    st.error(t("eng_transcript_required_err", lang))
                else:
                    try:
                        res = api_client.submit_case(build_intake_request(project_id, "VOICE", transcript_text=edited))
                        _handle_intake_success(res, lang)
                    except Exception as exc:
                        st.error(str(exc))

        elif modality == "PHOTO_CAPTION":
            photo_file = st.file_uploader(
                t("eng_photo_file_label", lang),
                type=["jpg", "jpeg", "png", "webp"],
                key="eng_photo_file",
            )
            render_field_helper(t("eng_photo_file_help", lang))
            caption = st.text_area(t("eng_photo_caption_label", lang), key="eng_photo_caption")
            render_field_helper(t("eng_photo_caption_help", lang))
            if st.button(t("eng_submit_photo_btn", lang), key="eng_submit_photo", type="primary"):
                if not caption.strip():
                    st.error(t("eng_caption_required_err", lang))
                else:
                    try:
                        files = {"photo": (photo_file.name, photo_file.getvalue())} if photo_file is not None else None
                        res = api_client.submit_case(
                            build_intake_request(project_id, "PHOTO_CAPTION", raw_text=caption),
                            files=files,
                        )
                        _handle_intake_success(res, lang)
                    except Exception as exc:
                        st.error(str(exc))

        else:
            report_file = st.file_uploader(
                t("eng_report_file_label", lang),
                type=["pdf", "txt"],
                key="eng_report_file",
            )
            render_field_helper(t("eng_report_file_help", lang))
            if st.button(t("eng_submit_report_btn", lang), key="eng_submit_report", type="primary"):
                if report_file is None:
                    st.error(t("eng_report_required_err", lang))
                else:
                    try:
                        res = api_client.submit_case(
                            build_intake_request(project_id, "SITE_REPORT"),
                            files={"report": (report_file.name, report_file.getvalue())},
                        )
                        _handle_intake_success(res, lang)
                    except Exception as exc:
                        st.error(str(exc))


def _render_needs_info_form(api_client, case_detail: dict[str, Any], lang: str) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    prompts = case_record.get("needs_info_prompts") or []

    with st.container(border=True):
        st.subheader(t("eng_needs_info_heading", lang))
        prompt_chips = " ".join(mono_span(p) for p in prompts) if prompts else html.escape("—")
        st.markdown(
            f'<div class="sp-badge-row"><strong>{html.escape(t("eng_needs_info_prompts_label", lang))}:</strong> {prompt_chips}</div>',
            unsafe_allow_html=True,
        )

        col1, col2 = st.columns(2)
        with col1:
            requester = st.text_input(t("eng_ni_requester_label", lang), key=f"ni_req_{case_id}")
            render_field_helper(t("eng_ni_requester_help", lang))
        with col2:
            installed_qty = st.text_input(t("eng_ni_qty_label", lang), key=f"ni_qty_{case_id}")
            render_field_helper(t("eng_ni_qty_help", lang))

        additional_text = st.text_area(t("eng_ni_text_label", lang), key=f"ni_txt_{case_id}")
        render_field_helper(t("eng_ni_text_help", lang))
        photo = st.file_uploader(
            t("eng_ni_photo_label", lang),
            type=["jpg", "jpeg", "png", "webp"],
            key=f"ni_photo_{case_id}",
        )
        render_field_helper(t("eng_ni_photo_help", lang))

        if st.button(t("eng_ni_submit_btn", lang), key=f"ni_submit_{case_id}", type="primary"):
            try:
                payload = build_needs_info_request(
                    requester=requester,
                    installed_quantity=installed_qty,
                    additional_text=additional_text,
                )
                if photo is not None:
                    form_data = {
                        "actor_role": payload["actor_role"],
                        "structured_updates": json.dumps(payload["structured_updates"]),
                        "additional_text": payload["additional_text"] or "",
                    }
                    res = api_client.submit_needs_info(
                        case_id, form_data, files={"photo": (photo.name, photo.getvalue())},
                    )
                else:
                    res = api_client.submit_needs_info(case_id, payload)
                updated_case = res["case"]
                if updated_case["status"] == "UNDER_REVIEW":
                    set_feedback(
                        "success",
                        t("eng_ni_response_title", lang, case_id=case_id),
                        t("eng_ni_response_under_review", lang),
                        next_role="QS",
                        case_id=case_id,
                    )
                else:
                    set_feedback(
                        "info",
                        t("eng_ni_response_title", lang, case_id=case_id),
                        t(
                            "eng_ni_response_still_needs",
                            lang,
                            round=updated_case.get("auto_round_count", 0),
                        ),
                        case_id=case_id,
                    )
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


def render_engineer_view(
    api_client,
    project_id: str,
    *,
    lang: str = "en",
    project_name: str = "",
) -> None:
    import streamlit as st

    cases = api_client.list_cases(project_id)
    st.markdown(
        workspace_header_html("SITE_ENGINEER", project_name, project_id, cases, lang),
        unsafe_allow_html=True,
    )
    render_feedback_banner(lang)

    _render_intake_panel(api_client, project_id, lang)

    st.subheader(t("eng_cases_heading", lang))
    if not cases:
        st.markdown(
            empty_state_html(
                t("eng_empty_title", lang),
                t("eng_empty_body", lang),
                t("eng_empty_hint", lang),
            ),
            unsafe_allow_html=True,
        )
        return

    register_rows = []
    for item in reversed(cases):
        crec = item["case"]
        instr = item.get("instruction") or {}
        scope = item.get("scope") or {}
        work_preview = str(instr.get("work") or crec.get("raw_input_text") or "")[:64]
        register_rows.append(
            f"<tr>"
            f"<td>{mono_span(crec['case_id'])}</td>"
            f"<td>{html.escape(work_preview)}</td>"
            f"<td>{html.escape(scope_label_text(str(scope.get('scope_label', '-')), lang))}</td>"
            f"<td>{status_pill_html(crec['status'], lang)}</td>"
            f'<td class="sp-num-cell sp-num" dir="ltr">{to_latin_digits(crec.get("auto_round_count", 0))}/3</td>'
            f"</tr>"
        )
    st.markdown(
        f'<div class="sp-table-wrap sp-enter" style="margin-bottom:0.85rem;">'
        f'<table class="sp-table"><thead><tr>'
        f"<th>{html.escape(t('tbl_case_id', lang))}</th>"
        f"<th>{html.escape(t('tbl_work', lang))}</th>"
        f"<th>{html.escape(t('tbl_scope', lang))}</th>"
        f"<th>{html.escape(t('tbl_status', lang))}</th>"
        f'<th class="sp-num-cell">{html.escape(t("tbl_round", lang))}</th>'
        f"</tr></thead><tbody>{''.join(register_rows)}</tbody></table></div>",
        unsafe_allow_html=True,
    )

    ordered_cases = list(reversed(cases))
    case_ids = [item["case"]["case_id"] for item in ordered_cases]
    case_map = {item["case"]["case_id"]: item for item in ordered_cases}
    if st.session_state.get("eng_selected_case_id") not in case_ids:
        st.session_state["eng_selected_case_id"] = case_ids[0]

    selected_id = st.selectbox(
        t("eng_select_case_label", lang),
        case_ids,
        format_func=lambda cid: f"{cid} — {case_map[cid]['case']['status']}",
        key="eng_selected_case_id",
    )
    render_field_helper(t("eng_select_case_help", lang))

    case_detail = case_map[selected_id]
    case_record = case_detail["case"]
    changed = track_status_change(selected_id, case_record["status"])
    st.markdown(
        case_header_html(case_record, project_name, lang, changed=changed),
        unsafe_allow_html=True,
    )
    if engineer_can_respond(case_record):
        _render_needs_info_form(api_client, case_detail, lang)
    else:
        st.info(t("eng_readonly_notice", lang))
    render_case_timeline(case_detail, lang=lang, project_name=project_name)
