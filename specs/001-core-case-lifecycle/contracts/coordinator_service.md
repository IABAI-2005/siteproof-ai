# Interface Contract: Coordinator & Application Service (`app/coordinator/coordinator.py`)

**Purpose**: Single deterministic orchestration interface shared identically by FastAPI routes (`app/api/routes/*` -> Streamlit UI) **and** the evaluation harness (`eval/run_eval.py`), guaranteeing zero parallel code paths.

## Service Methods

1. **`transcribe_voice(audio_bytes, filename) -> TranscriptResult`**
   - Runs local `faster-whisper` and returns `{ transcript, detected_language }`. Does **not** run extraction yet.
2. **`submit_instruction(project_id, actor_role, modality, raw_text=None, transcript_text=None, photo_bytes=None, photo_filename=None, report_bytes=None, report_filename=None) -> CaseDetail`**
   - Requires `actor_role == SITE_ENGINEER` (else logs blocked `AuditEvent` and raises `PermissionError`).
   - Validates attachments/inputs; stores photo evidence or extracts report text; persists case in `RECEIVED`.
   - Runs `InstructionAgent` -> `ScopeAgent` (validated against project index) -> `VariationAgent` (if `Possibly additional` & ready) -> routes to `NEEDS_INFO` or `UNDER_REVIEW` via deterministic rules.
3. **`submit_needs_info(case_id, actor_role, structured_updates: dict, additional_text: str | None = None, photo_bytes=None, photo_filename=None) -> CaseDetail`**
   - Requires `actor_role == SITE_ENGINEER` and `status == NEEDS_INFO`.
   - Merges structured fields (`requester`, `installed_quantity`, etc.) & photo directly into `CaseState`.
   - Re-runs `InstructionAgent` **only** if `additional_text` (or new confirmed transcript) is non-empty.
   - Always re-runs `ScopeAgent`; increments `auto_round_count` unless the entry to `NEEDS_INFO` was a QS send-back.
   - Enforces `auto_round_count >= 3` unconditional escalation to `UNDER_REVIEW` (`max_rounds_reached=True`).
4. **`qs_review_action(case_id, actor_role, action, override_scope_label=None, override_clause_ids=None, override_boq_ids=None, draft_markdown=None, waive_evidence_ids=None, reason=None) -> CaseDetail`**
   - Requires `actor_role == QS` and `status == UNDER_REVIEW`.
   - Supported `action` values:
     - `CONFIRM_WITHIN_SCOPE_CLOSE`: requires `Within scope`, transitions to `CLOSED`.
     - `REJECT_CLOSE`: transitions to `CLOSED`.
     - `RETURN_TO_ENGINEER`: transitions to `NEEDS_INFO` (neither resets nor counts toward `auto_round_count`).
     - `OVERRIDE_AND_DRAFT`: validates `override_clause_ids`/`override_boq_ids` exist in project index, preserves original AI values + QS override + mandatory `reason` in `AuditEvent`, triggers/updates `VariationDraft` (including explicit zero-BOQ-match notice when overridden with no matching BOQ item).
     - `APPROVE_TO_PM`: blocks unless resolved scope is `POSSIBLY_ADDITIONAL`, active `VariationDraft` exists without contradicting recorded case fields, and no unwaived missing non-verbal evidence remains (waiver allowed only if `max_rounds_reached=True` with mandatory `reason`). Transitions to `PM_APPROVAL`.
   - Hard-blocks direct edits to raw inputs, transcripts, extracted instruction fields, or audit/message history.
5. **`pm_review_action(case_id, actor_role, action, reason=None) -> CaseDetail`** *(Out of `001` core spec scope; planned per `DECISIONS.md` #2, #13, #22)*
   - Requires `actor_role == PM` and `status == PM_APPROVAL`.
   - `RETURN_TO_QS` -> `UNDER_REVIEW`; `APPROVE_AND_SUBMIT` -> `SUBMITTED` + generates versioned Markdown & `reportlab` PDF export.
6. **`mark_sent_to_client(case_id, actor_role) -> CaseDetail`** *(Planned per `DECISIONS.md` #13)*
   - Requires `actor_role in {PM, QS}` and `status == SUBMITTED`; sets `client_sent_at` and transitions to `AWAITING_CLIENT`.
7. **`record_client_response(case_id, actor_role, outcome: ClientOutcome, reopen_for_revision: bool = False, notes: str = "") -> CaseDetail`** *(Planned per `DECISIONS.md` #9, #20)*
   - Requires `actor_role in {PM, QS}` and `status == AWAITING_CLIENT`.
   - `ACCEPTED` / `REJECTED` -> `CLOSED`; `REVISED` -> either `CLOSED` or reopened to `UNDER_REVIEW` (preserving prior `VariationDraft` version).
8. **`check_reminders(project_id=None, simulated_days_offset: int = 0) -> list[ReminderRecord]`** *(Planned per `DECISIONS.md` #14)*
   - Evaluates reflex rules on `NEEDS_INFO` (`updated_at + N days`) and `AWAITING_CLIENT` (`client_sent_at + N days`).

## Hard Coordinator Invariants
- Every blocked action writes an `AuditEvent(blocked=True)` before raising `PermissionError` / `ValueError`.
- Any `ScopeAssessment` or QS override referencing a `clause_id` or `item_code` absent from the project's SQLite index raises `CitationValidationError` and is never persisted as accepted.
