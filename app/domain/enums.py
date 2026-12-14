"""Canonical domain enumerations for the SiteProof lifecycle."""

from enum import Enum


class CaseStatus(str, Enum):
    RECEIVED = "RECEIVED"
    NEEDS_INFO = "NEEDS_INFO"
    UNDER_REVIEW = "UNDER_REVIEW"
    PM_APPROVAL = "PM_APPROVAL"
    SUBMITTED = "SUBMITTED"
    AWAITING_CLIENT = "AWAITING_CLIENT"
    CLOSED = "CLOSED"


class UserRole(str, Enum):
    SITE_ENGINEER = "SITE_ENGINEER"
    QS = "QS"
    PM = "PM"
    SYSTEM = "SYSTEM"


class ScopeLabel(str, Enum):
    WITHIN_SCOPE = "Within scope"
    POSSIBLY_ADDITIONAL = "Possibly additional"
    AMBIGUOUS = "Ambiguous"
    INSUFFICIENT_INFO = "Insufficient information"


class InputModality(str, Enum):
    TEXT = "TEXT"
    VOICE = "VOICE"
    PHOTO_CAPTION = "PHOTO_CAPTION"
    SITE_REPORT = "SITE_REPORT"


class InstructionForm(str, Enum):
    VERBAL = "verbal"
    WRITTEN = "written"
    UNKNOWN = "unknown"


class EvidenceStatus(str, Enum):
    PRESENT = "present"
    MISSING = "missing"
    WARNING = "warning"
    WAIVED = "waived"


class ClientOutcome(str, Enum):
    ACCEPTED = "Accepted"
    REJECTED = "Rejected"
    REVISED = "Revised"


class ClosureReason(str, Enum):
    CONFIRMED_WITHIN_SCOPE = "CONFIRMED_WITHIN_SCOPE"
    QS_REJECTED = "QS_REJECTED"
    CLIENT_ACCEPTED = "CLIENT_ACCEPTED"
    CLIENT_REJECTED = "CLIENT_REJECTED"
    CLIENT_REVISED_CLOSED = "CLIENT_REVISED_CLOSED"
