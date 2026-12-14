"""Deterministic lifecycle transitions and role permissions."""

from .enums import CaseStatus, UserRole


ALLOWED_TRANSITIONS: dict[CaseStatus, set[CaseStatus]] = {
    CaseStatus.RECEIVED: {CaseStatus.NEEDS_INFO, CaseStatus.UNDER_REVIEW},
    CaseStatus.NEEDS_INFO: {CaseStatus.NEEDS_INFO, CaseStatus.UNDER_REVIEW},
    CaseStatus.UNDER_REVIEW: {CaseStatus.CLOSED, CaseStatus.NEEDS_INFO, CaseStatus.PM_APPROVAL},
    CaseStatus.PM_APPROVAL: {CaseStatus.UNDER_REVIEW, CaseStatus.SUBMITTED},
    CaseStatus.SUBMITTED: {CaseStatus.AWAITING_CLIENT},
    CaseStatus.AWAITING_CLIENT: {CaseStatus.CLOSED, CaseStatus.UNDER_REVIEW},
    CaseStatus.CLOSED: set(),
}

ROLE_PERMISSIONS: dict[str, set[UserRole]] = {
    "submit_instruction": {UserRole.SITE_ENGINEER},
    "submit_needs_info": {UserRole.SITE_ENGINEER},
    "qs_review": {UserRole.QS},
    "pm_review": {UserRole.PM},
    "mark_sent_to_client": {UserRole.PM, UserRole.QS},
    "client_response": {UserRole.PM, UserRole.QS},
    "check_reminders": {UserRole.SYSTEM, UserRole.PM, UserRole.QS},
}


def can_transition(current: CaseStatus, target: CaseStatus) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def can_perform(action: str, role: UserRole) -> bool:
    return role in ROLE_PERMISSIONS.get(action, set())
