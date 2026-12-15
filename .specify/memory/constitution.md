# SiteProof AI Constitution

Derived strictly from `DECISIONS.md`. Every workflow component, API endpoint, UI view, and evaluation script must follow these principles without exception.

## Core Principles

### I. Deterministic Coordinator & Role Enforcement
- The deterministic Python Coordinator enforces the canonical 7-state lifecycle: `RECEIVED -> NEEDS_INFO -> UNDER_REVIEW (QS) -> PM_APPROVAL (PM) -> SUBMITTED -> AWAITING_CLIENT -> CLOSED`.
- Passwordless role views (**Site Engineer**, **Quantity Surveyor**, **Project Manager**) are checked on every action; unauthorized role actions are hard-blocked and logged.
- No case can reach `SUBMITTED` without sequential **QS approval** followed by **PM approval**.

### II. Decision-Support Only & Citation Integrity
- SiteProof AI acts strictly as a decision-support assistant: every Variation Request draft must explicitly state no legal interpretation and no monetary approval.
- The Coordinator hard-blocks hallucinated citations by verifying every cited contract clause ID and BOQ item ID against the selected project's indexed documents.
- Never guess or silently resolve conflicts: when contract clauses and BOQ lines conflict or no match exists, cite conflicting or partial passages explicitly, flag the conflict or gap, and classify as `Ambiguous` (conflict) or `Insufficient information` (no match).

### III. Bounded `NEEDS_INFO` Loop & Evidence Rules
- Every case uses a hybrid evidence checklist combining the 4 core items (**written instruction**, **requester identity**, **photo**, **installed quantity**) plus clause-mandated items.
- Missing required evidence or below-threshold confidence routes to `NEEDS_INFO` for at most **3 automatic rounds**, after which the Coordinator unconditionally escalates to QS (`UNDER_REVIEW`) flagged as max rounds reached.
- Exception: a missing **written instruction** alone never blocks drafting for verbal instructions and is surfaced as a warning instead.
- A manual QS send-back to the Site Engineer neither resets nor counts toward the 3 automatic rounds.
- During `NEEDS_INFO` reassessment, structured fields merge directly into the case model; the Instruction Agent re-runs only if new free-text or voice input is added, while the Contract & Scope Agent always re-runs.

### IV. Multilingual Intake, Modalities & Quantity Separation
- Contracts and BOQs are in English; incoming instructions support Arabic, English, or mixed Arabic-English and are extracted into English structured records tracking `requested_quantity`, `installed_quantity`, and matched `boq_quantity` separately.
- Voice notes are transcribed via local `faster-whisper` and reviewed/edited by the Site Engineer before extraction runs.
- Photos are stored as case evidence; extraction runs on the accompanying caption text only (no Vision LLM analysis in MVP).

### V. Versioned Variation Exports, Client Tracking & Reflex Reminders
- PM approval transitions a case to `SUBMITTED` and generates downloadable Markdown and PDF Variation Requests following the 6-section template.
- A separate **Mark Sent to Client** action (PM or QS) moves `SUBMITTED` to `AWAITING_CLIENT` and starts the client reminder timer.
- Reopening a `Revised` case to `UNDER_REVIEW` preserves prior variation draft versions rather than overwriting them.
- Reflex reminders monitor `NEEDS_INFO` and `AWAITING_CLIENT` past configurable day thresholds, recording alerts in the Notifications panel and audit log with a UI `+N days` simulation trigger.

### VI. Provider Abstraction, Auditability & Fair Evaluation
- Model provider, model name, API keys, confidence threshold, and reminder day thresholds live in `.env` — never hardcoded in agent or application code.
- Every state transition, user action, QS override (preserving original AI value, override value, and reason), and typed agent message is persisted in the audit log and shown in the Audit Timeline & Agent Message Trace (read-only for Site Engineers outside transcript review and `NEEDS_INFO`).
- Automated evaluation runs through the exact same Coordinator workflow as interactive users, caches LLM responses with rate-limit retries, keeps the dev set strictly separate from the test set, reports both Full (final) and Full (first-turn) alongside Single-Prompt and Fixed No-Loop baselines, and uses author-labelled (not LLM-generated) ground truth.

## Governance

- Amendments to these principles must be recorded in `DECISIONS.md` first and reflected here.
- All code and documentation changes must keep the full `pytest` suite passing without breaking any Coordinator invariant.

**Version**: 1.0.0 | **Ratified**: 2026-12-15 | **Last Amended**: 2026-12-15
