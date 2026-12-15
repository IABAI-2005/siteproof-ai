"""Simple reflex reminder rules for stalled NEEDS_INFO and AWAITING_CLIENT cases."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.config import Settings
from app.db.repository import Repository
from app.domain.enums import CaseStatus, UserRole
from app.domain.models import AuditEvent, CaseRecord, ReminderRecord


def _elapsed_days(since: datetime, effective_now: datetime) -> int:
    start = since if since.tzinfo is not None else since.replace(tzinfo=timezone.utc)
    delta = effective_now - start
    return max(0, int(delta.total_seconds() // 86400))


def _evaluate_case_reminder(
    case: CaseRecord,
    effective_now: datetime,
    needs_info_days: int,
    awaiting_client_days: int,
) -> tuple[CaseStatus, int, str] | None:
    if case.status is CaseStatus.NEEDS_INFO:
        elapsed = _elapsed_days(case.updated_at, effective_now)
        if elapsed >= needs_info_days:
            return (
                CaseStatus.NEEDS_INFO,
                elapsed,
                f"Case {case.case_id} has awaited Site Engineer information for {elapsed} days.",
            )
    elif case.status is CaseStatus.AWAITING_CLIENT and case.client_sent_at is not None:
        elapsed = _elapsed_days(case.client_sent_at, effective_now)
        if elapsed >= awaiting_client_days:
            return (
                CaseStatus.AWAITING_CLIENT,
                elapsed,
                f"Case {case.case_id} has awaited Client response for {elapsed} days since submission.",
            )
    return None


def check_reminders(
    repository: Repository,
    *,
    project_id: str | None = None,
    simulated_days_offset: int = 0,
    needs_info_days: int | None = None,
    awaiting_client_days: int | None = None,
    now: datetime | None = None,
) -> list[ReminderRecord]:
    settings = Settings()
    ni_threshold = settings.needs_info_reminder_days if needs_info_days is None else needs_info_days
    client_threshold = settings.awaiting_client_reminder_days if awaiting_client_days is None else awaiting_client_days
    effective_now = (now or datetime.now(timezone.utc)) + timedelta(days=simulated_days_offset)

    existing_keys = {
        (reminder.case_id, reminder.target_status)
        for reminder in repository.list_reminders(project_id)
    }
    created: list[ReminderRecord] = []
    for case in repository.list_cases(project_id):
        trigger = _evaluate_case_reminder(case, effective_now, ni_threshold, client_threshold)
        if trigger is None:
            continue
        target_status, days_elapsed, message = trigger
        if (case.case_id, target_status) in existing_keys:
            continue
        reminder = ReminderRecord(
            reminder_id=f"REM-{uuid4().hex}",
            case_id=case.case_id,
            target_status=target_status,
            days_elapsed=days_elapsed,
            message=message,
        )
        repository.save_reminder(reminder)
        repository.save_audit(AuditEvent(
            event_id=f"AUDIT-{uuid4().hex}",
            case_id=case.case_id,
            actor_role=UserRole.SYSTEM,
            action="reminder_triggered",
            from_status=case.status,
            to_status=case.status,
            reason=message,
        ))
        existing_keys.add((case.case_id, target_status))
        created.append(reminder)
    return created
