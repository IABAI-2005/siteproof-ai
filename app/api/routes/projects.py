"""Multi-project listing, Contract/BOQ upload ingestion, and document inspection routes."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.encoders import jsonable_encoder

from app.domain.models import Project
from app.ingestion.boq_parser import parse_boq_file
from app.ingestion.contract_parser import parse_contract_text
from app.ingestion.indexer import index_project
from app.ingestion.report_parser import extract_report_text

router = APIRouter()


def _repository(request: Request):
    repository = getattr(request.app.state, "repository", None)
    if repository is None:
        service = getattr(request.app.state, "coordinator_service", None)
        repository = getattr(service, "repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="Repository is not configured")
    return repository


def _parse_column_mapping(raw_mapping: str | None) -> dict[str, str] | None:
    if not raw_mapping or not raw_mapping.strip():
        return None
    try:
        parsed = json.loads(raw_mapping)
    except json.JSONDecodeError as error:
        raise ValueError("column_mapping must be valid JSON") from error
    if not isinstance(parsed, dict):
        raise ValueError("column_mapping must be a JSON object")
    return {str(key): str(val) for key, val in parsed.items()}


def _parse_uploaded_boq(boq_bytes: bytes, filename: str, project_id: str, mapping: dict[str, str] | None):
    if not boq_bytes:
        raise ValueError("BOQ file is empty")
    suffix = Path(filename).suffix.lower() or ".csv"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(boq_bytes)
        temp_path = Path(handle.name)
    try:
        return parse_boq_file(temp_path, project_id, mapping)
    finally:
        temp_path.unlink(missing_ok=True)


@router.get("/projects")
def list_projects(request: Request):
    return jsonable_encoder(_repository(request).list_projects())


@router.post("/projects")
async def create_project(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    project_id: str | None = Form(None),
    column_mapping: str | None = Form(None),
    contract: UploadFile = File(...),
    boq: UploadFile = File(...),
):
    repository = _repository(request)
    resolved_id = (project_id or "").strip() or f"proj-{uuid4().hex[:8]}"
    if not name.strip():
        raise HTTPException(status_code=422, detail="Project name is required")

    contract_bytes = await contract.read()
    boq_bytes = await boq.read()
    contract_name = contract.filename or "contract.pdf"
    boq_name = boq.filename or "boq.csv"

    try:
        mapping = _parse_column_mapping(column_mapping)
        contract_text = extract_report_text(contract_bytes, contract_name)
        clauses = parse_contract_text(contract_text, resolved_id)
        if not clauses:
            raise ValueError("Contract document produced no readable clauses")
        boq_items = _parse_uploaded_boq(boq_bytes, boq_name, resolved_id, mapping)
        project = Project(
            project_id=resolved_id,
            name=name.strip(),
            description=description.strip(),
            contract_filename=Path(contract_name).name,
            boq_filename=Path(boq_name).name,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except (ImportError, RuntimeError) as error:
        raise HTTPException(
            status_code=422,
            detail=f"Document parsing is unavailable in this deployment: {error}",
        ) from error

    counts = index_project(
        project, clauses, boq_items, repository,
        chroma_path=getattr(request.app.state, "chroma_path", None),
    )
    return jsonable_encoder({
        "project": project,
        "clauses_indexed": counts["clauses"],
        "boq_items_indexed": counts["boq_items"],
        "chroma_indexed": counts["chroma_indexed"],
    })


@router.get("/projects/{project_id}/documents")
def get_project_documents(project_id: str, request: Request):
    repository = _repository(request)
    project = repository.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Unknown project: {project_id}")
    return jsonable_encoder({
        "project": project,
        "clauses": repository.list_clauses(project_id),
        "boq_items": repository.list_boq_items(project_id),
    })
