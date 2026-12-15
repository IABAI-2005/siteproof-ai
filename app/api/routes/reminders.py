"""Reminder evaluation and notification listing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.coordinator.reminders import check_reminders as evaluate_reminders

router = APIRouter()


class ReminderCheckRequest(BaseModel):
    project_id: str | None = None
    simulated_days_offset: int = Field(default=0, ge=0)


def _repository(request: Request):
    repository = getattr(request.app.state, "repository", None)
    if repository is None:
        service = getattr(request.app.state, "coordinator_service", None)
        repository = getattr(service, "repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="Repository is not configured")
    return repository


@router.post("/reminders/check")
def trigger_reminders(body: ReminderCheckRequest, request: Request):
    service = getattr(request.app.state, "coordinator_service", None)
    if service is not None:
        reminders = service.check_reminders(
            project_id=body.project_id,
            simulated_days_offset=body.simulated_days_offset,
        )
    else:
        reminders = evaluate_reminders(
            _repository(request),
            project_id=body.project_id,
            simulated_days_offset=body.simulated_days_offset,
        )
    return jsonable_encoder(reminders)


@router.get("/reminders")
def list_reminders(request: Request, project_id: str | None = None):
    return jsonable_encoder(_repository(request).list_reminders(project_id))
