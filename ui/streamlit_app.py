"""Main Streamlit multi-role shell backed by the FastAPI endpoints."""

from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path
from typing import Any

# Hosted Streamlit runs this file directly, so the repository root is not always on
# sys.path. Add it before importing the shared ui/app packages.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import httpx

from ui.i18n import normalize_lang, role_label, status_label, t
from ui.theme import inject_stylesheet, render_field_helper
from ui.views.engineer_view import render_engineer_view
from ui.views.pm_view import render_pm_view
from ui.views.qs_view import render_qs_view

ROLE_LABELS = (
    ("Site Engineer", "SITE_ENGINEER"),
    ("Quantity Surveyor (QS)", "QS"),
    ("Project Manager (PM)", "PM"),
)


def build_column_mapping_json(
    *,
    item_code: str = "item_code",
    description: str = "description",
    unit: str = "unit",
    quantity: str = "quantity",
    unit_rate: str = "unit_rate",
    section: str = "section",
) -> str:
    return json.dumps({
        "item_code": item_code.strip() or "item_code",
        "description": description.strip() or "description",
        "unit": unit.strip() or "unit",
        "quantity": quantity.strip() or "quantity",
        "unit_rate": unit_rate.strip() or "unit_rate",
        "section": section.strip() or "section",
    })


class SiteProofAPIClient:
    """Thin HTTP adapter delegating every UI action to the FastAPI backend."""

    def __init__(self, base_url: str | None = None, *, http_client: Any = None, timeout: float | None = None):
        resolved_timeout = float(
            timeout if timeout is not None else os.getenv("SITEPROOF_API_TIMEOUT", "180.0")
        )
        self._client = http_client or httpx.Client(
            base_url=base_url or os.getenv("SITEPROOF_API_URL", "http://127.0.0.1:8000"),
            timeout=resolved_timeout,
        )

    @staticmethod
    def _json_or_raise(response) -> Any:
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except ValueError:
                pass
            raise RuntimeError(f"API error ({response.status_code}): {detail}")
        return response.json()

    def list_projects(self) -> list[dict[str, Any]]:
        return self._json_or_raise(self._client.get("/api/projects"))

    def create_project(
        self,
        *,
        name: str,
        description: str,
        column_mapping: str,
        contract: tuple[str, bytes],
        boq: tuple[str, bytes],
    ) -> dict[str, Any]:
        return self._json_or_raise(
            self._client.post(
                "/api/projects",
                data={"name": name, "description": description, "column_mapping": column_mapping},
                files={"contract": contract, "boq": boq},
            )
        )

    def list_cases(self, project_id: str) -> list[dict[str, Any]]:
        return self._json_or_raise(self._client.get("/api/cases", params={"project_id": project_id}))

    def transcribe_voice(self, audio_bytes: bytes, filename: str) -> dict[str, Any]:
        return self._json_or_raise(
            self._client.post("/api/cases/transcribe", files={"audio": (filename, audio_bytes)})
        )

    def submit_case(self, payload: dict[str, Any], *, files: dict[str, Any] | None = None) -> dict[str, Any]:
        if files:
            return self._json_or_raise(self._client.post("/api/cases", data=payload, files=files))
        return self._json_or_raise(self._client.post("/api/cases", json=payload))

    def submit_needs_info(
        self,
        case_id: str,
        payload: dict[str, Any],
        *,
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if files:
            return self._json_or_raise(
                self._client.post(f"/api/cases/{case_id}/needs-info", data=payload, files=files)
            )
        return self._json_or_raise(self._client.post(f"/api/cases/{case_id}/needs-info", json=payload))

    def qs_action(self, case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json_or_raise(self._client.post(f"/api/cases/{case_id}/qs-action", json=payload))

    def pm_action(self, case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json_or_raise(self._client.post(f"/api/cases/{case_id}/pm-action", json=payload))

    def download_export(self, case_id: str, fmt: str) -> bytes:
        response = self._client.get(f"/api/cases/{case_id}/export", params={"format": fmt})
        if response.status_code >= 400:
            raise RuntimeError(f"Export failed ({response.status_code}): {response.text}")
        return response.content

    def mark_sent_to_client(self, case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json_or_raise(self._client.post(f"/api/cases/{case_id}/mark-sent", json=payload))

    def record_client_response(self, case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json_or_raise(self._client.post(f"/api/cases/{case_id}/client-response", json=payload))

    def check_reminders(self, project_id: str, simulated_days_offset: int) -> list[dict[str, Any]]:
        return self._json_or_raise(
            self._client.post(
                "/api/reminders/check",
                json={"project_id": project_id, "simulated_days_offset": simulated_days_offset},
            )
        )

    def list_reminders(self, project_id: str) -> list[dict[str, Any]]:
        return self._json_or_raise(self._client.get("/api/reminders", params={"project_id": project_id}))


def _render_project_upload_sidebar(api_client: SiteProofAPIClient, lang: str) -> None:
    import streamlit as st

    with st.sidebar.expander(t("upload_expander", lang)):
        name = st.text_input(t("upload_proj_name", lang), key="proj_name")
        render_field_helper(t("upload_proj_name_help", lang))
        description = st.text_input(t("upload_proj_desc", lang), key="proj_desc")
        render_field_helper(t("upload_proj_desc_help", lang))
        contract_file = st.file_uploader(t("upload_contract", lang), type=["pdf"], key="proj_contract")
        render_field_helper(t("upload_contract_help", lang))
        boq_file = st.file_uploader(t("upload_boq", lang), type=["csv", "xlsx"], key="proj_boq")
        render_field_helper(t("upload_boq_help", lang))
        st.caption(t("upload_mapping_caption", lang))
        col_code = st.text_input(t("upload_map_item_code_label", lang), value="item_code", key="map_code")
        render_field_helper(t("upload_map_item_code_help", lang))
        col_desc = st.text_input(t("upload_map_description_label", lang), value="description", key="map_desc")
        render_field_helper(t("upload_map_description_help", lang))
        col_unit = st.text_input(t("upload_map_unit_label", lang), value="unit", key="map_unit")
        render_field_helper(t("upload_map_unit_help", lang))
        col_qty = st.text_input(t("upload_map_quantity_label", lang), value="quantity", key="map_qty")
        render_field_helper(t("upload_map_quantity_help", lang))
        col_rate = st.text_input(t("upload_map_unit_rate_label", lang), value="unit_rate", key="map_rate")
        render_field_helper(t("upload_map_unit_rate_help", lang))
        col_sec = st.text_input(t("upload_map_section_label", lang), value="section", key="map_section")
        render_field_helper(t("upload_map_section_help", lang))
        if st.button(t("upload_create_btn", lang), key="proj_create_btn", width="stretch"):
            if contract_file is None or boq_file is None or not name.strip():
                st.error(t("upload_missing_err", lang))
            else:
                try:
                    mapping = build_column_mapping_json(
                        item_code=col_code, description=col_desc, unit=col_unit,
                        quantity=col_qty, unit_rate=col_rate, section=col_sec,
                    )
                    with st.spinner(t("spinner_indexing", lang)):
                        created = api_client.create_project(
                            name=name,
                            description=description,
                            column_mapping=mapping,
                            contract=(contract_file.name, contract_file.getvalue()),
                            boq=(boq_file.name, boq_file.getvalue()),
                        )
                    st.success(
                        t(
                            "upload_success",
                            lang,
                            clauses=created["clauses_indexed"],
                            boq=created["boq_items_indexed"],
                            name=name,
                        )
                    )
                except Exception as exc:
                    st.error(str(exc))


def _render_notifications_sidebar(api_client: SiteProofAPIClient, project_id: str, lang: str) -> None:
    import streamlit as st

    st.sidebar.subheader(t("notifications_title", lang))
    sim_days = st.sidebar.number_input(
        t("sim_days_label", lang),
        min_value=0,
        max_value=90,
        value=0,
        step=1,
        key="sim_days",
    )
    with st.sidebar:
        render_field_helper(t("sim_days_help", lang))

    checked_key = f"sp_reminders_checked_{project_id}"
    alerts_key = f"sp_reminders_alerts_{project_id}"
    count_key = f"sp_reminders_last_count_{project_id}"

    if st.sidebar.button(t("check_reminders_btn", lang), key="check_reminders_btn", width="stretch"):
        try:
            fired = api_client.check_reminders(project_id, int(sim_days))
            st.session_state[checked_key] = True
            st.session_state[count_key] = len(fired)
            if int(sim_days) > 0:
                st.session_state[alerts_key] = api_client.list_reminders(project_id)
            else:
                st.session_state[alerts_key] = fired
        except Exception as exc:
            st.sidebar.error(str(exc))

    if not st.session_state.get(checked_key):
        st.sidebar.caption(t("reminders_not_checked", lang))
        return

    last_count = st.session_state.get(count_key, 0)
    st.sidebar.info(t("reminders_triggered", lang, count=last_count))
    reminders = st.session_state.get(alerts_key) or []
    if not reminders:
        st.sidebar.caption(t("no_reminders", lang))
    for reminder in reminders:
        status_text = status_label(str(reminder.get("target_status", "")), lang)
        st.sidebar.warning(f"[{status_text}] {reminder['message']}")


def render_app(api_client: SiteProofAPIClient | None = None) -> None:
    import streamlit as st

    st.set_page_config(page_title="SiteProof AI", layout="wide")
    if api_client is None:
        from ui.embedded_api import ensure_api_running

        ensure_api_running()
    client = api_client or SiteProofAPIClient()

    brand_slot = st.sidebar.empty()

    current_lang = normalize_lang(st.session_state.get("ui_language") or st.session_state.get("sp_lang", "en"))
    selected_lang = st.sidebar.segmented_control(
        t("language_label", current_lang),
        ["en", "ar"],
        default=current_lang,
        format_func=lambda code: t(f"lang_{code}", "en"),
        key="ui_language",
        bind="query-params",
        width="stretch",
    )
    lang = normalize_lang(selected_lang or current_lang)
    st.session_state["sp_lang"] = lang
    inject_stylesheet(lang)

    brand_slot.markdown(
        f'<div class="sp-brand">'
        f'<div class="sp-brand-name">{html.escape(t("brand_name", lang))}</div>'
        f'<div class="sp-brand-tag">{html.escape(t("brand_tagline", lang))}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )
    with st.sidebar:
        render_field_helper(t("language_helper", lang))

    pending_role = st.session_state.pop("sp_pending_role", None)
    if pending_role in {"SITE_ENGINEER", "QS", "PM"}:
        st.session_state["active_role_switcher"] = pending_role

    role_codes = [code for _, code in ROLE_LABELS]
    active_role = st.sidebar.radio(
        t("role_label", lang),
        role_codes,
        format_func=lambda code: role_label(code, lang),
        key="active_role_switcher",
    )
    if active_role not in set(role_codes):
        active_role = "SITE_ENGINEER"
    with st.sidebar:
        render_field_helper(t("role_helper", lang))

    projects = client.list_projects()
    project_ids = [project["project_id"] for project in projects]
    if not project_ids:
        st.warning(t("no_projects_warning", lang))
        _render_project_upload_sidebar(client, lang)
        return

    project_map = {p["project_id"]: p for p in projects}
    selected_project_id = st.sidebar.selectbox(
        t("project_label", lang),
        project_ids,
        format_func=lambda pid: f"{project_map[pid]['name']} ({pid})",
        key="selected_project_id",
    )
    with st.sidebar:
        render_field_helper(t("project_helper", lang))

    _render_project_upload_sidebar(client, lang)
    _render_notifications_sidebar(client, selected_project_id, lang)

    selected_project_name = str(project_map[selected_project_id].get("name", selected_project_id))
    if active_role == "QS":
        render_qs_view(client, selected_project_id, lang=lang, project_name=selected_project_name)
    elif active_role == "PM":
        render_pm_view(client, selected_project_id, lang=lang, project_name=selected_project_name)
    else:
        render_engineer_view(client, selected_project_id, lang=lang, project_name=selected_project_name)


if __name__ == "__main__":
    render_app()
