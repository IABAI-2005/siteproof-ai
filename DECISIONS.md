# SiteProof AI — Decisions Log

## 1. Deliverable Scope (MVP + Evaluation)
- **Decision:** Build both the interactive FastAPI + Streamlit MVP application and an automated evaluation harness comparing the full multi-agent system against the two baselines (single-prompt baseline and fixed pipeline without the reassessment loop) on a hand-labelled synthetic test set.

## 2. User Roles & Access Enforcement
- **Decision:** Use a role switcher in the Streamlit UI (no passwords) providing 3 separate role views: **Site Engineer**, **Quantity Surveyor (QS)**, and **Project Manager (PM)**.
- **Coordinator Rule:** The deterministic Coordinator checks the acting user's role on every action; no case can reach `SUBMITTED` without sequential **QS approval** followed by **PM approval**.

## 3. Language Support
- **Decision:** Contracts and BOQs are in **English**. Incoming site instructions (text and voice notes) support **Arabic or mixed Arabic-English**, which are transcribed/translated and extracted into **English** structured records. The Site Engineer can review and correct the transcript.

## 4. Voice & Photo Input Processing
- **Decision:**
  - **Voice notes:** Transcribed via Whisper, and the Site Engineer reviews/edits the transcript **before** the Instruction Agent runs extraction.
  - **Photos:** Stored as case evidence; extraction runs on the accompanying **caption text only** (no Vision LLM image analysis in MVP).

## 5. Contract & BOQ Document Scoping
- **Decision:** Multi-project support: users can upload a Contract (PDF) and BOQ (Excel/CSV) per project, and the system ships with 1 pre-seeded synthetic sample project ready out of the box.

## 6. Canonical Case Lifecycle (State Machine)
- **Decision:** The Coordinator enforces the following lifecycle:
  `RECEIVED` -> `NEEDS_INFO` -> `UNDER_REVIEW` (QS) -> `PM_APPROVAL` (PM) -> `SUBMITTED` -> `AWAITING_CLIENT` -> `CLOSED` (with client outcome: Accepted / Rejected / Revised).

## 7. Scope-Label Routing & 3-Round Escalation
- **Decision:**
  - `Within scope` -> routed to QS (`UNDER_REVIEW`) to confirm and close (no variation draft).
  - `Possibly additional` -> Variation Agent generates a variation draft -> `UNDER_REVIEW` (QS) -> `PM_APPROVAL` (PM).
  - `Ambiguous` or `Insufficient information` -> `NEEDS_INFO` (up to 3 automatic rounds), then automatically escalates to QS (`UNDER_REVIEW`) flagged as max rounds reached.
  - **QS Override:** After auto-escalation, the QS can reclassify the case and trigger generation of a variation draft.

## 8. Evidence Checklist Rules
- **Decision:** Hybrid checklist combining 4 core required items (**written instruction**, **requester identity**, **photo**, **installed quantity**) plus any additional evidence items required by the cited contract clauses.

## 9. Rejections, Send-Backs & Client Response
- **Decision:**
  - PM can return a case to QS (`UNDER_REVIEW`).
  - QS can return a case to the Site Engineer (`NEEDS_INFO`) or close it as Rejected / No-Variation.
  - **Round-counter rule:** A QS send-back to the Site Engineer neither resets nor counts toward the 3 automatic `NEEDS_INFO` rounds.
  - **Client Response:** PM or QS records the final Client Response manually.

## 10. Missing Evidence & Verbal Instruction Rule
- **Decision:** If any required evidence item is missing—even for `Possibly additional` or `Within scope`—the Coordinator routes the case to `NEEDS_INFO` (up to 3 automatic rounds) before drafting or closing, escalating to QS (`UNDER_REVIEW`) if still incomplete after round 3.
- **Exception:** A missing **written instruction** alone does **not** block drafting for verbal instructions; instead, it is surfaced as a warning, since the generated variation request helps obtain written confirmation.

## 11. Confidence & Escalation Threshold
- **Decision:** The escalation confidence threshold (e.g., `0.75`) is **configurable**. If scope confidence or a critical extracted field falls below the threshold, the case routes to `NEEDS_INFO` when facts can be clarified by the engineer, or escalates directly to QS (`UNDER_REVIEW`) if evidence is already complete.

## 12. Contract vs. BOQ Conflicts & Zero-Match Handling
- **Decision:** Never guess or silently override. When Contract clauses and BOQ lines conflict, or when no matching clause/BOQ line is found, the Contract & Scope Agent cites any conflicting or partial passages explicitly, flags the conflict/gap, and classifies the case as `Ambiguous` (conflict) or `Insufficient information` (no match).

## 13. Variation Document Export & Client Submission Transition
- **Decision:**
  - At **PM approval**, the case transitions to `SUBMITTED` and the system generates the downloadable **Markdown + PDF** Variation Request.
  - A separate **"Mark Sent to Client"** action (by PM or QS) transitions the case from `SUBMITTED` to `AWAITING_CLIENT`.
  - Client reminder timers start **only after** "Mark Sent to Client" moves the case to `AWAITING_CLIENT`.

## 14. Reflex Reminders & Time Simulation
- **Decision:** The Variation & Workflow Agent applies simple reflex reminder rules to both `NEEDS_INFO` and `AWAITING_CLIENT` after configurable `N` days, recording reminders in an in-app Notifications panel and the audit log. A UI **"Simulate +N days / Check Reminders"** trigger is included for live demos.

## 15. `NEEDS_INFO` Re-Assessment Mechanics
- **Decision:** When the Site Engineer submits a `NEEDS_INFO` response, structured inputs (`requester_name`, `installed_quantity`, `photo`, etc.) are merged directly into the case model. The Instruction Agent is re-run **only** if new free-text or voice input is added; the Contract & Scope Agent is always re-run (incrementing the automatic round counter unless the return came from a QS send-back).

## 16. Intake Formats & Quantity Modeling
- **Decision:**
  - **Intake:** Accepts **Text** (including pasted WhatsApp/report text), **Voice Note** (audio), **Photo + Caption**, and optional **PDF/TXT site report** upload.
  - **Quantities:** The structured instruction/case record tracks `requested_quantity`, `installed_quantity`, and matched `boq_quantity` separately.

## 17. Model, Transcription & Retrieval Stack
- **Decision:**
  - **LLM:** Google Gemini (`gemini-3.5-flash` default, free-tier compatible), with every provider, model name, and API key abstracted behind `.env` so swapping to OpenAI later requires no changes to the agents.
  - **Speech-to-Text:** Local `faster-whisper`.
  - **Retrieval & Storage:** Local embeddings + ChromaDB, PyMuPDF/pdfplumber, SQLite, FastAPI, Streamlit.
  - **Evaluation Resilience:** Cache LLM responses in the evaluation script and retry on rate-limit errors.

## 18. Automated Evaluation Harness & Loop Simulation
- **Decision:**
  - Each hand-labelled synthetic test case includes optional `simulated_engineer_responses` (ground-truth facts revealed only when the agent asks for that missing item).
  - The single-prompt baseline and fixed no-loop pipeline receive only the initial input.
  - **Fair Comparison:** Report **both** the full multi-agent system's final results (with the loop) **and** its first-turn results alongside the two baselines.

## 19. Observability & Deterministic Coordinator Guardrails
- **Decision:**
  - The UI displays a per-case **Audit Timeline & Agent Message Trace** (every typed agent message and state transition).
  - The deterministic Coordinator hard-blocks: invalid role actions, reaching `SUBMITTED` without sequential QS then PM approval, automatic `NEEDS_INFO` loops beyond 3 rounds, and hallucinated citations (verifying every cited clause ID and BOQ item ID exists in the project's index).

## 20. Client Revision Outcome & Draft Versioning
- **Decision:** When recording a Client Response of `Revised` during `AWAITING_CLIENT`, the PM or QS chooses between **Close as Revised** (`CLOSED`) or **Reopen to `UNDER_REVIEW`**.
- **Draft Versioning:** When a case is reopened, the system preserves the previous variation draft version rather than overwriting it.

## 21. Site Engineer Cross-Stage Visibility
- **Decision:** The Site Engineer role view displays read-only status, audit timeline, and warnings for all submitted cases across every stage; edit/response controls are enabled only during pre-extraction transcript review and while the case is in `NEEDS_INFO`.

## 22. Variation Request Template (`Markdown + PDF`)
- **Decision:** Every drafted Variation Request uses a structured template containing:
  1. Header (Case ID, Project, Date, Draft Version)
  2. Instruction Summary (work, location, `requested_quantity`, `installed_quantity`, `boq_quantity`, requester, form)
  3. Scope Justification (cited Contract Clauses & BOQ Lines)
  4. Evidence Checklist & Warnings (e.g., verbal-instruction warning)
  5. Decision-Support Disclaimer (explicitly stating no legal interpretation and no monetary approval)
  6. QS & PM Sign-off Block

## 23. Contract & BOQ Ingestion Parsing
- **Decision:**
  - **Contract (PDF):** Parsed deterministically per page/section with clause ID detection (falling back to chunk IDs such as `Page-3-Chunk-2` when unnumbered) and indexed in ChromaDB.
  - **BOQ (CSV/Excel):** Expects standard columns (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section/location`) with simple UI column mapping or clear validation errors when required columns are missing.

## 24. Synthetic Project, Dev Set & Test Set Rules
- **Decision:**
  - Pre-seed 1 realistic synthetic project (~15–25 contract clauses, ~25–40 BOQ lines).
  - Build a hand-labelled evaluation test set (~20–30 diverse instructions covering all 4 scope labels, multi-round `NEEDS_INFO` cases, Arabic/mixed inputs, and contract-vs-BOQ conflicts).
  - **Authorship & Split:** Ground-truth labels are written and verified by the team (not generated by the LLM). Keep a small separate **dev set** for tuning the confidence threshold, strictly excluded from reported evaluation results.

---

## Domain Glossary
- **Site Instruction:** An informal or formal work directive submitted by the Site Engineer (text/WhatsApp paste, voice note, photo with caption, or PDF/TXT site report).
- **BOQ (Bill of Quantities):** Tabular project schedule of work items (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section/location`) representing baseline contracted scope.
- **Requested Quantity:** The quantity of work specified in the incoming site instruction (e.g., 15 electrical points).
- **Installed Quantity:** The actual quantity already executed on site, used alongside `boq_quantity` and `requested_quantity` to detect overruns or scope additions.
- **Scope Label:** One of four classifications assigned by the Contract & Scope Agent: `Within scope`, `Possibly additional`, `Ambiguous`, or `Insufficient information`.
- **Evidence Checklist:** Hybrid list of required case proof: the 4 core items (written instruction, requester identity, photo, installed quantity) plus any clause-mandated items.
- **Variation Request:** Structured decision-support draft (exported as Markdown + PDF at PM approval) summarizing the instruction, cited contract/BOQ basis, evidence warnings, and sign-offs.
- **Automatic `NEEDS_INFO` Round:** An assess–ask–reassess cycle triggered by missing evidence or low confidence, capped at 3 rounds by the Coordinator before auto-escalating to QS (`UNDER_REVIEW`). QS manual send-backs do not count toward or reset this cap.
- **Coordinator:** Deterministic Python state machine enforcing role permissions, transition gates, citation validity, and the 3-round loop limit.

---

## Implementation Decisions Log (Autonomous Run)
- **Skills check:** `grill-with-docs` and `improve-codebase-architecture` were not installed in `.agents/skills` (only `speckit-*` skills are in `.agents/skills`; `clean-code-guard` and `test-guard` are installed globally); applied manual architecture/spec review where missing.
- **T026:** Used `PyMuPDF` (`fitz`) -> `pdfplumber` -> pure-Python PDF stream fallback in `app/ingestion/report_parser.py` because neither `fitz` nor `pdfplumber` is installed in the local Python environment, keeping real `reportlab` PDF extraction deterministic and dependency-free.
- **T027:** Allowed text-only `PHOTO_CAPTION` and `SITE_REPORT` intake when no binary attachment is supplied so existing synthetic eval fixtures (`data/test_set/008.json`, `014.json`) remain compatible while enforcing strict file validation whenever bytes/filenames are uploaded.
- **T039:** Left `T039` open after verifying all automated dataset checks pass (`tests/test_eval_data.py`: 6 dev cases, 20 test cases, 0 overlap, all 4 scope labels, AR/mixed, conflict, zero-match, valid seed IDs); only independent human team verification (`review_note`) remains, which an agent cannot sign off on. Skipped `T043` per zero-budget / user hold instruction.
