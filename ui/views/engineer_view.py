"""Site Engineer view: 4-modality intake, transcript editor, NEEDS_INFO form, and read-only tracker."""

from __future__ import annotations

import html
import json
from typing import Any

import httpx

from ui.components.case_timeline import render_case_timeline
from ui.i18n import (
    evidence_item_label,
    evidence_source_label,
    modality_label,
    scope_label_text,
    status_label,
    t,
    to_latin_digits,
)
from ui.theme import (
    case_header_html,
    empty_state_html,
    mono_span,
    render_ai_mode_notice,
    render_feedback_banner,
    render_field_helper,
    set_feedback,
    status_pill_html,
    track_status_change,
    workspace_header_html,
)

MODALITIES = ("TEXT", "VOICE", "PHOTO_CAPTION", "SITE_REPORT")
CORE_FIELD_PROMPTS = frozenset({"work", "requested_quantity", "installed_quantity", "location", "requester", "requester_identity", "form"})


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
    requested_quantity: str | float | None = None,
    location: str = "",
    work: str = "",
    form: str = "",
    additional_text: str = "",
    evidence_confirmations: dict[str, str] | None = None,
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if work.strip():
        updates["work"] = work.strip()
    if requester.strip():
        updates["requester"] = requester.strip()
    if requested_quantity not in (None, ""):
        updates["requested_quantity"] = float(requested_quantity)
    if installed_quantity not in (None, ""):
        updates["installed_quantity"] = float(installed_quantity)
    if location.strip():
        updates["location"] = location.strip()
    if form.strip() in {"written", "verbal"}:
        updates["form"] = form.strip()
    payload: dict[str, Any] = {
        "actor_role": "SITE_ENGINEER",
        "structured_updates": updates,
        "additional_text": additional_text.strip() or None,
    }
    if evidence_confirmations:
        cleaned = {
            ev_id: str(note).strip()
            for ev_id, note in evidence_confirmations.items()
            if str(note or "").strip()
        }
        if cleaned:
            payload["evidence_confirmations"] = cleaned
    return payload


def submit_case_with_timeout_recovery(
    api_client,
    project_id: str,
    payload: dict[str, Any],
    *,
    files: dict[str, Any] | None = None,
    existing_case_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Submit a case and recover cleanly if the client timed out after the backend created it."""
    known_ids = set(existing_case_ids) if existing_case_ids is not None else {
        item["case"]["case_id"] for item in api_client.list_cases(project_id)
    }
    try:
        return api_client.submit_case(payload, files=files)
    except httpx.TimeoutException:
        refreshed = api_client.list_cases(project_id)
        new_cases = [item for item in refreshed if item["case"]["case_id"] not in known_ids]
        if new_cases:
            return new_cases[-1]
        raise


def _handle_intake_success(res: dict[str, Any], lang: str) -> None:
    import streamlit as st

    case_record = res["case"]
    case_id = case_record["case_id"]
    status = case_record["status"]
    st.session_state["eng_selected_case_id"] = case_id
    st.session_state[f"eng_selected_case_id_{lang}"] = case_id
    st.session_state.pop("eng_selected_case_id_ar" if lang == "en" else "eng_selected_case_id_en", None)
    if status == "UNDER_REVIEW":
        set_feedback(
            "success",
            title_key="eng_submitted_title",
            body_key="eng_submitted_under_review",
            params={"case_id": case_id},
            next_role="QS",
            case_id=case_id,
        )
    else:
        set_feedback(
            "info",
            title_key="eng_submitted_title",
            body_key="eng_submitted_needs_info",
            params={"case_id": case_id},
            case_id=case_id,
        )
    st.rerun()


def _render_intake_panel(api_client, project_id: str, lang: str, existing_case_ids: set[str]) -> None:
    import streamlit as st

    with st.container(border=True):
        st.subheader(t("eng_intake_heading", lang))
        current_modality = st.session_state.get("sp_eng_modality", "TEXT")
        mod_index = MODALITIES.index(current_modality) if current_modality in MODALITIES else 0
        modality = st.selectbox(
            t("eng_modality_label", lang),
            MODALITIES,
            index=mod_index,
            format_func=lambda m: modality_label(m, lang),
            key=f"eng_modality_{lang}",
        )
        st.session_state["sp_eng_modality"] = modality
        render_field_helper(t("eng_modality_help", lang))

        if modality == "TEXT":
            raw_text = st.text_area(t("eng_raw_text_label", lang), key="eng_raw_text")
            render_field_helper(t("eng_raw_text_help", lang))
            if st.button(t("eng_submit_text_btn", lang), key="eng_submit_text", type="primary"):
                if not raw_text.strip():
                    st.error(t("eng_text_required_err", lang))
                else:
                    try:
                        with st.spinner(t("spinner_submitting", lang)):
                            res = submit_case_with_timeout_recovery(
                                api_client,
                                project_id,
                                build_intake_request(project_id, "TEXT", raw_text=raw_text),
                                existing_case_ids=existing_case_ids,
                            )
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
                    with st.spinner(t("spinner_transcribing", lang)):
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
                        with st.spinner(t("spinner_submitting", lang)):
                            res = submit_case_with_timeout_recovery(
                                api_client,
                                project_id,
                                build_intake_request(project_id, "VOICE", transcript_text=edited),
                                existing_case_ids=existing_case_ids,
                            )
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
                        with st.spinner(t("spinner_submitting", lang)):
                            res = submit_case_with_timeout_recovery(
                                api_client,
                                project_id,
                                build_intake_request(project_id, "PHOTO_CAPTION", raw_text=caption),
                                files=files,
                                existing_case_ids=existing_case_ids,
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
                        with st.spinner(t("spinner_submitting", lang)):
                            res = submit_case_with_timeout_recovery(
                                api_client,
                                project_id,
                                build_intake_request(project_id, "SITE_REPORT"),
                                files={"report": (report_file.name, report_file.getvalue())},
                                existing_case_ids=existing_case_ids,
                            )
                        _handle_intake_success(res, lang)
                    except Exception as exc:
                        st.error(str(exc))


def _extra_missing_evidence_items(case_detail: dict[str, Any]) -> list[dict[str, Any]]:
    """Return missing evidence items beyond core structured fields and photo."""
    excluded = {"requester_identity", "installed_quantity", "photo"}
    instruction = case_detail.get("instruction") or {}
    is_verbal = str(instruction.get("form", "")).lower() == "verbal"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ev in case_detail.get("evidence") or []:
        ev_id = str(ev.get("evidence_id", ""))
        if ev.get("status") != "missing" or not ev_id or ev_id in excluded or ev_id in seen:
            continue
        if is_verbal and ev_id == "written_instruction":
            continue
        seen.add(ev_id)
        items.append(ev)
    for prompt_id in (case_detail.get("case") or {}).get("needs_info_prompts") or []:
        if prompt_id in excluded or prompt_id in CORE_FIELD_PROMPTS or prompt_id in seen:
            continue
        if is_verbal and prompt_id == "written_instruction":
            continue
        seen.add(prompt_id)
        items.append({"evidence_id": prompt_id, "source": "contract", "status": "missing"})
    return items


def _render_needs_info_form(api_client, case_detail: dict[str, Any], lang: str) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    prompts = [p for p in (case_record.get("needs_info_prompts") or []) if p not in {"boq_quantity", "deadline"}]
    prompt_set = set(prompts)

    with st.container(border=True):
        st.subheader(t("eng_needs_info_heading", lang))
        prompt_chips = (
            " ".join(
                f'<span class="sp-round-chip">{html.escape(evidence_item_label(p, lang))}</span>'
                for p in prompts
            )
            if prompts
            else html.escape("—")
        )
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

        work_val = ""
        req_qty_val = ""
        loc_val = ""
        form_val = ""
        extra_field_prompts = prompt_set & {"work", "requested_quantity", "location", "form"}
        if extra_field_prompts:
            fcol1, fcol2 = st.columns(2)
            if "work" in extra_field_prompts:
                with fcol1:
                    work_val = st.text_input(t("eng_ni_work_label", lang), key=f"ni_work_{case_id}")
                    render_field_helper(t("eng_ni_work_help", lang))
            if "requested_quantity" in extra_field_prompts:
                with fcol2:
                    req_qty_val = st.text_input(t("eng_ni_req_qty_label", lang), key=f"ni_rqty_{case_id}")
                    render_field_helper(t("eng_ni_req_qty_help", lang))
            if "location" in extra_field_prompts:
                with fcol1:
                    loc_val = st.text_input(t("eng_ni_location_label", lang), key=f"ni_loc_{case_id}")
                    render_field_helper(t("eng_ni_location_help", lang))
            if "form" in extra_field_prompts:
                with fcol2:
                    form_choice = st.selectbox(
                        t("eng_ni_form_label", lang),
                        ("", "written", "verbal"),
                        format_func=lambda f: "—" if not f else t(f"form_{f}", lang),
                        key=f"ni_form_{case_id}",
                    )
                    render_field_helper(t("eng_ni_form_help", lang))
                    form_val = form_choice

        photo = st.file_uploader(
            t("eng_ni_photo_label", lang),
            type=["jpg", "jpeg", "png", "webp"],
            key=f"ni_photo_{case_id}",
        )
        render_field_helper(t("eng_ni_photo_help", lang))

        extra_evidence = _extra_missing_evidence_items(case_detail)
        evidence_confirmations: dict[str, str] = {}
        evidence_uploads: dict[str, tuple[str, bytes]] = {}
        if extra_evidence:
            st.markdown(f"**{t('eng_ni_evidence_heading', lang)}**")
            for ev in extra_evidence:
                ev_id = str(ev["evidence_id"])
                ev_label = evidence_item_label(ev_id, lang)
                ev_source = evidence_source_label(str(ev.get("source", "")), lang)
                with st.container(border=True):
                    st.markdown(f"**{ev_label}** ({ev_source})")
                    ec1, ec2 = st.columns([1, 2], vertical_alignment="bottom")
                    with ec1:
                        confirmed = st.checkbox(
                            t("eng_ni_ev_confirm_label", lang, item=ev_label),
                            key=f"ni_ev_chk_{case_id}_{ev_id}",
                        )
                    with ec2:
                        note = st.text_input(
                            t("eng_ni_ev_note_label", lang, item=ev_label),
                            key=f"ni_ev_note_{case_id}_{ev_id}",
                        )
                        render_field_helper(t("eng_ni_ev_note_help", lang))
                    ev_file = st.file_uploader(
                        t("eng_ni_ev_file_label", lang, item=ev_label),
                        type=["pdf", "txt", "jpg", "jpeg", "png", "webp", "csv", "xlsx", "docx"],
                        key=f"ni_ev_file_{case_id}_{ev_id}",
                    )
                    render_field_helper(t("eng_ni_ev_file_help", lang))
                    if ev_file is not None:
                        evidence_uploads[ev_id] = (ev_file.name, ev_file.getvalue())
                    if note.strip():
                        evidence_confirmations[ev_id] = note.strip()
                    elif confirmed:
                        evidence_confirmations[ev_id] = t("eng_ni_confirmed_default", lang)

        additional_text = st.text_area(t("eng_ni_text_label", lang), key=f"ni_txt_{case_id}")
        render_field_helper(t("eng_ni_text_help", lang))

        if st.button(t("eng_ni_submit_btn", lang), key=f"ni_submit_{case_id}", type="primary"):
            try:
                payload = build_needs_info_request(
                    requester=requester,
                    installed_quantity=installed_qty,
                    requested_quantity=req_qty_val,
                    location=loc_val,
                    work=work_val,
                    form=form_val,
                    additional_text=additional_text,
                    evidence_confirmations=evidence_confirmations,
                )
                upload_files: dict[str, tuple[str, bytes]] = {}
                if photo is not None:
                    upload_files["photo"] = (photo.name, photo.getvalue())
                for ev_id, file_tuple in evidence_uploads.items():
                    upload_files[f"evidence_file_{ev_id}"] = file_tuple

                with st.spinner(t("spinner_clarifying", lang)):
                    if upload_files:
                        form_data = {
                            "actor_role": payload["actor_role"],
                            "structured_updates": json.dumps(payload["structured_updates"]),
                            "evidence_confirmations": json.dumps(payload.get("evidence_confirmations", {})),
                            "additional_text": payload["additional_text"] or "",
                        }
                        res = api_client.submit_needs_info(case_id, form_data, files=upload_files)
                    else:
                        res = api_client.submit_needs_info(case_id, payload)
                updated_case = res["case"]
                if updated_case["status"] == "UNDER_REVIEW":
                    set_feedback(
                        "success",
                        title_key="eng_ni_response_title",
                        body_key="eng_ni_response_under_review",
                        params={"case_id": case_id},
                        next_role="QS",
                        case_id=case_id,
                    )
                else:
                    set_feedback(
                        "info",
                        title_key="eng_ni_response_title",
                        body_key="eng_ni_response_still_needs",
                        params={"case_id": case_id, "round": updated_case.get("auto_round_count", 0)},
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
    existing_ids = {item["case"]["case_id"] for item in cases}
    st.markdown(
        workspace_header_html("SITE_ENGINEER", project_name, project_id, cases, lang),
        unsafe_allow_html=True,
    )
    render_feedback_banner(lang)

    _render_intake_panel(api_client, project_id, lang, existing_ids)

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
    selected_index = case_ids.index(st.session_state["eng_selected_case_id"])

    selected_id = st.selectbox(
        t("eng_select_case_label", lang),
        case_ids,
        index=selected_index,
        format_func=lambda cid: f"{cid} — {status_label(case_map[cid]['case']['status'], lang)}",
        key=f"eng_selected_case_id_{lang}",
    )
    st.session_state["eng_selected_case_id"] = selected_id
    render_field_helper(t("eng_select_case_help", lang))

    case_detail = case_map[selected_id]
    case_record = case_detail["case"]
    changed = track_status_change(selected_id, case_record["status"])
    st.markdown(
        case_header_html(case_record, project_name, lang, changed=changed),
        unsafe_allow_html=True,
    )
    render_ai_mode_notice(case_record, lang)
    if engineer_can_respond(case_record):
        _render_needs_info_form(api_client, case_detail, lang)
    else:
        st.info(t("eng_readonly_notice", lang))
    render_case_timeline(case_detail, lang=lang, project_name=project_name)
