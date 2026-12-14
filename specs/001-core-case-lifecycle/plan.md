# Implementation Plan: SiteProof AI (Core Case Lifecycle + Full MVP & Evaluation Plan)

**Branch**: `001-core-case-lifecycle` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md) | **Decisions**: [DECISIONS.md](../../DECISIONS.md)

**Input**: Feature specification from `specs/001-core-case-lifecycle/spec.md`, architectural decisions from `DECISIONS.md` (#1–#24), and user-approved 6-phase / 7-track plan overrides.

## Summary

SiteProof AI turns informal Arabic, English, and mixed Arabic-English construction site instructions (text/WhatsApp paste, voice notes with pre-extraction editable transcripts, photos with captions, and PDF/TXT site reports) into structured English records checked against English Contract PDFs and Excel/CSV BOQs. Three cooperating agents (**Instruction Agent**, **Contract & Scope Agent**, **Variation & Workflow Agent**) exchange typed messages solely through a deterministic Python **Coordinator** (`CoordinatorService`) that enforces role permissions, citation validity, hybrid evidence checklists, a 3-round automatic `NEEDS_INFO` escalation cap, QS review/override gates, PM approval with `reportlab` PDF/Markdown export, client-response tracking, and reflex reminders. Both the FastAPI/Streamlit application and the 4-way evaluation harness (Full final, Full first-turn, Single-prompt baseline, Fixed no-loop baseline) invoke the **exact same `CoordinatorService` functions**—eliminating any parallel code path.

## Technical Context

**Language/Version**: Python 3.11+
**Primary Dependencies**: `fastapi`, `uvicorn`, `streamlit`, `pydantic` / `pydantic-settings`, `google-genai` (default Gemini `gemini-3.5-flash`), `openai` (drop-in swap), `faster-whisper`, `sentence-transformers`, `chromadb`, `pymupdf`, `pdfplumber`, `openpyxl`, `reportlab`
**Storage**: SQLite (`app/db/`) for projects, clauses, BOQ items, cases, versioned variation drafts, agent messages, audit events, and reminders; ChromaDB (`data/chroma/`) for semantic clause/BOQ retrieval; disk JSON cache (`.eval_cache/`) for evaluation LLM responses
**Testing**: `pytest` (unit tests owned per track; end-to-end integration tests & evaluation owned by Track 7)
**Target Platform**: Windows 10/11 desktop/local server (pure-Python `reportlab` PDF generation avoids Windows GTK/WeasyPrint dependencies)
**Project Type**: Multi-agent Python web application (FastAPI backend + Streamlit 3-role UI) + CLI evaluation harness
**Performance Goals**: Interactive per-turn processing within free-tier Gemini latency with exponential-backoff retries and cached batch evaluation
**Constraints**: Decision-support only (no legal interpretation, no monetary approval); synthetic/anonymized data only; `.env`-swappable LLM provider; `eval/` MUST call the same `CoordinatorService` functions called by `app/api/` -> `ui/` (no parallel code path)
**Scale/Scope**: Multi-project ingestion + 1 pre-seeded synthetic project (~15–25 clauses, ~25–40 BOQ lines); team-authored `dev_set` (~5–8 cases) + `test_set` (~20–30 cases)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is currently the uncustomized Spec Kit template; no project-specific constitutional clauses conflict with this plan. Standard architectural gates verified against `IDEA.md`, `DECISIONS.md`, and `spec.md`:
- **Single Orchestration Path Gate**: PASS — `eval/run_eval.py` and `app/api/routes/*` (used by `ui/*`) both call `CoordinatorService` directly.
- **Deterministic Safety Gate**: PASS — Coordinator hard-blocks invalid roles, `SUBMITTED` without sequential QS -> PM approval, round > 3 auto-loops, and fabricated clause/BOQ IDs.
- **Scope Alignment Gate**: PASS — `spec.md` was expanded in place to cover all 24 decisions in `DECISIONS.md` (multi-project ingestion, Engineer/QS/PM lifecycle, `reportlab` MD/PDF export, `Mark Sent to Client`, `Client Response`, reflex reminders, and the 4-way evaluation harness), achieving 1:1 parity across `DECISIONS.md`, `spec.md`, and `plan.md`.

## Project Structure

### Documentation (this feature)

```text
specs/001-core-case-lifecycle/
├── spec.md              # Core Case Lifecycle specification (with 5 Clarifications)
├── checklists/
│   └── requirements.md  # Spec quality checklist (16/16 passing)
├── plan.md              # This file (/speckit-plan output)
├── research.md          # Phase 0 technical decisions & rationale
├── data-model.md        # Phase 1 entities, enums, and state machine
├── quickstart.md        # Phase 1 validation & walkthrough guide
└── contracts/
    ├── coordinator_service.md  # Shared service contract (API/UI + Eval)
    ├── api_endpoints.md        # FastAPI REST endpoints
    └── agent_messages.md       # Typed internal messages, .env, & dataset schema
```

### Source Code (repository root)

```text
siteproof-ai/
├── .env.example
├── pyproject.toml
├── README.md
│
├── app/
│   ├── __init__.py
│   ├── config.py                       # Track 1
│   ├── domain/                         # Track 1: enums.py, models.py, transitions.py
│   ├── db/                             # Track 1: database.py, repository.py
│   ├── coordinator/                    # Track 1: coordinator.py (CoordinatorService), reminders.py
│   ├── providers/                      # Track 2: llm_base.py, gemini_client.py, openai_client.py, llm_factory.py, stt_whisper.py, embeddings.py
│   ├── api/                            # Track 2: main.py, routes/{projects.py, cases.py, reminders.py}
│   ├── ingestion/                      # Track 3: contract_parser.py, boq_parser.py, report_parser.py, indexer.py
│   ├── agents/
│   │   ├── instruction_agent.py        # Track 4
│   │   ├── scope_agent.py              # Track 4
│   │   └── variation_agent.py          # Track 5
│   └── export/                         # Track 5: variation_exporter.py (Markdown + reportlab PDF)
│
├── ui/                                 # Track 6: streamlit_app.py, views/{engineer_view.py, qs_view.py, pm_view.py}, components/case_timeline.py
│
├── data/
│   ├── seed_project/                   # Track 3: synthetic contract (~15-25 clauses) + BOQ (~25-40 lines)
│   ├── dev_set/                        # Track 7 (started Phase 2): team-labelled threshold-tuning set
│   └── test_set/                       # Track 7 (started Phase 2): 20-30 team-labelled cases + simulated_engineer_responses
│
├── eval/                               # Track 7 (Phase 5, before UI): cache.py, baselines.py, run_eval.py (calls CoordinatorService)
│
└── tests/
    ├── test_domain_and_db.py           # Track 1 unit tests
    ├── test_providers_and_api.py       # Track 2 unit/route tests
    ├── test_ingestion.py               # Track 3 unit tests
    ├── test_instruction_scope_agents.py# Track 4 unit tests
    ├── test_variation_and_export.py    # Track 5 unit tests (incl. reportlab PDF)
    ├── test_ui_smoke.py                # Track 6 UI smoke tests
    └── test_integration_e2e.py         # Track 7 full integration tests
```

**Structure Decision**: Single Python package `app/` separating deterministic domain/persistence/Coordinator (Track 1), `.env` providers + FastAPI surface (Track 2), deterministic ingestion (Track 3), LLM agents (Tracks 4–5), `reportlab` export (Track 5), Streamlit UI (`ui/`, Track 6), and datasets/evaluation/E2E QA (`data/`, `eval/`, `tests/test_integration_e2e.py`, Track 7).

---

## Phased Build Order (Evaluation Before UI; Datasets Started in Phase 2)

| Phase | Build Scope | Key Deliverables | Track Verification / Tests |
| --- | --- | --- | --- |
| **Phase 1: Foundations, DB & Providers** | `app/config.py`, `app/domain/*`, `app/db/*`, `app/providers/*` | Enums, Pydantic models, state transition table, SQLite CRUD (versioned drafts, audit, agent messages), `.env`-swappable Gemini `gemini-3.5-flash` / OpenAI clients + retry wrapper, local `faster-whisper` & embeddings | Track 1 (`test_domain_and_db.py`) + Track 2 (`test_providers_and_api.py` provider/Whisper tests) |
| **Phase 2: Ingestion, Seed Project & Start Datasets** | `app/ingestion/*`, `data/seed_project/*`, initial `data/dev_set/` & `data/test_set/` | PDF clause/`Page-X-Chunk-Y` parser, BOQ CSV/Excel parser + column mapping/validation, PDF/TXT report parser, ChromaDB indexer, 1 pre-seeded project (~15–25 clauses, ~25–40 BOQ lines), **initial team-authored dev & test cases** | Track 3 (`test_ingestion.py`) + Track 7 team peer-review of seed IDs and initial dev/test labels |
| **Phase 3: Three Agents & Deterministic Coordinator** | `app/agents/*`, `app/coordinator/*` | Instruction Agent (AR/EN/mixed -> EN, 6 critical fields + optional `deadline`), Scope Agent (RAG, conflict vs procedural distinction, zero-match, hybrid checklist), Variation Agent (verbal warning reflex + draft), `CoordinatorService` (role gates, 3-round cap precedence, QS send-back exception, citation validation, QS override audit history) & reflex reminders | Track 4 (`test_instruction_scope_agents.py`), Track 5 (`test_variation_and_export.py` agent/reflex tests), Track 1 (Coordinator invariant tests) |
| **Phase 4: `reportlab` Export & FastAPI Layer** | `app/export/variation_exporter.py`, `app/api/*` | Markdown + `reportlab` PDF exporter (at PM `SUBMITTED`), complete REST endpoints delegating 1:1 to `CoordinatorService` (`/projects`, `/cases`, `/reminders`) | Track 5 (`test_variation_and_export.py` PDF tests), Track 2 (`test_providers_and_api.py` route tests), Track 7 (`test_integration_e2e.py` via `TestClient`) |
| **Phase 5: Evaluation Harness, Baselines & Tuning** *(Before UI)* | Finalize `data/dev_set/` & `data/test_set/`, `eval/*` | Disk LLM cache (`eval/cache.py`), Single-prompt & Fixed no-loop baselines (`eval/baselines.py`), `eval/run_eval.py` calling **`CoordinatorService` directly** (same code path as API/UI) with `simulated_engineer_responses`; threshold tuned on `dev_set`; 4-way benchmark on `test_set` (Full final, Full first-turn, Single-prompt, Fixed no-loop) | Track 7 dry-run + cache/retry verification + dev/test isolation check + full benchmark run |
| **Phase 6: Streamlit Multi-Role UI** | `ui/*` | Role switcher (Site Engineer / QS / PM), project upload & column-mapping UI, voice transcript pre-extraction editor, `NEEDS_INFO` loop, QS override/reclassify/waive/send-back, PM `reportlab` PDF download, `Mark Sent to Client`, `Client Response` (`Revised` close/reopen), Audit Timeline & Agent Trace, `+N days` reminder simulator | Track 6 (`test_ui_smoke.py`) + Track 7 full team E2E manual walkthrough against `quickstart.md` |

---

## 7-Track Team Ownership Split

| Track | Suggested Owner | Owned Code & Datasets | Owned Tests (Every Track Tests Its Own Modules) |
| --- | --- | --- | --- |
| **1. Domain, DB & Coordinator** | Mohamed Khafagy | `app/config.py`, `app/domain/*`, `app/db/*`, `app/coordinator/*` | `tests/test_domain_and_db.py` |
| **2. Providers & FastAPI Layer** | Ismail Ahmed | `app/providers/*`, **`app/api/*`** | `tests/test_providers_and_api.py` |
| **3. Ingestion & Seed Project** | Omar Taha | `app/ingestion/*`, `data/seed_project/*` | `tests/test_ingestion.py` |
| **4. Instruction & Scope Agents** | Mahmoud Alshafey | `app/agents/instruction_agent.py`, `app/agents/scope_agent.py` | `tests/test_instruction_scope_agents.py` |
| **5. Variation Agent & `reportlab` Export** | Mamdouh Mohamed | `app/agents/variation_agent.py`, `app/export/*` | `tests/test_variation_and_export.py` |
| **6. Streamlit Multi-Role UI** | Mohamed Mahmoud | `ui/*` | `tests/test_ui_smoke.py` |
| **7. Datasets, Eval & Integration QA** | Mohamed Wagde | `data/dev_set/*`, `data/test_set/*`, `eval/*` | `tests/test_integration_e2e.py` & benchmark verification |

---

## 24-Decision Coverage Table (`DECISIONS.md` -> Plan & Spec Alignment)

| Decision | Summary | Where Covered in Plan | Spec (`001`) Alignment Flag |
| --- | --- | --- | --- |
| **#1** | Interactive MVP + 2-baseline evaluation harness | Phases 4–6; `app/`, `ui/`, `eval/` | **In plan & spec** (`FR-025`, User Story 8) |
| **#2** | No-password UI role switcher (Engineer, QS, PM) + Coordinator role gates | Phase 1, 3, 6; `CoordinatorService`, `ui/` | **In plan & spec** (`FR-001`, `FR-002`, User Story 4) |
| **#3** | English contracts/BOQs; AR/EN/mixed instructions -> English records | Phase 2–3; `InstructionAgent`, `stt_whisper.py` | **In plan & spec** (`FR-001`, `FR-003`, `FR-006`) |
| **#4** | Editable Whisper transcript before extraction; photo evidence + caption-only | Phase 1, 3, 4, 6; `transcribe_voice`, `submit_instruction` | **In plan & spec** (`FR-004`, `FR-005`) |
| **#5** | Multi-project Contract/BOQ upload + 1 pre-seeded synthetic project | Phase 2, 4, 6; `ingestion/`, `/api/projects`, `data/seed_project/` | **In plan & spec** (`FR-001`, `FR-019`, User Story 6) |
| **#6** | Canonical 7-state lifecycle (`RECEIVED` -> ... -> `CLOSED`) | Phase 1, 3; `enums.py`, `transitions.py`, `data-model.md` | **In plan & spec** (`Key Entities: Case`, `FR-020`–`FR-022`) |
| **#7** | Scope-label routing, 3-round auto escalation, QS reclassification + draft trigger | Phase 3, 6; `CoordinatorService`, `qs_view.py` | **In plan & spec** (`FR-013`–`FR-015`) |
| **#8** | Hybrid evidence checklist (4 core items + clause-mandated items) | Phase 3; `ScopeAgent`, `EvidenceItem` | **In plan & spec** (`FR-010`) |
| **#9** | PM->QS return; QS->Engineer send-back (non-counting/non-resetting); Client Response by PM/QS | Phase 3, 4, 6; `CoordinatorService` | **In plan & spec** (`FR-015`, `FR-020`, `FR-022`) |
| **#10** | Missing evidence routes to `NEEDS_INFO`; verbal missing written-instruction warns without blocking | Phase 3; `CoordinatorService`, `VariationAgent` | **In plan & spec** (`FR-011`) |
| **#11** | Configurable confidence threshold routing (`NEEDS_INFO` vs direct `UNDER_REVIEW`) | Phase 1, 3, 5; `config.py`, `CoordinatorService`, `dev_set` sweep | **In plan & spec** (`FR-011`, Clarifications Q1 & Q4) |
| **#12** | Contract-vs-BOQ conflict (`Ambiguous`) & zero-match (`Insufficient information`) without guessing | Phase 3; `ScopeAgent` | **In plan & spec** (`FR-009`, Clarifications Q3) |
| **#13** | MD + `reportlab` PDF at PM approval (`SUBMITTED`); separate `Mark Sent to Client` (`AWAITING_CLIENT`) | Phase 4, 6; `variation_exporter.py`, `pm_review_action`, `mark_sent_to_client` | **In plan & spec** (`FR-020`, `FR-021`, User Story 5) |
| **#14** | Reflex reminders on `NEEDS_INFO` & `AWAITING_CLIENT` + UI `+N days` simulation trigger | Phase 3, 4, 6; `reminders.py`, `/api/reminders`, `streamlit_app.py` | **In plan & spec** (`FR-023`, User Story 7) |
| **#15** | `NEEDS_INFO` merges structured fields; re-runs InstructionAgent only on new text/voice; re-runs ScopeAgent | Phase 3; `submit_needs_info` | **In plan & spec** (`FR-012`) |
| **#16** | 4 intake modes + 3 separate quantity fields (`requested_quantity`, `installed_quantity`, `boq_quantity`) | Phase 1–3; `InstructionRecord`, `report_parser.py` | **In plan & spec** (`FR-003`, `FR-006`) |
| **#17** | `.env` Gemini `gemini-3.5-flash` / OpenAI swap, local `faster-whisper`, local embeddings, eval cache/retries | Phase 1, 5; `app/providers/*`, `eval/cache.py` | **In plan & spec** (`FR-024`, `FR-025`; stack choices in `plan.md`) |
| **#18** | Eval `simulated_engineer_responses` + reporting Full final, Full first-turn, Single-prompt, Fixed no-loop | Phase 2, 5; `eval/baselines.py`, `eval/run_eval.py` | **In plan & spec** (`FR-025`, User Story 8) |
| **#19** | Audit Timeline & Agent Trace in UI + hard guardrails (roles, gates, round <= 3, valid citation IDs) | Phase 1, 3, 6; `CoordinatorService`, `case_timeline.py` | **In plan & spec** (`FR-002`, `FR-008`, `FR-017`, `FR-018`) |
| **#20** | Client `Revised` outcome choice (Close vs Reopen to `UNDER_REVIEW`) + draft version preservation | Phase 1, 3, 4, 6; `VariationDraft.version`, `record_client_response` | **In plan & spec** (`FR-022`, `SC-006`) |
| **#21** | Site Engineer read-only cross-stage visibility (edits locked outside transcript review & `NEEDS_INFO`) | Phase 6; `engineer_view.py`, `CoordinatorService` | **In plan & spec** (User Story 4, `FR-017`) |
| **#22** | Structured 6-section Variation Request template (`Markdown + reportlab PDF`) | Phase 3, 4; `VariationAgent`, `variation_exporter.py` | **In plan & spec** (`FR-016`, `FR-020`) |
| **#23** | Deterministic PDF clause/`Page-X-Chunk-Y` parser + BOQ column mapping/validation | Phase 2; `contract_parser.py`, `boq_parser.py` | **In plan & spec** (`FR-019`, Edge Cases) |
| **#24** | Pre-seeded project + team-written `test_set` (20–30 cases) + separate `dev_set` excluded from test results | Phase 2, 5; `data/seed_project/`, `data/dev_set/`, `data/test_set/` | **In plan & spec** (`FR-019`, `FR-025`, `Assumptions`) |

> **Flagged Gaps / Misalignments**: **0 / 24** decisions missing. `spec.md`, `DECISIONS.md`, and `plan.md` are aligned 1:1.

## Complexity Tracking

No constitutional or spec-alignment violations remain.
