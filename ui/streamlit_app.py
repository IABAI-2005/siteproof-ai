"""Main Streamlit multi-role shell backed by the FastAPI endpoints."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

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

    def __init__(self, base_url: str | None = None, *, http_client: Any = None):
        self._client = http_client or httpx.Client(
            base_url=base_url or os.getenv("SITEPROOF_API_URL", "http://127.0.0.1:8000"),
            timeout=30.0,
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


def _render_project_upload_sidebar(api_client: SiteProofAPIClient) -> None:
    import streamlit as st

    with st.sidebar.expander("Upload New Project (Contract + BOQ)"):
        name = st.text_input("Project Name", key="proj_name")
        description = st.text_input("Description", key="proj_desc")
        contract_file = st.file_uploader("Contract PDF", type=["pdf"], key="proj_contract")
        boq_file = st.file_uploader("BOQ CSV / XLSX", type=["csv", "xlsx"], key="proj_boq")
        st.caption("BOQ Column Mapping")
        col_code = st.text_input("item_code column", value="item_code", key="map_code")
        col_desc = st.text_input("description column", value="description", key="map_desc")
        col_unit = st.text_input("unit column", value="unit", key="map_unit")
        col_qty = st.text_input("quantity column", value="quantity", key="map_qty")
        col_rate = st.text_input("unit_rate column", value="unit_rate", key="map_rate")
        col_sec = st.text_input("section column", value="section", key="map_section")
        if st.button("Create Project", key="proj_create_btn"):
            if contract_file is None or boq_file is None or not name.strip():
                st.error("Project name, Contract PDF, and BOQ file are required.")
            else:
                mapping = build_column_mapping_json(
                    item_code=col_code, description=col_desc, unit=col_unit,
                    quantity=col_qty, unit_rate=col_rate, section=col_sec,
                )
                created = api_client.create_project(
                    name=name,
                    description=description,
                    column_mapping=mapping,
                    contract=(contract_file.name, contract_file.getvalue()),
                    boq=(boq_file.name, boq_file.getvalue()),
                )
                st.success(
                    f"Indexed {created['clauses_indexed']} clauses and {created['boq_items_indexed']} BOQ items."
                )


def _render_notifications_sidebar(api_client: SiteProofAPIClient, project_id: str) -> None:
    import streamlit as st

    st.sidebar.divider()
    st.sidebar.subheader("Notifications & Reminders")
    sim_days = st.sidebar.number_input("Simulate +N days", min_value=0, max_value=90, value=6, step=1, key="sim_days")
    if st.sidebar.button("Simulate +N days / Check Reminders", key="check_reminders_btn"):
        fired = api_client.check_reminders(project_id, int(sim_days))
        st.sidebar.info(f"Triggered {len(fired)} new reminder(s).")

    reminders = api_client.list_reminders(project_id)
    if not reminders:
        st.sidebar.caption("No active reminders.")
    for reminder in reminders:
        st.sidebar.warning(f"[{reminder['target_status']}] {reminder['message']}")


def render_app(api_client: SiteProofAPIClient | None = None) -> None:
    import streamlit as st

    st.set_page_config(page_title="SiteProof AI", layout="wide")
    client = api_client or SiteProofAPIClient()

    st.sidebar.title("SiteProof AI")
    role_display = st.sidebar.radio(
        "Active Role (Passwordless)",
        [label for label, _ in ROLE_LABELS],
        key="active_role_switcher",
    )
    active_role = dict(ROLE_LABELS)[role_display]

    projects = client.list_projects()
    project_ids = [project["project_id"] for project in projects]
    if not project_ids:
        st.warning("No projects indexed yet. Upload a project in the sidebar.")
        _render_project_upload_sidebar(client)
        return

    project_labels = {p["project_id"]: f"{p['name']} ({p['project_id']})" for p in projects}
    selected_project_id = st.sidebar.selectbox(
        "Project",
        project_ids,
        format_func=lambda pid: project_labels[pid],
        key="selected_project_id",
    )
    _render_project_upload_sidebar(client)
    _render_notifications_sidebar(client, selected_project_id)

    if active_role == "SITE_ENGINEER":
        render_engineer_view(client, selected_project_id)
    elif active_role == "QS":
        render_qs_view(client, selected_project_id)
    else:
        render_pm_view(client, selected_project_id)


if __name__ == "__main__":
    render_app()
