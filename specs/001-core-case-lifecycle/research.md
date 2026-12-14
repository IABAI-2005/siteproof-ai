# Phase 0 Research: SiteProof AI

**Feature**: `001-core-case-lifecycle` (incorporating `DECISIONS.md` #1–#24) | **Date**: 2026-12-15

## 1. Provider-Agnostic LLM Layer (Default: Gemini `gemini-3.5-flash`)
- **Decision**: Abstract all LLM calls behind `app/providers/llm_base.py` (`LLMClient` protocol supporting `generate_structured(prompt, schema)` and `generate_text(prompt)`), configured via `.env` (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`). Default to Google Gemini (`gemini-3.5-flash`) with an OpenAI-compatible client (`openai_client.py`) implemented against the same interface and wrapped with exponential-backoff retries on HTTP 429 / rate-limit errors.
- **Rationale**: Satisfies free-tier access from Egypt (Decision #17), avoids vendor lock-in inside agent modules, and enforces strict Pydantic schema outputs for extraction, scope classification, and drafting.
- **Alternatives considered**: Calling `google-genai` or `openai` directly inside each agent (rejected: couples agent logic to a single SDK and duplicates retry/parsing code); LangChain/CrewAI orchestration (rejected: obscures the deterministic Coordinator state machine required by `IDEA.md`).

## 2. Local Speech-to-Text (`faster-whisper`)
- **Decision**: Use local `faster-whisper` (`app/providers/stt_whisper.py`) with configurable model size (default `small` or `medium` via `.env`, `WHISPER_MODEL_SIZE`, `WHISPER_DEVICE`) supporting auto-detected Arabic, English, and mixed Arabic-English audio. Return transcript text for mandatory Site Engineer review/editing before running the Instruction Agent.
- **Rationale**: Zero per-minute cloud cost, offline execution on Windows, and strong multilingual support for Egyptian site speech (Decisions #3, #4, #17).
- **Alternatives considered**: OpenAI Whisper API (rejected per Decision #17 in favor of local execution); `openai-whisper` PyTorch reference package (slower CPU inference and heavier runtime footprint than CTranslate2-backed `faster-whisper`).

## 3. Local Embeddings & Hybrid Contract/BOQ Retrieval (`ChromaDB` + SQLite)
- **Decision**: Use local `sentence-transformers` embeddings (`all-MiniLM-L6-v2` or configurable via `.env`) inside `ChromaDB` for semantic retrieval of Contract Clauses and BOQ descriptions, paired with deterministic SQLite lookups for exact `clause_id` / `item_code` validation and `boq_quantity` comparison.
- **Rationale**: Fully local embeddings avoid external embedding API quotas (Decision #17), while keeping SQLite as the authoritative source of valid IDs ensures the Coordinator can deterministically reject any hallucinated citation (Decision #19, `FR-008`).
- **Alternatives considered**: ChromaDB default ONNX download only without explicit adapter (kept configurable via `embeddings.py`); pure keyword/BM25 search (misses Arabic-translated synonyms and paraphrases across site instructions vs formal English BOQ text).

## 4. Deterministic Document Ingestion (`PyMuPDF` / `pdfplumber` + `openpyxl` / `csv`)
- **Decision**: Parse Contract PDFs using `PyMuPDF` (`fitz`) with `pdfplumber` fallback, splitting by detected clause headers (`Clause X.Y`, `Section X`) and falling back to deterministic `Page-X-Chunk-Y` identifiers for unnumbered sections (Decision #23). Parse BOQ CSV/Excel files via `csv` / `openpyxl`, validating required columns (`item_code`, `description`, `unit`, `quantity`, `unit_rate`, `section`) and accepting an optional user-supplied column mapping dictionary. Parse optional PDF/TXT site reports with the same PDF/text reader.
- **Rationale**: Zero LLM cost during ingestion, repeatable chunk IDs for citation validation and evaluation ground-truth alignment, and clear validation errors on malformed uploads.
- **Alternatives considered**: LLM-based PDF/BOQ normalization during ingestion (rejected in Decision #23 as slow, non-deterministic, and expensive on free-tier quotas).

## 5. PDF Export Library (`reportlab`)
- **Decision**: Use `reportlab` (pure Python wheel) alongside Markdown rendering in `app/export/variation_exporter.py` to generate Variation Request PDFs at PM approval (`SUBMITTED`).
- **Rationale**: Avoids WeasyPrint's GTK/Pango native DLL installation issues on Windows while producing clean, paginated, structured tables, headers, draft version tags, disclaimer boxes, and QS/PM sign-off blocks (Decision #22).
- **Alternatives considered**: `weasyprint` (rejected due to Windows native dependency friction); `fpdf2` (viable alternative, `reportlab` chosen for richer table flowables and explicit user directive).

## 6. Single Shared Execution Path for UI, API, and Evaluation Harness
- **Decision**: Implement all domain orchestration inside `CoordinatorService` (`app/coordinator/coordinator.py`) backed by SQLite (`app/db/repository.py`). Both the FastAPI routes (`app/api/routes/*`, consumed by Streamlit `ui/*`) and the evaluation runner (`eval/run_eval.py`) invoke the exact same `CoordinatorService` entry points (`create_case_from_text`, `submit_needs_info`, `check_reminders`, etc.)—with `eval/run_eval.py` injecting a disk-cached `LLMClient` wrapper (`eval/cache.py`) and an isolated temporary SQLite/Chroma workspace per eval run.
- **Rationale**: Guarantees that evaluation metrics measure the exact same Coordinator state machine, prompts, citation validator, and 3-round loop that users interact with in the UI—eliminating any parallel code path drift.
- **Alternatives considered**: Re-implementing a lightweight agent loop inside `eval/run_eval.py` (explicitly prohibited by user constraint; creates drift between evaluated behavior and production behavior).

## 7. Evaluation Cache, Baselines & Dev/Test Isolation
- **Decision**:
  - Wrap `LLMClient` in `eval/cache.py` using a deterministic SHA-256 cache key `(provider, model, schema_name, system_prompt, user_prompt)` stored as JSON on disk (`.eval_cache/`) with exponential backoff on rate limits.
  - Keep `data/dev_set/` (~5–8 team-labelled cases) strictly for calibrating `CONFIDENCE_THRESHOLD`, and exclude it from `eval/run_eval.py` test reporting on `data/test_set/` (~20–30 team-labelled cases).
  - Run `eval/baselines.py` for: (a) **Single-prompt baseline** (1 LLM call with retrieved context, no loop/coordinator), (b) **Fixed no-loop pipeline** (Instruction Agent + Scope Agent once, no `NEEDS_INFO` rounds), and compare against **Full System (first-turn)** and **Full System (final post-loop with `simulated_engineer_responses`)**.
- **Rationale**: Enables reproducible, quota-safe comparisons on Gemini free tier and fair single-turn vs multi-turn attribution (Decisions #17, #18, #24).
