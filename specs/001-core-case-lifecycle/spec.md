# Feature Specification: SiteProof AI End-to-End Case Lifecycle & Evaluation

**Feature Branch**: `001-core-case-lifecycle`

**Created**: 2026-12-15

**Status**: Draft

**Input**: User description: "Feature: the core case lifecycle for one project. ... (Expanded in place to cover all 24 decisions in DECISIONS.md: multi-project ingestion, full Engineer -> QS -> PM -> Client lifecycle, Markdown/PDF export, reflex reminders, and the automated evaluation harness with baselines.)"

## Clarifications

### Session 2026-12-15

- Q: How should the workflow resolve disagreements between the configurable confidence threshold and the 3-round `NEEDS_INFO` cap, including when all required evidence is already complete? → A: The 3-round automatic `NEEDS_INFO` cap always wins (`round >= 3` always escalates to `UNDER_REVIEW` regardless of confidence). In rounds 0–2, a low-confidence critical extracted field (e.g., quantity) still routes to `NEEDS_INFO` so the engineer can fix it; if all required fields/evidence are complete (remembering a missing written instruction alone does not count as incomplete evidence for verbal instructions) and only scope confidence is below threshold, escalate straight to `UNDER_REVIEW` without burning `NEEDS_INFO` rounds.
- Q: Which parts of a case may the Quantity Surveyor (QS) override during `UNDER_REVIEW`, and which records or blockers must remain non-overridable? → A: QS may override the scope label, cited existing clause/BOQ IDs, and variation draft text (and trigger a draft when overriding to `Possibly additional`), and may waive remaining missing-evidence blockers only on max-round auto-escalated cases with a mandatory audit reason. Raw inputs/transcripts, extracted instruction fields (wrong extracted values are corrected by sending the case back to the Site Engineer), fabricated IDs, and audit/message logs are non-overridable; every override must preserve both the original AI value and the QS value with a reason in the audit log, and the variation draft must not contradict the recorded case fields.
- Q: When a contract clause and a BOQ line point in different directions, how should the system classify and route the case? → A: A "conflict" means the contract clause and BOQ line disagree on scope, quantity, or specification; a clause that only sets a procedural requirement (such as a written variation notice) is not a conflict and is recorded as an evidence requirement or warning. On a genuine scope/quantity/specification conflict, flag it explicitly, cite both conflicting passages, and classify as `Ambiguous`. Collect missing site facts/evidence via `NEEDS_INFO` (up to 3 rounds) if incomplete, and escalate directly to `UNDER_REVIEW` once site evidence is complete—never asking the engineer to resolve the document conflict itself.
- Q: Which extracted instruction fields are "critical" for triggering `NEEDS_INFO` when their extraction confidence falls below the configurable threshold? → A: `work`, `requested_quantity`, `installed_quantity`, `location`, `requester`, and `form` are critical fields; `deadline` is optional and non-blocking when missing or low-confidence.
- Q: Must the QS resolve an `Ambiguous` or `Insufficient information` case before exiting `UNDER_REVIEW`, or can an unresolved label advance to `PM_APPROVAL`? → A: To advance to `PM_APPROVAL`, the QS must have the scope label set to `Possibly additional` (confirming or overriding to it) with a generated variation draft; `Within scope` and `Rejected` terminate at `CLOSED`, and unresolved `Ambiguous` or `Insufficient information` cases cannot advance to `PM_APPROVAL`. The QS may override to `Possibly additional` even when no matching BOQ line exists; in that case, the variation draft must state explicitly that no matching BOQ item was found and must not invent one.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Site Engineer Submits Informal Instruction & Completes Missing Evidence Loop (Priority: P1)

A Site Engineer receives an informal site instruction (as text/WhatsApp paste, a voice note, a photo with a caption, or a PDF/TXT site report) in Arabic, English, or mixed Arabic-English and submits it under a selected project. The system extracts an English structured instruction record (with per-field confidence and missing fields), evaluates it against the project's English contract clauses and Bill of Quantities (BOQ) lines, assigns a scope label with cited source IDs, and builds an evidence checklist. If required facts or evidence are missing (other than a missing written instruction alone on a verbal instruction) or confidence is below the configured threshold, the system opens the case as `NEEDS_INFO` and asks the engineer for the exact missing items. The engineer supplies those items across up to 3 automatic re-assessment rounds until the case is ready for Quantity Surveyor (QS) review.

**Why this priority**: Converting informal, multilingual site instructions into structured, evidence-backed records is the core value proposition of the system and the foundation for every downstream review step.

**Independent Test**: Can be fully tested by switching to the Site Engineer role on a pre-loaded project, submitting an incomplete instruction, answering the targeted `NEEDS_INFO` prompts across 1–2 rounds, and verifying that the structured record, cited clause/BOQ IDs, and status transition to `UNDER_REVIEW` complete accurately.

**Acceptance Scenarios**:

1. **Given** the user is acting as Site Engineer on a selected project with loaded contract clauses and BOQ lines, **When** they submit a text instruction in English, Arabic, or mixed Arabic-English with incomplete details (for example, a verbal instruction missing installed quantity and requester name), **Then** the system produces an English structured instruction record with per-field confidence scores and missing fields, checks the contract and BOQ, assigns a scope label with valid cited clause/BOQ IDs, opens the case as `NEEDS_INFO`, and asks only for the specific missing items.
2. **Given** a case is in `NEEDS_INFO` after round 1, **When** the Site Engineer submits the requested structured fields (such as installed quantity, requester identity, or a supporting photo) without adding new free-text or voice input, **Then** the system merges the structured answers directly into the case record, increments the automatic round counter, re-runs the scope and evidence check without re-running initial text extraction, and either routes the updated case to `UNDER_REVIEW` (with a variation draft if classified as `Possibly additional`) or asks for any remaining missing items.
3. **Given** a case is classified as `Possibly additional` from a verbal instruction where all other required evidence is present except a written instruction, **When** the system evaluates evidence completeness, **Then** it does not block the case in `NEEDS_INFO` for the missing written instruction alone, generates a variation draft, attaches a clear missing-written-instruction warning, and routes the case to `UNDER_REVIEW`.

---

### User Story 2 - Voice Note Transcript Review, Photo Evidence & Site Report Intake (Priority: P2)

A Site Engineer submits non-text site inputs—specifically a voice note (in Arabic, English, or mixed speech), a photo with a caption, or a PDF/TXT site report—and verifies the transcribed or captured text before scope assessment proceeds.

**Why this priority**: Construction site instructions frequently arrive as informal audio notes, site photos, or exported report snippets; supporting these modalities accurately prevents transcription or capture errors from corrupting scope classification.

**Independent Test**: Can be tested independently by uploading a voice note, editing a misheard term in the generated transcript before confirming extraction, and separately uploading a photo-with-caption and a PDF/TXT site report to verify each creates a valid structured case.

**Acceptance Scenarios**:

1. **Given** the Site Engineer uploads an Arabic, English, or mixed-language voice note, **When** transcription completes, **Then** the system displays the editable transcript to the Site Engineer before extracting structured fields, and runs extraction and scope checking only after the engineer confirms the edited transcript.
2. **Given** the Site Engineer uploads a photo with a caption, **When** the instruction is submitted, **Then** the system stores the photo file as case evidence and extracts structured instruction fields solely from the caption text.
3. **Given** the Site Engineer uploads a PDF or TXT site report, **When** the instruction is submitted, **Then** the system extracts the report text and processes it through the same structured extraction, scope classification, and evidence check pipeline.

---

### User Story 3 - Automatic Escalation Cap & Quantity Surveyor (QS) Review / Reclassification (Priority: P2)

When a case either reaches `UNDER_REVIEW` normally or hits the 3-round automatic `NEEDS_INFO` limit while still ambiguous or incomplete, the Quantity Surveyor (QS) reviews the full case, inspects cited clauses/BOQ lines and evidence warnings, confirms or overrides the scope label, and either closes the case (within scope or rejected), returns it to the engineer for clarification, or triggers/edits a variation draft.

**Why this priority**: Human-in-the-loop oversight by the QS is mandatory for decision support—ensuring uncertain classifications, contract-BOQ conflicts, and variation drafts are reviewed by a qualified specialist without infinite clarification loops.

**Independent Test**: Can be tested by driving an ambiguous case through 3 incomplete `NEEDS_INFO` rounds to verify automatic escalation to `UNDER_REVIEW`, then switching to the QS role to override the scope label, trigger a variation draft, or send the case back to the engineer without affecting the automatic round counter.

**Acceptance Scenarios**:

1. **Given** a case remains `Ambiguous`, `Insufficient information`, or incomplete after 3 automatic `NEEDS_INFO` rounds, **When** the engineer submits a third incomplete response (or a third round fails to resolve uncertainty), **Then** the workflow automatically escalates the case to `UNDER_REVIEW` flagged as max rounds reached so a human QS takes over.
2. **Given** an escalated or `UNDER_REVIEW` case in the QS queue, **When** the QS reviews the case, **Then** the QS can confirm a `Within scope` label and close the case without a variation draft, close it as Rejected / No-Variation, or override the scope label, cited existing clause/BOQ IDs, or variation draft text (recording original AI values, new QS values, and a reason in the audit log)—and on max-round auto-escalated cases, waive remaining missing-evidence blockers with a mandatory audit reason—without editing raw inputs, extracted instruction fields, or audit history.
3. **Given** a case in `UNDER_REVIEW`, **When** the QS sends the case back to the Site Engineer for additional information, **Then** the case transitions to `NEEDS_INFO` and the manual send-back neither resets nor counts toward the 3 automatic `NEEDS_INFO` rounds.

---

### User Story 4 - Role Enforcement, Citation Integrity, Conflicts & Read-Only Audit Visibility (Priority: P3)

Users switch between the Site Engineer, Quantity Surveyor (QS), and Project Manager (PM) roles in the workspace without passwords, while the deterministic workflow enforces role permissions on every action, prevents fabricated contract/BOQ citations, flags document conflicts without guessing, and exposes the complete audit timeline and agent message trace.

**Why this priority**: Decision-support credibility and course evaluation require strict adherence to zero invalid actions (no role violations, no hallucinated clause IDs, no silent conflict resolution) and full auditability.

**Independent Test**: Can be tested by attempting a QS-only or PM-only action while switched to an unauthorized role (verifying rejection), verifying a case with conflicting contract/BOQ text is marked `Ambiguous` with both passages cited, and checking that the Site Engineer sees read-only status and audit history for cases in `UNDER_REVIEW`, `PM_APPROVAL`, `SUBMITTED`, `AWAITING_CLIENT`, or `CLOSED`.

**Acceptance Scenarios**:

1. **Given** the active user role is Site Engineer (or QS attempting a PM-only approval), **When** an unauthorized role action (such as confirming scope, overriding a label, triggering a draft, approving for submission, or closing a case) is attempted, **Then** the workflow coordinator rejects the action and logs the blocked attempt without mutating case state.
2. **Given** the project's contract clauses and BOQ lines genuinely conflict on scope, quantity, or specification—or contain no matching item—for an instruction, **When** scope assessment runs, **Then** the system cites any conflicting or partial passages explicitly, flags the conflict or zero-match gap, classifies the case as `Ambiguous` (conflict) or `Insufficient information` (no match), never invents clause or BOQ IDs, collects only missing site facts/evidence in `NEEDS_INFO` if incomplete (never asking the engineer to resolve the document conflict), and escalates to `UNDER_REVIEW` once site evidence is complete (whereas procedural-only clauses such as written-notice rules are recorded as evidence requirements or warnings rather than conflicts).
3. **Given** a case has moved out of `NEEDS_INFO` into `UNDER_REVIEW`, `PM_APPROVAL`, `SUBMITTED`, `AWAITING_CLIENT`, or `CLOSED`, **When** the Site Engineer views their submitted cases, **Then** they see read-only status, warnings, evidence status, and the audit timeline, with edit/response controls disabled.

---

### User Story 5 - Project Manager (PM) Approval, Document Export, Client Submission & Revision Tracking (Priority: P2)

Once the QS approves a `Possibly additional` variation draft into `PM_APPROVAL`, the Project Manager reviews the draft, either returns it to the QS for rework or approves sending (`SUBMITTED`)—generating downloadable Markdown and PDF variation documents—after which the PM or QS marks the variation as sent to the client (`AWAITING_CLIENT`) and manually records the client's final response (`Accepted`, `Rejected`, or `Revised`).

**Why this priority**: Sequential QS-then-PM sign-off, formal variation document generation, and post-submission client tracking complete the end-to-end commercial control loop without bypassing human approval.

**Independent Test**: Can be tested independently by advancing a QS-approved case through `PM_APPROVAL` -> `SUBMITTED` (verifying Markdown and PDF download), clicking `Mark Sent to Client` (`AWAITING_CLIENT`), and recording a `Revised` response to reopen into `UNDER_REVIEW` while confirming the prior draft version is preserved.

**Acceptance Scenarios**:

1. **Given** a case is in `PM_APPROVAL` with QS approval recorded, **When** the PM approves sending, **Then** the case transitions to `SUBMITTED` and generates downloadable Markdown and PDF Variation Request documents containing all six required template sections; alternatively, the PM may return the case to `UNDER_REVIEW` (QS).
2. **Given** a case is in `SUBMITTED`, **When** the PM or QS clicks "Mark Sent to Client", **Then** the case transitions to `AWAITING_CLIENT` and starts the client follow-up reminder clock.
3. **Given** a case is in `AWAITING_CLIENT`, **When** the PM or QS records a Client Response of `Accepted` or `Rejected`, **Then** the case closes (`CLOSED`) with that outcome; **When** they record `Revised`, **Then** they choose either to close as `Revised` (`CLOSED`) or reopen to `UNDER_REVIEW` (preserving the prior draft version while creating a new editable draft version).

---

### User Story 6 - Multi-Project Contract & BOQ Ingestion with Pre-Seeded Sample Project (Priority: P2)

The workspace ships with one pre-seeded synthetic construction project ready for immediate use and allows users to create additional projects by uploading an English Contract (PDF) and a Bill of Quantities (CSV or spreadsheet) with column mapping and validation.

**Why this priority**: Supporting both a zero-setup synthetic project and user-uploaded project documents enables reproducible demos, evaluation, and multi-project operation.

**Independent Test**: Can be tested by running the workspace out of the box on the pre-seeded sample project (~15–25 clauses, ~25–40 BOQ lines) and creating a second project by uploading a new Contract PDF and BOQ CSV/spreadsheet (testing both valid column mapping and missing-column validation errors).

**Acceptance Scenarios**:

1. **Given** a fresh workspace startup, **When** a user opens the application, **Then** one pre-seeded synthetic sample project containing realistic English contract clauses (~15–25) and BOQ lines (~25–40) is immediately available for selection.
2. **Given** a user creates a new project and uploads a Contract PDF and BOQ file (CSV or spreadsheet), **When** ingestion runs, **Then** numbered contract clauses (or deterministic page/chunk fallback identifiers for unnumbered sections) and validated BOQ columns (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section/location`) are indexed for that project, or clear mapping/validation errors are returned without saving a partial project.

---

### User Story 7 - Time-Based Reflex Reminders & Notifications (Priority: P2)

Simple reflex workflow rules monitor stalled cases in `NEEDS_INFO` and `AWAITING_CLIENT`, surface reminders in an in-app notifications panel and audit log after configurable day thresholds, and allow advancing simulated time in demos to verify reminder triggers immediately.

**Why this priority**: Preventing stalled clarifications and forgotten client follow-ups is essential to site workflow tracking and demonstrates simple reflex agent rules live during demos.

**Independent Test**: Can be tested by placing one case in `NEEDS_INFO` and another in `AWAITING_CLIENT` (post `Mark Sent to Client`), triggering a simulated `+N days` reminder check, and verifying reminders appear in the notifications panel and audit log—while a case still in `SUBMITTED` (not yet marked sent) does not trigger a client reminder.

**Acceptance Scenarios**:

1. **Given** a case has remained in `NEEDS_INFO` past the configured engineer reminder threshold or in `AWAITING_CLIENT` past the configured client reminder threshold (measured from `Mark Sent to Client`), **When** the reminder check executes (including via the demo time-simulation trigger), **Then** the system records a reminder notification in both the Notifications panel and the case's audit log without sending duplicate unlogged alerts.

---

### User Story 8 - Automated Evaluation Harness & Baseline Comparison (Priority: P2)

An automated evaluation suite runs a team-authored, hand-verified synthetic test set (~20–30 diverse instructions) through the exact same workflow coordinator used by interactive users and compares the full multi-agent system (both final post-loop and first-turn results) against a single-prompt baseline and a fixed no-loop pipeline, using a separate dev set solely for threshold tuning.

**Why this priority**: Objective, reproducible benchmarking against baselines is required to validate extraction accuracy, `Possibly additional` recall, evidence completeness, and zero invalid actions without bias or LLM-generated ground truth.

**Independent Test**: Can be tested by running a threshold sweep on the dev set (verifying exclusion from test results) and executing the test-set benchmark with simulated engineer responses, confirming cached repeatability and side-by-side metrics for all four system configurations.

**Acceptance Scenarios**:

1. **Given** a team-labelled synthetic test set with optional `simulated_engineer_responses` (facts revealed only when the workflow asks for the corresponding missing item), **When** the evaluation harness executes, **Then** it invokes the exact same core coordinator workflow used by the interactive workspace (no parallel logic), caches model responses, retries on rate limits, and reports extraction accuracy, scope label accuracy, `Possibly additional` recall, evidence completeness, invalid action rate, human intervention rate, and processing time across: Full System (final), Full System (first-turn), Single-Prompt Baseline, and Fixed No-Loop Pipeline.
2. **Given** a separate team-labelled dev set used to calibrate the escalation confidence threshold, **When** final benchmark results are reported, **Then** dev-set cases are strictly excluded from reported test-set metrics.

---

### Edge Cases

- **Unparseable or unsupported file uploads**: If an audio, image, or PDF/TXT site report file is empty, corrupted, or in an unsupported format, the system rejects the intake with a clear validation message and does not create a partial case.
- **Unnumbered contract sections**: When a selected project's contract document lacks explicit clause numbers, cited sources fall back to deterministic section/chunk identifiers from the project's indexed document rather than failing or inventing numbers.
- **Low confidence with complete evidence**: In rounds 0–2, if any critical extracted field (`work`, `requested_quantity`, `installed_quantity`, `location`, `requester`, or `form`) has confidence below the configured threshold, the case routes to `NEEDS_INFO` so the Site Engineer can clarify it (`deadline` is optional and non-blocking if missing or low-confidence). If all critical fields and required evidence are complete (noting that a missing written instruction alone does not make a verbal instruction incomplete) and only scope confidence is below threshold, the case escalates directly to `UNDER_REVIEW` without consuming `NEEDS_INFO` rounds. Once 3 automatic rounds are reached, the cap always takes precedence and escalates to `UNDER_REVIEW`.
- **New free-text or voice added during `NEEDS_INFO`**: If the engineer includes new free-text or an edited voice transcript alongside structured answers during a `NEEDS_INFO` reply, the system re-runs extraction on the new text before re-assessing scope.
- **QS approval and PM submission boundary**: Once the QS approves a `Possibly additional` variation draft, the case enters `PM_APPROVAL`; it cannot reach `SUBMITTED` until the PM explicitly approves sending, and client follow-up reminders do not start until the separate `Mark Sent to Client` step moves it to `AWAITING_CLIENT`.
- **Missing or mismatched BOQ columns on upload**: If an uploaded BOQ spreadsheet/CSV is missing required columns (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section/location`) and no valid column mapping is provided, ingestion fails cleanly with a specific column validation error and does not index a partial project.
- **Client `Revised` reopening preserves prior drafts**: When a case in `AWAITING_CLIENT` is reopened to `UNDER_REVIEW` after a `Revised` client response, the prior variation draft version remains preserved in read-only history while a new draft version is created for editing.
- **Dev-set vs. test-set isolation**: Threshold tuning reads only the dev set; benchmark reporting reads only the team-authored test set and never leaks dev-set scores into reported metrics.
- **Unsupported language or illegible mixed text**: If an input contains unintelligible audio or text where key fields cannot be extracted, the system marks those fields missing with low confidence and routes to `NEEDS_INFO` rather than guessing values.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST support multiple projects (with one pre-seeded synthetic sample project available immediately), operate within the selected project's indexed English contract clauses and BOQ lines, and allow passwordless role switching across **Site Engineer**, **Quantity Surveyor (QS)**, and **Project Manager (PM)** views.
- **FR-002**: The deterministic workflow coordinator MUST enforce active role permissions on every state transition and action, blocking any unauthorized role action and never allowing a case to reach `SUBMITTED` without sequential **QS approval** followed by **PM approval**.
- **FR-003**: System MUST allow a Site Engineer to submit an instruction in Arabic, English, or mixed Arabic-English via four intake modes: (a) text (including pasted informal messages), (b) voice note audio, (c) photo with caption, and (d) PDF or TXT site report.
- **FR-004**: For voice note submissions, the system MUST transcribe the audio and allow the Site Engineer to review and edit the transcript **before** structured extraction executes.
- **FR-005**: For photo-with-caption submissions, the system MUST store the photo as case evidence and run structured extraction solely on the caption text.
- **FR-006**: System MUST convert each submitted instruction into an English structured instruction record containing: `work` description, `requested_quantity`, `installed_quantity`, matched `boq_quantity` (when available), `location`, `deadline` (optional), `requester` identity, and `form` (`verbal` or `written`), with a numeric confidence score per field and a list of missing fields. The six critical extracted fields for threshold routing are `work`, `requested_quantity`, `installed_quantity`, `location`, `requester`, and `form`; `deadline` is optional and non-blocking if missing or low-confidence.
- **FR-007**: System MUST evaluate the structured record against the selected project's contract clauses and BOQ lines and produce a scope assessment containing: one of four scope labels (`Within scope`, `Possibly additional`, `Ambiguous`, `Insufficient information`), a scope confidence score, a rationale, and cited Contract clause IDs and BOQ item IDs.
- **FR-008**: The workflow coordinator MUST validate every cited clause ID and BOQ item ID against the selected project's loaded index and reject/block any assessment containing fabricated or non-existent IDs.
- **FR-009**: When contract clauses and BOQ lines genuinely conflict on scope, quantity, or specification—or when no matching clause/BOQ line exists—the system MUST flag the conflict or gap explicitly, cite any conflicting or partial passages, and classify the case as `Ambiguous` (conflict) or `Insufficient information` (no match) without guessing. A contract clause that only imposes a procedural requirement (such as requiring a written variation notice) MUST NOT be treated as a conflict with a BOQ line and MUST instead be recorded as an evidence requirement or warning. On a genuine conflict, the system MUST collect only missing site facts/evidence in `NEEDS_INFO` (up to 3 rounds) if incomplete, and escalate directly to `UNDER_REVIEW` once site evidence is complete without asking the Site Engineer to resolve the document conflict itself.
- **FR-010**: System MUST build a hybrid evidence checklist for every case consisting of the four core items (**written instruction**, **requester identity**, **photo**, **installed quantity**) plus any additional evidence items mandated by the cited contract clauses, clearly listing satisfied and missing items.
- **FR-011**: During automatic rounds 0–2, when required evidence items are missing or when any of the six critical extracted fields (`work`, `requested_quantity`, `installed_quantity`, `location`, `requester`, `form`) has confidence below the configurable escalation threshold, the system MUST open or keep the case in `NEEDS_INFO` and ask the Site Engineer specifically for those missing or low-confidence items—**except** that a missing written instruction alone MUST NOT count as incomplete evidence, block drafting, or force `NEEDS_INFO` for a verbal instruction (it must instead be surfaced as a warning), and a missing or low-confidence `deadline` MUST NOT trigger `NEEDS_INFO`. If all critical fields and required evidence are complete and only the scope assessment confidence falls below the configurable threshold, the system MUST escalate directly to `UNDER_REVIEW` without consuming `NEEDS_INFO` rounds.
- **FR-012**: When the Site Engineer submits a `NEEDS_INFO` response, the system MUST merge structured fields and uploaded evidence directly into the existing case record, re-run structured extraction **only** if new free-text or voice input is provided, and always re-run scope assessment and checklist evaluation.
- **FR-013**: The 3-round automatic cap MUST take precedence over confidence thresholds: the workflow coordinator MUST limit automatic `NEEDS_INFO` assess–ask–reassess loops to a maximum of **3 rounds**; if a case still requires information, remains `Ambiguous`/`Insufficient information`, or remains below the confidence threshold after 3 automatic rounds, the coordinator MUST unconditionally escalate the case to `UNDER_REVIEW` flagged as max rounds reached.
- **FR-014**: When a case classified as `Possibly additional` has complete required evidence (subject to the verbal-instruction warning exception) and meets the confidence threshold, the system MUST generate an initial structured variation draft and route the case to `UNDER_REVIEW`.
- **FR-015**: In the QS review view (`UNDER_REVIEW`), the QS MUST be able to inspect the full case (structured record, scope assessment, cited clauses/BOQ lines, evidence checklist, warnings), and perform one of four actions:
  1. Confirm `Within scope` and close the case (`CLOSED`, no variation draft).
  2. Close the case as Rejected / No-Variation (`CLOSED`).
  3. Return the case to the Site Engineer (`NEEDS_INFO`) for further clarification—without resetting or counting toward the 3 automatic `NEEDS_INFO` rounds.
  4. Confirm or override the scope label to `Possibly additional` (including on auto-escalated cases or when no matching BOQ line exists), update cited existing contract clause/BOQ item IDs, trigger generation of a variation draft (or edit an existing draft), and—solely on max-round auto-escalated cases—waive remaining missing-evidence blockers with a mandatory audit reason before approving the case for PM review (`PM_APPROVAL`). Advancing a case to `PM_APPROVAL` MUST be blocked unless the resolved scope label is `Possibly additional` and a variation draft exists; unresolved `Ambiguous` or `Insufficient information` cases cannot advance to `PM_APPROVAL`, and `Within scope` or `Rejected` cases terminate only at `CLOSED`.
- **FR-016**: Every generated or QS-edited variation draft MUST follow the structured decision-support template (Header, Instruction Summary with quantities, Scope Justification with cited IDs, Evidence Checklist & Warnings, explicit Decision-Support Disclaimer stating no legal interpretation and no monetary approval, and Sign-off placeholder block) and MUST NOT contradict the recorded case fields (such as quantities, location, requester, or form). When a QS overrides a zero-match case to `Possibly additional` with no matching BOQ line, the variation draft MUST explicitly state that no matching BOQ item was found and MUST NOT invent a BOQ ID.
- **FR-017**: System MUST record every case state transition, user action, and internal agent-to-agent typed message in a persistent audit log and display a per-case **Audit Timeline & Agent Message Trace** across all role views (with Site Engineer access remaining read-only outside pre-extraction transcript review and `NEEDS_INFO`).
- **FR-018**: Every QS override MUST preserve both the original AI-produced value and the QS override value alongside a mandatory override reason in the audit log. The QS MUST NOT be permitted to alter raw inputs or voice transcripts, edit extracted instruction fields directly (incorrect extracted fields must be resolved by sending the case back to the Site Engineer via `NEEDS_INFO`), cite non-existent clause/BOQ IDs, waive missing non-verbal evidence on non-escalated cases, or modify/delete audit or agent message logs.
- **FR-019**: System MUST support multi-project Contract (PDF) and BOQ (CSV/spreadsheet) ingestion: extracting numbered contract clauses (with deterministic page/chunk fallback identifiers for unnumbered sections), validating required BOQ columns (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section/location`) with simple column mapping or clear validation errors, and shipping with one pre-seeded synthetic sample project (~15–25 clauses, ~25–40 BOQ lines).
- **FR-020**: In the PM review view (`PM_APPROVAL`), the PM MUST be able to inspect the full case and active variation draft and either return the case to `UNDER_REVIEW` (QS) or approve sending (`SUBMITTED`), which generates downloadable **Markdown and PDF** Variation Request documents following the six-section template (`FR-016`) and version identifier.
- **FR-021**: After `SUBMITTED`, the PM or QS MUST be able to trigger **"Mark Sent to Client"** to transition the case to `AWAITING_CLIENT`, which records the client-sent timestamp and starts the client follow-up reminder clock.
- **FR-022**: During `AWAITING_CLIENT`, the PM or QS MUST be able to manually record the Client Response: `Accepted` (transitions to `CLOSED`), `Rejected` (transitions to `CLOSED`), or `Revised` (user chooses between closing as Revised or reopening to `UNDER_REVIEW`, preserving previous variation draft versions rather than overwriting them).
- **FR-023**: System MUST apply simple reflex reminder rules to cases in `NEEDS_INFO` and `AWAITING_CLIENT` (post `Mark Sent to Client`) past configurable day thresholds, recording reminders in an in-app Notifications panel and the audit log, and providing a UI time-simulation trigger (`+N days / Check Reminders`) for demos.
- **FR-024**: System MUST externalize model provider, model identifier, credentials, confidence threshold, and reminder day thresholds via environment configuration so providers can be swapped without modifying workflow or agent logic.
- **FR-025**: System MUST include an automated evaluation harness that runs a team-authored, hand-verified synthetic test set (~20–30 cases with optional `simulated_engineer_responses`) through the **exact same coordinator workflow** used by interactive users (no parallel code path), caches model responses, retries on rate-limit errors, calibrates the confidence threshold solely on a separate dev set (excluded from test metrics), and reports extraction accuracy, scope accuracy, `Possibly additional` recall, evidence completeness, invalid action rate, human intervention rate, and latency across: Full System (final), Full System (first-turn), Single-Prompt Baseline, and Fixed No-Loop Pipeline.

### Key Entities *(include if feature involves data)*

- **Project**: A construction project holding its indexed English Contract Clauses, BOQ Items, and associated cases (including one pre-seeded synthetic sample project).
- **Contract Clause**: A numbered clause (or deterministic section/chunk identifier) extracted from the project's contract document, with full text and evidence requirements.
- **BOQ Item**: A baseline contracted work line item with `item_code`, `description`, `unit`, `quantity` (`boq_quantity`), `unit_rate`, and `section/location`.
- **Case**: The central lifecycle entity tracking current status (`RECEIVED`, `NEEDS_INFO`, `UNDER_REVIEW`, `PM_APPROVAL`, `SUBMITTED`, `AWAITING_CLIENT`, `CLOSED`), automatic `NEEDS_INFO` round count (0–3), max-rounds-escalated flag, source inputs/attachments, active structured record, scope assessment, evidence checklist, warnings, client-sent timestamp, client outcome, and versioned variation draft(s).
- **Instruction Record**: Structured English representation of the site instruction (`work`, `requested_quantity`, `installed_quantity`, `boq_quantity`, `location`, `deadline`, `requester`, `form`), per-field confidence scores, and missing fields list.
- **Scope Assessment**: The scope label (`Within scope`, `Possibly additional`, `Ambiguous`, `Insufficient information`), scope confidence, rationale, conflict/zero-match flags, and validated cited Contract Clause IDs and BOQ Item IDs.
- **Evidence Item**: A checklist entry (core or clause-derived) tracking name, source requirement, satisfaction status (`present` / `missing` / `warning` / `waived`), and attached evidence reference (such as uploaded photo or waiver reason).
- **Variation Draft**: Versioned structured variation request draft (Markdown + PDF exportable upon PM approval) generated for `Possibly additional` or QS-reclassified cases, preserving prior versions when reopened after client revision and carrying an explicit decision-support disclaimer.
- **Agent Message, Audit Event & Reminder**: Typed internal coordination messages, timestamped user/system audit records (preserving original AI values, override values, reasons, and blocked attempts), and reflex reminder notifications.
- **Evaluation Case**: Team-authored dev/test scenario holding initial instruction input, optional `simulated_engineer_responses` per round, and verified ground-truth labels.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A Site Engineer can submit a text, photo-with-caption, PDF/TXT report, or voice note (including transcript review/edit) and receive a structured instruction record, scope label, citations, and evidence checklist in a single interactive flow without unrecovered errors.
- **SC-002**: 100% of cited Contract Clause IDs and BOQ Item IDs returned on completed assessments correspond to real entries in the selected project's loaded documents (0% fabricated citations).
- **SC-003**: 100% of enforced state transitions obey the role-permission and loop-limit rules: 0 unauthorized role actions succeed, 0 cases exceed 3 automatic `NEEDS_INFO` rounds before escalating to `UNDER_REVIEW`, and 0 manual QS send-backs increment or reset the automatic round counter.
- **SC-004**: 100% of verbal `Possibly additional` instructions missing only a written instruction proceed to `UNDER_REVIEW` with a draft and warning rather than looping indefinitely in `NEEDS_INFO`.
- **SC-005**: A QS can review any `UNDER_REVIEW` (including auto-escalated) case, override its scope label, trigger or edit a variation draft, and either close, return, or advance it to `PM_APPROVAL` with every step captured in the Audit Timeline & Agent Message Trace.
- **SC-006**: 100% of PM-approved cases generate downloadable Markdown and PDF variation requests upon reaching `SUBMITTED`, enforce `Mark Sent to Client` before client reminders start, and preserve prior draft versions when reopened on a `Revised` client outcome.
- **SC-007**: Users can run on the pre-seeded project immediately and ingest new Contract (PDF) + BOQ (CSV/spreadsheet) projects with deterministic column validation and zero partial-project corruption on invalid inputs.
- **SC-008**: Simulated time advancement triggers accurate `NEEDS_INFO` and `AWAITING_CLIENT` reminders in both the Notifications panel and audit log without alerting on `SUBMITTED` cases not yet marked sent.
- **SC-009**: The automated evaluation harness produces reproducible, cached benchmark comparisons across Full System (final), Full System (first-turn), Single-Prompt Baseline, and Fixed No-Loop Pipeline on the team-verified test set (with dev-set cases excluded) using the exact interactive coordinator path.

## Assumptions

- The system operates strictly on synthetic or anonymized project documents and site instructions loaded into it and does not integrate with live external site or ERP systems.
- Incoming instructions may be English, Arabic, or mixed Arabic-English; all extracted structured records, scope assessments, and variation drafts are produced in English to align with English contracts and BOQs.
- Photo uploads are stored purely as case evidence; visual inspection of photos is not performed in this version, and extraction uses the user-supplied caption only.
- The system acts strictly as a decision-support assistant: it never claims legal entitlement and never approves monetary amounts.
- Ground-truth labels in both the dev set and test set are authored and checked by the team rather than generated by an LLM.
