"""Case lifecycle endpoints backed by the shared CoordinatorService."""

import json

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.concurrency import run_in_threadpool

from app.domain.enums import ClientOutcome, InputModality, UserRole
from app.providers.llm_base import is_rate_limit_error

router = APIRouter()


class CaseSubmission(BaseModel):
    project_id: str
    actor_role: UserRole
    modality: InputModality
    raw_text: str | None = None
    transcript_text: str | None = None


class NeedsInfoSubmission(BaseModel):
    actor_role: UserRole
    structured_updates: dict = {}
    additional_text: str | None = None
    evidence_confirmations: dict[str, str] = {}


class ActionRequest(BaseModel):
    actor_role: UserRole
    action: str | None = None
    reason: str | None = None


class QSActionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    actor_role: UserRole
    action: str
    override_scope_label: str | None = None
    override_clause_ids: list[str] | None = None
    override_boq_ids: list[str] | None = None
    draft_markdown: str | None = None
    waive_evidence_ids: list[str] | None = None
    reason: str | None = None


class ClientResponseRequest(BaseModel):
    actor_role: UserRole
    outcome: ClientOutcome
    reopen_for_revision: bool = False
    notes: str = ""


def _service(request: Request):
    service = request.app.state.coordinator_service
    if service is None:
        raise HTTPException(status_code=503, detail="Coordinator service is not configured")
    return service


def _call(callable_, *args, **kwargs):
    try:
        return jsonable_encoder(callable_(*args, **kwargs))
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        if is_rate_limit_error(error):
            raise HTTPException(
                status_code=503,
                detail=f"AI provider is temporarily busy or rate-limited. Please retry in a moment. ({error})",
            ) from error
        raise


async def _read_optional_upload(upload) -> tuple[bytes | None, str | None]:
    if upload is None or not hasattr(upload, "read"):
        return None, None
    return await upload.read(), getattr(upload, "filename", None)


async def _parse_case_submission(request: Request) -> tuple[CaseSubmission, dict]:
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        payload = {
            "project_id": form.get("project_id"),
            "actor_role": form.get("actor_role"),
            "modality": form.get("modality"),
            "raw_text": form.get("raw_text"),
            "transcript_text": form.get("transcript_text"),
        }
        photo_bytes, photo_filename = await _read_optional_upload(form.get("photo"))
        report_bytes, report_filename = await _read_optional_upload(form.get("report"))
        attachments = {
            "photo_bytes": photo_bytes,
            "photo_filename": photo_filename,
            "report_bytes": report_bytes,
            "report_filename": report_filename,
        }
    else:
        payload = await request.json()
        attachments = {}
    try:
        return CaseSubmission.model_validate(payload), attachments
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors()) from error


async def _parse_needs_info_submission(request: Request) -> tuple[NeedsInfoSubmission, dict]:
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw_updates = form.get("structured_updates") or "{}"
        try:
            updates = json.loads(str(raw_updates)) if isinstance(raw_updates, str) else {}
        except json.JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="structured_updates must be valid JSON") from error
        raw_confirmations = form.get("evidence_confirmations") or "{}"
        try:
            confirmations = json.loads(str(raw_confirmations)) if isinstance(raw_confirmations, str) else {}
        except json.JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="evidence_confirmations must be valid JSON") from error
        payload = {
            "actor_role": form.get("actor_role"),
            "structured_updates": updates,
            "additional_text": form.get("additional_text"),
            "evidence_confirmations": confirmations,
        }
        photo_bytes, photo_filename = await _read_optional_upload(form.get("photo"))
        evidence_files: dict[str, tuple[bytes, str]] = {}
        for field_name, field_value in form.multi_items():
            if field_name.startswith("evidence_file_") and hasattr(field_value, "read"):
                ev_id = field_name[len("evidence_file_"):]
                ev_bytes = await field_value.read()
                if ev_id and ev_bytes:
                    evidence_files[ev_id] = (ev_bytes, getattr(field_value, "filename", None) or f"{ev_id}.pdf")
        attachments = {
            "photo_bytes": photo_bytes,
            "photo_filename": photo_filename,
            "evidence_files": evidence_files or None,
        }
    else:
        payload = await request.json()
        attachments = {}
    try:
        return NeedsInfoSubmission.model_validate(payload), attachments
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors()) from error


@router.post("/cases/transcribe")
async def transcribe_case_voice(request: Request, audio: UploadFile = File(...)):
    audio_bytes = await audio.read()
    try:
        return await run_in_threadpool(
            _call, _service(request).transcribe_voice, audio_bytes, audio.filename or "audio.wav",
        )
    except (ImportError, RuntimeError) as error:
        raise HTTPException(
            status_code=422,
            detail=(
                "Voice transcription is not available in this deployment. "
                "Paste the transcript into the transcript box and submit the voice case."
            ),
        ) from error


@router.post("/cases")
async def submit_case(request: Request):
    body, attachments = await _parse_case_submission(request)
    return await run_in_threadpool(
        _call,
        _service(request).submit_instruction,
        body.project_id,
        body.actor_role,
        body.modality,
        raw_text=body.raw_text,
        transcript_text=body.transcript_text,
        **attachments,
    )


@router.get("/cases")
def list_cases(request: Request, project_id: str | None = None):
    return _call(_service(request).list_cases, project_id)


@router.get("/cases/{case_id}")
def get_case(case_id: str, request: Request):
    return _call(_service(request).get_case, case_id)


@router.post("/cases/{case_id}/needs-info")
async def submit_needs_info(case_id: str, request: Request):
    body, attachments = await _parse_needs_info_submission(request)
    return await run_in_threadpool(
        _call,
        _service(request).submit_needs_info,
        case_id,
        body.actor_role,
        body.structured_updates,
        additional_text=body.additional_text,
        evidence_confirmations=body.evidence_confirmations,
        **attachments,
    )


@router.post("/cases/{case_id}/qs-action")
def qs_action(case_id: str, body: QSActionRequest, request: Request):
    return _call(
        _service(request).qs_review_action, case_id, body.actor_role, body.action,
        override_scope_label=body.override_scope_label,
        override_clause_ids=body.override_clause_ids,
        override_boq_ids=body.override_boq_ids,
        draft_markdown=body.draft_markdown,
        waive_evidence_ids=body.waive_evidence_ids,
        reason=body.reason,
        **(body.model_extra or {}),
    )


@router.post("/cases/{case_id}/pm-action")
def pm_action(case_id: str, body: ActionRequest, request: Request):
    return _call(_service(request).pm_review_action, case_id, body.actor_role, body.action, reason=body.reason)


@router.get("/cases/{case_id}/export")
def export_case(case_id: str, request: Request, format: str = "md", version: int | None = None):
    try:
        artifact = _service(request).get_export(case_id, format, version)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if format == "pdf":
        return Response(content=artifact, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{case_id}.pdf"'})
    if format != "md":
        raise HTTPException(status_code=422, detail="format must be md or pdf")
    return Response(content=artifact, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{case_id}.md"'})


@router.post("/cases/{case_id}/mark-sent")
def mark_sent(case_id: str, body: ActionRequest, request: Request):
    return _call(_service(request).mark_sent_to_client, case_id, body.actor_role)


@router.post("/cases/{case_id}/client-response")
def client_response(case_id: str, body: ClientResponseRequest, request: Request):
    return _call(
        _service(request).record_client_response, case_id, body.actor_role, body.outcome,
        body.reopen_for_revision, body.notes,
    )
