---

description: "Task list for SiteProof AI implementation organized by user story and phased plan"
---

# Tasks: SiteProof AI End-to-End Case Lifecycle & Evaluation

**Input**: Design documents from `specs/001-core-case-lifecycle/` (`spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/`, `quickstart.md`)
**Organization**: Tasks follow `spec.md` user story priorities (**P1 first**, then **P2**, with **Evaluation Harness before Streamlit UI** per `plan.md`, and **dev/test set authoring started in Phase 2**). Every task is sized to ~0.5–1 day and tagged with its Track (1–7) and Owner from `plan.md`.
**Tests**: Every track writes unit tests for its own modules; Track 7 owns cross-module integration tests (`tests/test_integration_e2e.py`) and evaluation (`eval/`).

## Format: `- [ ] TXXX [P?] [USx?] [Track N — Owner] Description with file path (depends on ...; verify: ...)`

---

## Phase 1: Setup (Shared Infrastructure — Plan Phase 1)

**Purpose**: Initialize Python package metadata, environment configuration template, and repository directories without writing application logic yet.

- [X] T001 [Track 1 — Mohamed Khafagy] Create repository package structure (`app/`, `ui/`, `data/`, `eval/`, `tests/`) and dependency manifest in `pyproject.toml` (depends on none; verify: `python -m pip check` or `pip install -e . --dry-run` resolves cleanly)
- [X] T002 [P] [Track 2 — Ismail Ahmed] Create environment variable template matching `contracts/agent_messages.md` (`LLM_PROVIDER`, `LLM_MODEL=gemini-3.5-flash`, Whisper, embeddings, thresholds) in `.env.example` (depends on none; verify: inspect keys match `contracts/agent_messages.md` Section 2)
- [X] T003 [P] [Track 1 — Mohamed Khafagy] Create `Pydantic Settings` loader reading `.env` defaults (`CONFIDENCE_THRESHOLD`, reminder days, DB/Chroma paths, provider config) in `app/config.py` and `app/__init__.py` (depends on T001, T002; verify: `python -c "from app.config import Settings; s=Settings(); assert s.llm_model=='gemini-3.5-flash'"`)

---

## Phase 2: Foundational (Blocking Prerequisites + Seed Data & Early Dataset Authoring — Plan Phases 1–2)

**Purpose**: Build domain models, SQLite repository, `.env` provider adapters, deterministic ingestion pipeline, pre-seeded synthetic project, and start team-labelled dev/test sets before any user story phase begins.

**⚠️ CRITICAL**: No user story work begins until T004–T015 are complete (T016–T017 dataset authoring starts here in parallel and finishes before Phase 9).

- [X] T004 [Track 1 — Mohamed Khafagy] Implement canonical domain enums (`CaseStatus`, `UserRole`, `ScopeLabel`, `InputModality`, `InstructionForm`, `EvidenceStatus`, `ClientOutcome`, `ClosureReason`) citing `data-model.md` Section 1 in `app/domain/enums.py` (depends on T001; verify: `pytest tests/test_domain_and_db.py -k enums`)
- [X] T005 [Track 1 — Mohamed Khafagy] Implement Pydantic domain models with exact constrained fields citing `data-model.md` (`Project.project_id`, `ContractClause.clause_id`, `ContractClause.required_evidence_hints`, `BOQItem.item_code`, `BOQItem.quantity`, `BOQItem.unit_rate`, `BOQItem.section`, `CaseRecord.status`, `CaseRecord.auto_round_count`, `CaseRecord.max_rounds_reached`, `CaseRecord.needs_info_prompts`, `CaseRecord.client_sent_at`, `CaseRecord.client_outcome`, `CaseRecord.closure_reason`, `InstructionRecord.work`, `InstructionRecord.requested_quantity`, `InstructionRecord.installed_quantity`, `InstructionRecord.boq_quantity`, `InstructionRecord.location`, `InstructionRecord.deadline`, `InstructionRecord.requester`, `InstructionRecord.form`, `InstructionRecord.field_confidences`, `InstructionRecord.missing_fields`, `ScopeAssessment.scope_label`, `ScopeAssessment.confidence`, `ScopeAssessment.conflict_detected`, `ScopeAssessment.zero_match`, `ScopeAssessment.cited_clause_ids`, `ScopeAssessment.cited_boq_ids`, `EvidenceItem.name`, `EvidenceItem.source`, `EvidenceItem.status`, `EvidenceItem.attachment_path`, `EvidenceItem.waived_reason`, `VariationDraft.version`, `VariationDraft.body_markdown`, `VariationDraft.zero_boq_match_notice`, `VariationDraft.warnings`, `VariationDraft.disclaimer`, `VariationDraft.is_active`, `AgentMessage.sender`, `AgentMessage.recipient`, `AgentMessage.message_type`, `AgentMessage.payload_json`, `AuditEvent.actor_role`, `AuditEvent.original_value_json`, `AuditEvent.new_value_json`, `AuditEvent.reason`, `AuditEvent.blocked`, `ReminderRecord.target_status`, `ReminderRecord.days_elapsed`) in `app/domain/models.py` (depends on T004; verify: `pytest tests/test_domain_and_db.py -k models`)
- [X] T006 [P] [Track 1 — Mohamed Khafagy] Implement deterministic state transition matrix and role-permission map citing `data-model.md` Section 3 in `app/domain/transitions.py` (depends on T004; verify: `pytest tests/test_domain_and_db.py -k transitions`)
- [X] T007 [Track 1 — Mohamed Khafagy] Implement SQLite schema DDL and CRUD repository (projects, clauses, BOQ items, cases, versioned variation drafts, evidence items, typed `AgentMessage`s, `AuditEvent`s, `ReminderRecord`s) in `app/db/database.py` and `app/db/repository.py` (depends on T003, T005; verify: `pytest tests/test_domain_and_db.py -k repository`)
- [X] T008 [P] [Track 1 — Mohamed Khafagy] Write unit tests for enums, constrained models, state transition/role guards, and SQLite CRUD/draft versioning in `tests/test_domain_and_db.py` (depends on T004–T007; verify: `pytest tests/test_domain_and_db.py`)
- [X] T009 [P] [Track 2 — Ismail Ahmed] Define abstract `LLMClient` protocol (`generate_structured`, `generate_text`) and `.env`-driven factory with exponential-backoff rate-limit retries in `app/providers/llm_base.py` and `app/providers/llm_factory.py` (depends on T003; verify: `pytest tests/test_providers_and_api.py -k factory`)
- [X] T010 [P] [Track 2 — Ismail Ahmed] Implement Gemini client (`gemini-3.5-flash` structured output) and OpenAI-compatible drop-in client in `app/providers/gemini_client.py` and `app/providers/openai_client.py` (depends on T009; verify: `pytest tests/test_providers_and_api.py -k clients` with mocked SDK responses)
- [X] T011 [P] [Track 2 — Ismail Ahmed] Implement local `faster-whisper` transcription adapter (`transcribe(audio_bytes, filename)`) and local `sentence-transformers` embedding adapter for ChromaDB in `app/providers/stt_whisper.py` and `app/providers/embeddings.py` (depends on T003; verify: `pytest tests/test_providers_and_api.py -k local_adapters`)
- [X] T012 [P] [Track 3 — Omar Taha] Implement deterministic Contract PDF parser (clause ID detection + `Page-X-Chunk-Y` fallback) and BOQ CSV/Excel parser with column mapping/validation in `app/ingestion/contract_parser.py` and `app/ingestion/boq_parser.py` (depends on T005; verify: `pytest tests/test_ingestion.py -k parsers`)
- [X] T013 [Track 3 — Omar Taha] Implement ChromaDB + SQLite ingestion indexer (`index_project(...)`) in `app/ingestion/indexer.py` (depends on T007, T011, T012; verify: `pytest tests/test_ingestion.py -k indexer`)
- [X] T014 [Track 3 — Omar Taha] Create pre-seeded synthetic construction project (~15–25 English contract clauses including procedural-only notice rules and a scope/qty conflict case, ~25–40 BOQ lines) and startup seed script in `data/seed_project/` (depends on T013; verify: `pytest tests/test_ingestion.py -k seed_project`)
- [X] T015 [P] [Track 3 — Omar Taha] Write ingestion unit tests covering numbered vs unnumbered PDFs, malformed BOQ columns, column mapping, and seed retrieval in `tests/test_ingestion.py` (depends on T012–T014; verify: `pytest tests/test_ingestion.py`)
- [X] T016 [P] [Track 7 — Mohamed Wagde] Author initial team-verified dev set (`~5–8` threshold-tuning cases anchored to `data/seed_project/` IDs) matching `contracts/agent_messages.md` schema in `data/dev_set/` (depends on T014; verify: JSON schema validation check + team peer review of labels)
- [X] T017 [P] [Track 7 — Mohamed Wagde] Author initial batch (`10–15` of `20–30`) team-verified test set cases covering all 4 scope labels, Arabic/mixed text, conflicts, zero-match, and `simulated_engineer_responses` in `data/test_set/` (depends on T014; verify: JSON schema validation check + team peer review confirming zero dev-set overlap)

**Checkpoint**: Foundation, providers, seed project, and initial datasets ready — User Story phases can now proceed in priority order (and in parallel across tracks).

---

## Phase 3: User Story 1 — Informal Instruction Intake, Scope Check & 3-Round `NEEDS_INFO` Loop (Priority: P1) 🎯 MVP

**Goal**: A Site Engineer submits an English, Arabic, or mixed text instruction under a project, gets an English `InstructionRecord`, a validated `ScopeAssessment`, a hybrid `EvidenceItem` checklist, and up to 3 automatic `NEEDS_INFO` rounds (with verbal missing-written-instruction warning exception and confidence threshold routing).

**Independent Test**: Submit an incomplete English or Arabic/mixed text instruction as `SITE_ENGINEER`, complete 1–2 `NEEDS_INFO` rounds with structured updates, verify `InstructionAgent` does not re-run when no new text is supplied, verify verbal `Possibly additional` missing only written instruction routes to `UNDER_REVIEW` with a draft and warning, and confirm full `AgentMessage` + `AuditEvent` logging.

### Tests for User Story 1

- [X] T018 [P] [US1] [Track 4 — Mahmoud Alshafey] Write unit tests (mocked `LLMClient`) for AR/EN/mixed extraction, 6 critical fields + optional `deadline`, scope classification, conflict vs procedural-clause distinction, zero-match, and hybrid evidence checklist in `tests/test_instruction_scope_agents.py` (depends on T005, T009; verify: `pytest tests/test_instruction_scope_agents.py`)
- [X] T019 [P] [US1] [Track 5 — Mamdouh Mohamed] Write unit tests for verbal-instruction missing-written warning reflex and initial 6-section variation draft template generation in `tests/test_variation_and_export.py` (depends on T005, T009; verify: `pytest tests/test_variation_and_export.py -k variation_agent`)
- [X] T020 [P] [US1] [Track 1 — Mohamed Khafagy] Add Coordinator US1 flow tests (role check, citation ID blocking, confidence threshold vs 3-round loop, verbal exception, structured `NEEDS_INFO` merge skipping `InstructionAgent`) to `tests/test_domain_and_db.py` (depends on T008; verify: `pytest tests/test_domain_and_db.py -k us1`)

### Implementation for User Story 1

- [X] T021 [P] [US1] [Track 4 — Mahmoud Alshafey] Implement Model-based `InstructionAgent` extracting English `InstructionRecord` (`data-model.md`: `work`, `requested_quantity`, `installed_quantity`, `boq_quantity`, `location`, `deadline`, `requester`, `form`, `field_confidences`, `missing_fields`) from AR/EN/mixed text in `app/agents/instruction_agent.py` (depends on T005, T009, T018; verify: `pytest tests/test_instruction_scope_agents.py -k instruction`)
- [X] T022 [P] [US1] [Track 4 — Mahmoud Alshafey] Implement Goal-based `ScopeAgent` (ChromaDB + SQLite retrieval, scope/qty/spec conflict vs procedural-clause distinction, zero-match handling, hybrid 4-core + clause-mandated `EvidenceItem` checklist) citing `data-model.md` `ScopeAssessment` & `EvidenceItem` in `app/agents/scope_agent.py` (depends on T005, T009, T013, T018; verify: `pytest tests/test_instruction_scope_agents.py -k scope`)
- [X] T023 [P] [US1] [Track 5 — Mamdouh Mohamed] Implement `VariationAgent` reflex rules (verbal missing written-instruction warning) and 6-section structured `VariationDraft` generator (disclaimer + non-contradiction + zero-BOQ-match notice) citing `data-model.md` `VariationDraft` in `app/agents/variation_agent.py` (depends on T005, T009, T019; verify: `pytest tests/test_variation_and_export.py -k variation_agent`)
- [X] T024 [US1] [Track 1 — Mohamed Khafagy] Implement `CoordinatorService.submit_instruction` (text path) and `submit_needs_info` (structured field merge, conditional `InstructionAgent` re-run, citation ID validation, `CONFIDENCE_THRESHOLD` routing, verbal exception, `auto_round_count` 0–3, typed `AgentMessage` + `AuditEvent` persistence) citing `contracts/coordinator_service.md` & `data-model.md` in `app/coordinator/coordinator.py` (depends on T006, T007, T021–T023; verify: `pytest tests/test_domain_and_db.py -k us1`)
- [X] T025 [US1] [Track 2 — Ismail Ahmed] Create FastAPI app bootstrap (`app/api/main.py`) with seed hook and US1 case endpoints (`POST /api/cases`, `POST /api/cases/{case_id}/needs-info`, `GET /api/cases`, `GET /api/cases/{case_id}`) delegating to `CoordinatorService` in `app/api/routes/cases.py` (depends on T014, T024; verify: `pytest tests/test_providers_and_api.py -k cases_us1`)

**Checkpoint**: User Story 1 (MVP core loop) is independently functional and testable via FastAPI `TestClient` and `CoordinatorService`.

---

## Phase 4: User Story 2 — Voice Note Transcript Review, Photo Evidence & Site Report Intake (Priority: P2)

**Goal**: Support local `faster-whisper` voice note transcription with mandatory pre-extraction engineer editing, photo uploads stored as evidence with caption-only extraction, and PDF/TXT site report text extraction.

**Independent Test**: Upload an audio clip via `transcribe_voice`, edit the returned transcript before calling `submit_instruction`, and separately submit a photo+caption and a PDF/TXT report verifying stored photo attachment and extracted English `InstructionRecord`.

- [X] T026 [P] [US2] [Track 3 — Omar Taha] Implement PDF/TXT site report text extractor (rejecting empty/corrupted/unsupported files clearly) in `app/ingestion/report_parser.py` and add tests to `tests/test_ingestion.py` (depends on T012; verify: `pytest tests/test_ingestion.py -k report_parser`)
- [X] T027 [US2] [Track 1 — Mohamed Khafagy] Extend `CoordinatorService.transcribe_voice` and `submit_instruction` to handle `VOICE` (editable `transcript_text`), `PHOTO_CAPTION` (save file to evidence storage, extract from caption only), and `SITE_REPORT` (`report_parser`), plus attachment validation in `app/coordinator/coordinator.py` (depends on T011, T024, T026; verify: `pytest tests/test_domain_and_db.py -k us2_modalities`)
- [X] T028 [US2] [Track 2 — Ismail Ahmed] Add `POST /api/cases/transcribe` and multipart upload handling for `photo` / `report` on `POST /api/cases` and `POST /api/cases/{case_id}/needs-info` in `app/api/routes/cases.py`, plus route unit tests in `tests/test_providers_and_api.py` (depends on T025, T027; verify: `pytest tests/test_providers_and_api.py -k transcribe_and_uploads`)

**Checkpoint**: All 4 input modalities (Text, Voice+Edit, Photo+Caption, PDF/TXT Report) work end-to-end.

---

## Phase 5: User Story 3 — Automatic Escalation Cap & QS Review / Reclassification (Priority: P2)

**Goal**: Enforce unconditional escalation at `auto_round_count == 3` (`max_rounds_reached=True`) and support full QS review actions: confirm `Within scope` & close, reject & close, return to Engineer (`NEEDS_INFO` without counting/resetting automatic rounds), or override scope/citations/draft (preserving AI original + QS value + reason) and advance `Possibly additional` cases to `PM_APPROVAL`.

**Independent Test**: Drive an `Ambiguous` case through 3 incomplete rounds to verify auto-escalation to `UNDER_REVIEW`, override its label to `Possibly additional` (including zero-BOQ-match case), trigger/edit a draft, verify audit history retains original AI values, test QS send-back non-counting, and block invalid QS overrides (e.g., editing extracted fields or advancing `Ambiguous` to `PM_APPROVAL`).

- [X] T029 [P] [US3] [Track 1 — Mohamed Khafagy] Add unit tests for `max_rounds_reached` unconditional escalation, `qs_review_action` (all 4 branches, override audit preservation, draft non-contradiction check, max-round evidence waiver, blocked edits to raw/extracted/audit data) in `tests/test_domain_and_db.py` (depends on T024; verify: `pytest tests/test_domain_and_db.py -k us3_qs`)
- [X] T030 [US3] [Track 1 — Mohamed Khafagy] Implement `CoordinatorService.qs_review_action` citing `contracts/coordinator_service.md` & `data-model.md` (`AuditEvent.original_value_json`, `AuditEvent.new_value_json`, `AuditEvent.reason`, `EvidenceItem.waived_reason`, `CaseRecord.auto_round_count` non-resetting send-back, `PM_APPROVAL` guard) in `app/coordinator/coordinator.py` (depends on T024, T029; verify: `pytest tests/test_domain_and_db.py -k us3_qs`)
- [X] T031 [US3] [Track 2 — Ismail Ahmed] Add `POST /api/cases/{case_id}/qs-action` endpoint and HTTP `403`/`422` error mapping in `app/api/routes/cases.py` and route tests in `tests/test_providers_and_api.py` (depends on T025, T030; verify: `pytest tests/test_providers_and_api.py -k qs_action`)

**Checkpoint**: Complete Engineer <-> Coordinator <-> QS workflow works and is verified.

---

## Phase 6: User Story 5 — PM Approval, `reportlab` PDF/MD Export, `Mark Sent to Client` & Client Response (Priority: P2)

**Goal**: Implement sequential PM review (`PM_APPROVAL -> SUBMITTED` or return to QS), generate versioned Markdown + `reportlab` PDF Variation Requests upon `SUBMITTED`, support `Mark Sent to Client` (`AWAITING_CLIENT`), and record manual `Client Response` (`Accepted`, `Rejected`, or `Revised` Close vs Reopen preserving prior `VariationDraft` versions).

**Independent Test**: Advance a QS-approved case through `PM_APPROVAL` -> `SUBMITTED`, download and validate Markdown and `reportlab` PDF contents, call `Mark Sent to Client` (`AWAITING_CLIENT`), record `Revised` -> Reopen (`UNDER_REVIEW`), and confirm Draft v1 remains preserved alongside Draft v2.

- [X] T032 [P] [US5] [Track 5 — Mamdouh Mohamed] Implement `VariationExporter` rendering the 6-section Variation Request to Markdown and pure-Python `reportlab` PDF (with draft `version`, disclaimer, and QS/PM sign-off block) in `app/export/variation_exporter.py` and add PDF/MD tests in `tests/test_variation_and_export.py` (depends on T005, T023; verify: `pytest tests/test_variation_and_export.py -k export`)
- [X] T033 [US5] [Track 1 — Mohamed Khafagy] Implement `CoordinatorService.pm_review_action`, `mark_sent_to_client`, and `record_client_response` (enforcing `PM` gate, invoking `VariationExporter`, setting `CaseRecord.client_sent_at`, handling `ClientOutcome.REVISED` Close vs Reopen with `VariationDraft.version` increment) in `app/coordinator/coordinator.py` and unit tests in `tests/test_domain_and_db.py` (depends on T030, T032; verify: `pytest tests/test_domain_and_db.py -k us5_pm_client`)
- [X] T034 [US5] [Track 2 — Ismail Ahmed] Add `POST /api/cases/{case_id}/pm-action`, `GET /api/cases/{case_id}/export`, `POST /api/cases/{case_id}/mark-sent`, and `POST /api/cases/{case_id}/client-response` endpoints in `app/api/routes/cases.py` and route tests in `tests/test_providers_and_api.py` (depends on T031, T033; verify: `pytest tests/test_providers_and_api.py -k pm_export_client`)

**Checkpoint**: Full 7-state lifecycle (`RECEIVED` -> `CLOSED`) and `reportlab` export work end-to-end.

---

## Phase 7: User Story 6 — Multi-Project Contract & BOQ Upload + Column Mapping API (Priority: P2)

**Goal**: Expose multi-project creation with Contract PDF + BOQ CSV/Excel upload, column mapping/validation errors, and project document inspection endpoints alongside the pre-seeded sample project.

**Independent Test**: List the pre-seeded project via `GET /api/projects`, upload a new Contract PDF and BOQ CSV with custom column headers mapped via `POST /api/projects`, verify `422` error on missing required columns with no partial project persisted, and inspect clauses/BOQ via `GET /api/projects/{id}/documents`.

- [X] T035 [P] [US6] [Track 2 — Ismail Ahmed] Implement `GET /api/projects`, `POST /api/projects` (multipart PDF + BOQ + column mapping JSON, atomic rollback on validation error), and `GET /api/projects/{project_id}/documents` in `app/api/routes/projects.py` (depends on T013, T025; verify: `pytest tests/test_providers_and_api.py -k projects`)
- [X] T036 [US6] [Track 2 — Ismail Ahmed] Add API tests for project creation, valid/invalid BOQ column mapping (`422`), and unnumbered PDF chunk retrieval in `tests/test_providers_and_api.py` (depends on T035; verify: `pytest tests/test_providers_and_api.py -k projects`)

---

## Phase 8: User Story 7 — Time-Based Reflex Reminders & Notifications (Priority: P2)

**Goal**: Implement simple reflex reminder rules for `NEEDS_INFO` and `AWAITING_CLIENT` (starting only after `client_sent_at`), recording alerts in `ReminderRecord` and `AuditEvent`, with `simulated_days_offset` support.

**Independent Test**: Trigger `check_reminders(simulated_days_offset=6)` on cases in `NEEDS_INFO`, `SUBMITTED` (unsent), and `AWAITING_CLIENT` (`Mark Sent to Client` done); verify reminders fire for `NEEDS_INFO` and `AWAITING_CLIENT` only and never duplicate unlogged alerts.

- [X] T037 [P] [US7] [Track 1 — Mohamed Khafagy] Implement reflex reminder evaluator `check_reminders` (`NEEDS_INFO` & `AWAITING_CLIENT` post-`client_sent_at`, deduplication, `AuditEvent` logging) in `app/coordinator/reminders.py` and unit tests in `tests/test_domain_and_db.py` (depends on T007, T033; verify: `pytest tests/test_domain_and_db.py -k reminders`)
- [X] T038 [US7] [Track 2 — Ismail Ahmed] Implement `POST /api/reminders/check` and `GET /api/reminders` in `app/api/routes/reminders.py` and route tests in `tests/test_providers_and_api.py` (depends on T025, T037; verify: `pytest tests/test_providers_and_api.py -k reminders`)

---

## Phase 9: User Story 8 — Automated Evaluation Harness, Baselines & Threshold Tuning (Priority: P2 — Plan Phase 5, BEFORE Streamlit UI)

**Goal**: Finalize team-authored dev and test datasets, build disk-cached rate-limit-resilient evaluation runner calling the **exact same `CoordinatorService` methods** as FastAPI/UI (zero parallel code path), tune `CONFIDENCE_THRESHOLD` on `dev_set` only, and report Full (final), Full (first-turn), Single-Prompt Baseline, and Fixed No-Loop Pipeline on `test_set`.

**Independent Test**: Dry-run `eval/run_eval.py` on cached cases verifying `CoordinatorService` invocation, cache hits, rate-limit retries, and dev/test isolation; then run dev threshold sweep and full 4-way benchmark on `data/test_set/`.

- [X] T039 [P] [US8] [Track 7 — Mohamed Wagde] Finalize `data/test_set/` (`26` diverse synthetic cases with `simulated_engineer_responses`) and `data/dev_set/` (`7` tuning cases, strictly disjoint) in `data/dev_set/` and `data/test_set/` — author-labelled (single author, not independently verified) (depends on T016, T017; verify: dataset validator confirms 24–30 test cases, 0 ID/input overlap with `dev_set`, Arabic characters on `ar`/`mixed_ar_en`, requested quantities present in input, and all ground-truth clause/BOQ IDs exist in `data/seed_project/`)
- [X] T040 [P] [US8] [Track 7 — Mohamed Wagde] Implement SHA-256 disk LLM response cache wrapper (`CachedLLMClient` implementing `LLMClient` with rate-limit retries) in `eval/cache.py` (depends on T009; verify: `pytest tests/test_eval_cache.py`)
- [X] T041 [P] [US8] [Track 7 — Mohamed Wagde] Implement Single-Prompt Baseline and Fixed No-Loop Pipeline (using the same project index and `CachedLLMClient`) in `eval/baselines.py` (depends on T013, T021, T022, T040; verify: `pytest tests/test_eval_baselines.py`)
- [X] T042 [US8] [Track 7 — Mohamed Wagde] Implement `eval/run_eval.py` calling `CoordinatorService.submit_instruction` and `submit_needs_info` directly (using `simulated_engineer_responses` per missing item, isolated temp SQLite/Chroma per run) to compute extraction accuracy, scope accuracy, `Possibly additional` recall, evidence completeness, invalid action rate, human intervention rate, and latency for Full (final), Full (first-turn), Single-Prompt, and Fixed No-Loop in `eval/run_eval.py` (depends on T024, T039–T041; verify: `pytest tests/test_eval_runner.py -k run_eval_dry`)
- [ ] T043 [US8] [Track 7 — Mohamed Wagde] Execute dev-set confidence threshold sweep (`python -m eval.run_eval --split dev --sweep-thresholds ...`) and full 4-way test benchmark (`python -m eval.run_eval --split test`), recording measured baseline comparison output in `eval/results_summary.md` (depends on T042; verify: dev set excluded from test report; cache hits verified on re-run)

**Checkpoint**: Evaluation harness and baselines complete and verified via the shared `CoordinatorService` code path **before** UI construction begins.

---

## Phase 10: User Story 4 & Streamlit Multi-Role UI (Priority: P3 — Plan Phase 6, AFTER Evaluation Harness)

**Goal**: Build the passwordless 3-role Streamlit UI backed by FastAPI endpoints, enforcing role boundaries, exposing the Audit Timeline & Agent Message Trace, editable voice transcripts, QS overrides/waivers, PM `reportlab` PDF downloads, Client Response controls, multi-project upload + column mapping, and `+N days` reminder simulation.

**Independent Test**: Run `tests/test_ui_smoke.py` and execute the complete manual walkthrough in `quickstart.md` across Site Engineer, QS, and PM role views.

- [X] T044 [P] [US4] [Track 6 — Mohamed Mahmoud] Build shared UI components for Evidence Checklist, Warnings, Draft History, Audit Timeline (with original AI vs QS override diff), and Agent Message Trace viewer in `ui/components/case_timeline.py` (depends on T025, T031, T034; verify: `pytest tests/test_ui_smoke.py -k timeline_component`)
- [X] T045 [P] [US4] [Track 6 — Mohamed Mahmoud] Build Site Engineer view (4-modality intake, pre-extraction Whisper transcript editor, targeted `NEEDS_INFO` response form, read-only cross-stage case tracker) in `ui/views/engineer_view.py` (depends on T028, T044; verify: `pytest tests/test_ui_smoke.py -k engineer_view`)
- [X] T046 [P] [US4] [Track 6 — Mohamed Mahmoud] Build QS view (`UNDER_REVIEW` queue, max-rounds flag, scope/citation override + mandatory reason, max-round evidence waiver, draft generator/editor, send-back / reject / approve to PM, Mark Sent & Client Response controls) in `ui/views/qs_view.py` (depends on T031, T034, T044; verify: `pytest tests/test_ui_smoke.py -k qs_view`)
- [X] T047 [P] [US4] [Track 6 — Mohamed Mahmoud] Build PM view (`PM_APPROVAL` queue, return to QS, Approve & Submit with Markdown + `reportlab` PDF download buttons, Mark Sent to Client, Client Response Close/Reopen controls) in `ui/views/pm_view.py` (depends on T034, T044; verify: `pytest tests/test_ui_smoke.py -k pm_view`)
- [X] T048 [US4] [Track 6 — Mohamed Mahmoud] Build main Streamlit shell (passwordless role switcher, project selector + Contract/BOQ upload & column-mapping panel, Notifications feed + `Simulate +N days / Check Reminders` demo trigger) in `ui/streamlit_app.py` (depends on T035, T038, T045–T047; verify: `pytest tests/test_ui_smoke.py`)
- [X] T049 [P] [US4] [Track 6 — Mohamed Mahmoud] Write UI payload formatting, state helper, and Streamlit AppTest smoke tests in `tests/test_ui_smoke.py` (depends on T044–T048; verify: `pytest tests/test_ui_smoke.py`)

**Checkpoint**: All 3 role views and all 8 user stories are live and integrated.

---

## Phase 11: Polish & Cross-Cutting Integration QA

**Purpose**: Verify full cross-track integration, end-to-end invariants, documentation, and `quickstart.md` validation.

- [X] T050 [Track 7 — Mohamed Wagde] Write end-to-end FastAPI `TestClient` + `CoordinatorService` integration suite (`tests/test_integration_e2e.py`) testing: full 7-state walkthrough, 3-round escalation cap, QS send-back non-counting, verbal-instruction warning non-blocking, hallucinated citation blocking, unauthorized role `403`, `Revised` draft versioning, `+N days` reminders, and eval cache/baselines dry-run (depends on T034, T035, T038, T042; verify: `pytest tests/test_integration_e2e.py`)
- [X] T051 [P] [Track 2 — Ismail Ahmed] Write repository setup, `.env` Gemini/OpenAI switching, FastAPI/Streamlit run commands, and evaluation instructions in `README.md` (depends on T043, T048; verify: follow setup steps from clean shell)
- [X] T052 [Track 7 — Mohamed Wagde] Execute full `pytest tests/` suite and end-to-end `specs/001-core-case-lifecycle/quickstart.md` walkthrough across all roles and record pass status (depends on T048–T051; verify: `pytest tests/` exits 0 with all checks green)

---

## Dependencies & Execution Order

### Phase & Story Dependency Graph

```text
Phase 1 (Setup: T001-T003)
  └──> Phase 2 (Foundational + Seed + Early Datasets: T004-T017)
         ├──> Phase 3: US1 (P1 MVP — Core Loop: T018-T025)
         │      ├──> Phase 4: US2 (P2 — Voice/Photo/Report: T026-T028)
         │      └──> Phase 5: US3 (P2 — 3-Round Cap & QS Review: T029-T031)
         │             └──> Phase 6: US5 (P2 — PM Approval, reportlab PDF, Client Response: T032-T034)
         │                    └──> Phase 8: US7 (P2 — Reflex Reminders: T037-T038)
         ├──> Phase 7: US6 (P2 — Multi-Project Upload API: T035-T036)
         ├──> Phase 9: US8 (P2 — Evaluation Harness & Baselines [BEFORE UI]: T039-T043) ── depends on T024, T016-T017
         └──> Phase 10: US4 + Streamlit UI (P3 [AFTER Evaluation]: T044-T049) ── depends on APIs + US1-US7
                └──> Phase 11: Polish & Integration QA (T050-T052)
```

### Parallel Opportunities by Track
- **Phase 2 parallel wave** (after T005): Track 1 (`T006`, `T007`, `T008`), Track 2 (`T009`, `T010`, `T011`), and Track 3 (`T012`, `T013`, `T014`, `T015`) run concurrently; once `T014` lands, Track 7 (`T016`, `T017`) starts authoring `dev_set` and `test_set` immediately.
- **Phase 3 (`US1`) parallel wave**: Track 4 (`T021`, `T022`) and Track 5 (`T023`) build the three agents in parallel while Track 1 prepares Coordinator US1 tests (`T020`).
- **Phases 4–8 parallel wave**: Once `T024`/`T025` land, Track 3 (`T026`), Track 5 (`T032`), and Track 2 (`T035`) work in parallel on report parsing, `reportlab` PDF export, and multi-project API routes.
- **Phase 10 parallel wave**: Within `ui/`, Track 6 can split or parallelize `case_timeline.py`, `engineer_view.py`, `qs_view.py`, and `pm_view.py` once API contracts stabilize.

---

## Implementation Strategy

### MVP First (`US1` P1)
1. Complete **Phase 1 (Setup)** + **Phase 2 (Foundational + Seed Project + Initial Datasets)**.
2. Complete **Phase 3 (`US1` P1)** — delivers the full working multi-agent extraction, scope check, hybrid checklist, and 3-round `NEEDS_INFO` core loop callable via Python and FastAPI.
3. Incrementally add `US2` (Voice/Photo/Report), `US3` (QS Review), `US5` (PM + `reportlab` PDF + Client Tracking), `US6` (Multi-Project Upload), `US7` (Reflex Reminders), **Phase 9 (`US8` Evaluation Harness + Baselines)**, **Phase 10 (`US4` + Streamlit UI)**, and **Phase 11 (E2E QA)**.

---

## Phase 12: Convergence

- [X] T053 Wire default SQLite repository, seed-project startup hook, and optional `.env` CoordinatorService initialization on `app = create_app(seed_on_startup=True)` in `app/api/main.py` so `uvicorn app.api.main:app` serves the pre-seeded project out of the box per FR-001/SC-007 (partial)
- [X] T054 Align `CoordinatorService.CRITICAL_FIELDS` to the 6 spec critical fields (`work`, `requested_quantity`, `installed_quantity`, `location`, `requester`, `form`) instead of `boq_quantity` in `app/coordinator/coordinator.py` per FR-006/FR-011 (contradicts)
- [X] T055 Extend `ScopeAgent._build_evidence` in `app/agents/scope_agent.py` to append non-core clause-mandated `required_evidence_hints` from cited clauses to the hybrid checklist per FR-010 (partial)
- [X] T056 Forward optional `reason` on `POST /api/cases/{case_id}/pm-action` in `app/api/routes/cases.py` to `CoordinatorService.pm_review_action` per FR-020/contracts (partial)
