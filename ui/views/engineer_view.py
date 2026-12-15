"""Site Engineer view: 4-modality intake, transcript editor, NEEDS_INFO form, and read-only tracker."""

from __future__ import annotations

import json
from typing import Any

from ui.components.case_timeline import render_case_timeline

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


def _render_intake_panel(api_client, project_id: str) -> None:
    import streamlit as st

    st.subheader("Submit Site Instruction")
    modality = st.selectbox("Input Modality", MODALITIES, key="eng_modality")

    if modality == "TEXT":
        raw_text = st.text_area("Site Instruction (EN / AR / Mixed)", key="eng_raw_text")
        if st.button("Submit Text Instruction", key="eng_submit_text"):
            api_client.submit_case(build_intake_request(project_id, "TEXT", raw_text=raw_text))
            st.success("Instruction submitted.")
    elif modality == "VOICE":
        audio_file = st.file_uploader("Upload Voice Note", type=["wav", "mp3", "m4a", "ogg"], key="eng_voice_file")
        if audio_file is not None and st.button("Transcribe Voice Note", key="eng_transcribe_btn"):
            transcript = api_client.transcribe_voice(audio_file.getvalue(), audio_file.name)
            st.session_state["eng_transcript"] = transcript.get("transcript", "")
            st.info(f"Detected language: {transcript.get('detected_language', 'unknown')}")
        edited = st.text_area(
            "Review & Edit Transcript Before Extraction",
            value=st.session_state.get("eng_transcript", ""),
            key="eng_transcript_editor",
        )
        if st.button("Confirm Transcript & Extract", key="eng_submit_voice"):
            api_client.submit_case(build_intake_request(project_id, "VOICE", transcript_text=edited))
            st.success("Voice instruction submitted.")
    elif modality == "PHOTO_CAPTION":
        photo_file = st.file_uploader("Upload Site Photo", type=["jpg", "jpeg", "png", "webp"], key="eng_photo_file")
        caption = st.text_area("Photo Caption (used for extraction)", key="eng_photo_caption")
        if st.button("Submit Photo + Caption", key="eng_submit_photo"):
            files = {"photo": (photo_file.name, photo_file.getvalue())} if photo_file is not None else None
            api_client.submit_case(build_intake_request(project_id, "PHOTO_CAPTION", raw_text=caption), files=files)
            st.success("Photo instruction submitted.")
    else:
        report_file = st.file_uploader("Upload Site Report (PDF or TXT)", type=["pdf", "txt"], key="eng_report_file")
        if st.button("Submit Site Report", key="eng_submit_report") and report_file is not None:
            api_client.submit_case(
                build_intake_request(project_id, "SITE_REPORT"),
                files={"report": (report_file.name, report_file.getvalue())},
            )
            st.success("Site report submitted.")


def _render_needs_info_form(api_client, case_detail: dict[str, Any]) -> None:
    import streamlit as st

    case_record = case_detail["case"]
    case_id = case_record["case_id"]
    prompts = case_record.get("needs_info_prompts") or []
    st.info(f"Requested items: {', '.join(prompts) if prompts else 'Clarification needed'}")

    requester = st.text_input("Requester Identity", key=f"ni_req_{case_id}")
    installed_qty = st.text_input("Installed Quantity", key=f"ni_qty_{case_id}")
    additional_text = st.text_area("Optional Additional Free-Text", key=f"ni_txt_{case_id}")
    photo = st.file_uploader("Optional Site Photo", type=["jpg", "jpeg", "png", "webp"], key=f"ni_photo_{case_id}")

    if st.button("Submit Missing Info", key=f"ni_submit_{case_id}"):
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
            api_client.submit_needs_info(case_id, form_data, files={"photo": (photo.name, photo.getvalue())})
        else:
            api_client.submit_needs_info(case_id, payload)
        st.success("NEEDS_INFO response submitted.")


def render_engineer_view(api_client, project_id: str) -> None:
    import streamlit as st

    st.header("Site Engineer Workspace")
    _render_intake_panel(api_client, project_id)

    st.divider()
    st.subheader("Submitted Cases")
    cases = api_client.list_cases(project_id)
    if not cases:
        st.info("No cases submitted for this project yet.")
        return

    for case_detail in cases:
        case_record = case_detail["case"]
        case_id = case_record["case_id"]
        status = case_record["status"]
        with st.expander(f"{case_id} — {status} (round {case_record.get('auto_round_count', 0)}/3)"):
            if engineer_can_respond(case_record):
                _render_needs_info_form(api_client, case_detail)
            else:
                st.caption("Read-only view: edits are locked outside NEEDS_INFO.")
            render_case_timeline(case_detail)
