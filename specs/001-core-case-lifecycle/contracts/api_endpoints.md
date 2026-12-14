# Interface Contract: FastAPI REST Endpoints (`app/api/routes/*`)

**Role Header / Parameter**: Every state-changing request carries `actor_role` (`SITE_ENGINEER`, `QS`, `PM`) from the UI role switcher and delegates directly to `CoordinatorService` or `IngestionIndexer`.

## Projects (`app/api/routes/projects.py`)
- `GET /api/projects` — List projects (includes pre-seeded synthetic sample project).
- `POST /api/projects` — Create project with Contract (PDF) + BOQ (CSV/Excel) + optional BOQ column mapping JSON; returns indexed clause/BOQ counts or clear column-mapping validation error (`422`).
- `GET /api/projects/{project_id}/documents` — Return indexed `ContractClause`s and `BOQItem`s for citation inspection and UI display.

## Cases (`app/api/routes/cases.py`)
- `GET /api/cases?project_id=...&role=...` — List cases for project (filtered/annotated for role view).
- `GET /api/cases/{case_id}` — Full `CaseDetail`: `InstructionRecord`, `ScopeAssessment`, `EvidenceItem[]`, warnings, active & historical `VariationDraft[]`, `AgentMessage[]`, `AuditEvent[]`.
- `POST /api/cases/transcribe` — Multipart audio upload -> calls `CoordinatorService.transcribe_voice()` -> returns editable transcript.
- `POST /api/cases` — Submit text, confirmed voice transcript, photo+caption, or PDF/TXT report -> calls `CoordinatorService.submit_instruction()`.
- `POST /api/cases/{case_id}/needs-info` — Site Engineer submits structured answers, optional photo, and/or optional additional text -> calls `CoordinatorService.submit_needs_info()`.
- `POST /api/cases/{case_id}/qs-action` — Calls `CoordinatorService.qs_review_action()`.
- `POST /api/cases/{case_id}/pm-action` — Calls `CoordinatorService.pm_review_action()`.
- `GET /api/cases/{case_id}/export?version=...&format=md|pdf` — Download generated Markdown or `reportlab` PDF variation request (`SUBMITTED` or later).
- `POST /api/cases/{case_id}/mark-sent` — Calls `CoordinatorService.mark_sent_to_client()`.
- `POST /api/cases/{case_id}/client-response` — Calls `CoordinatorService.record_client_response()`.

## Reminders (`app/api/routes/reminders.py`)
- `POST /api/reminders/check` — Body `{ "project_id": "...", "simulated_days_offset": 0 }` -> calls `CoordinatorService.check_reminders()`.
- `GET /api/reminders?project_id=...` — List recorded notifications for UI panel.

## Error Mapping
- `PermissionError` (role violation / forbidden edit) -> HTTP `403` with audit-logged reason.
- `CitationValidationError` / `ValueError` (invalid transition, bad column mapping, draft contradiction) -> HTTP `422`.
