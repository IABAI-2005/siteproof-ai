# SiteProof AI

Decision-support workflow for construction site instructions, contract/BOQ scope checks, sequential QS -> PM variation approval, Markdown/PDF (`reportlab`) export, reflex reminders, and cached evaluation.

> **Decision-support only:** generated drafts explicitly state no legal interpretation and no monetary approval.

## Run it

1. Copy `.env.example` to `.env` and set `LLM_MODEL` and `LLM_API_KEY`.
2. Start both FastAPI and Streamlit (auto-seeding the sample project) with `.\run.ps1`.
3. Open the Streamlit UI at `http://localhost:8501`.
4. Open the FastAPI docs at `http://127.0.0.1:8000/docs`.
5. Stop both background servers anytime with `.\stop.ps1`.

## Prerequisites & Setup

- Python `>=3.11` (see `pyproject.toml`)
- Core dependencies: `fastapi`, `pydantic`, `pydantic-settings`, `reportlab`, `streamlit`, `uvicorn`
- Optional provider/ingestion adapters (loaded lazily when used): `google-genai`, `openai`, `faster-whisper`, `sentence-transformers`, `chromadb`, `pymupdf` (`fitz`), `pdfplumber`, `openpyxl`

```powershell
python -m pip install -e .
Copy-Item .env.example .env
```

## Configuration & Provider Switching (`.env`)

All runtime settings are loaded by `app.config.Settings` from `.env` (template in `.env.example`). No model names or secrets are hardcoded in application code; `.env.example` is the single place that defines the default `LLM_MODEL` (`gemini-3.5-flash`), and starting an LLM client without `LLM_MODEL` set in `.env` raises a clear configuration error.

| Variable | Template (`.env.example`) | Purpose |
| --- | --- | --- |
| `LLM_PROVIDER` | `gemini` | `gemini` or `openai` (swappable without changing agent code) |
| `LLM_MODEL` | `gemini-3.5-flash` | Required provider model identifier (read from `.env` only) |
| `LLM_API_KEY` | `your_key_here` | Provider API key |
| `OPENAI_BASE_URL` | *(empty)* | Optional base URL for OpenAI-compatible endpoints |
| `WHISPER_MODEL_SIZE` | `small` | Local `faster-whisper` model size |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Local `sentence-transformers` model name |
| `CONFIDENCE_THRESHOLD` | `0.75` | Escalation threshold (tuned on `data/dev_set/` only) |
| `NEEDS_INFO_REMINDER_DAYS` | `2` | Days before `NEEDS_INFO` reminders fire |
| `AWAITING_CLIENT_REMINDER_DAYS` | `5` | Days post `Mark Sent to Client` before client reminders fire |
| `DATABASE_PATH` | `./data/siteproof.db` | SQLite database path |
| `CHROMA_PATH` | `./data/chroma` | Optional local ChromaDB directory |

To switch providers, change `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` (and optionally `OPENAI_BASE_URL`) in `.env`.

### Provider outage behavior (offline demo mode)

The normal path always calls the configured provider first. If that provider rejects a request (quota/429, 503, network failure, or a missing SDK), the Coordinator degrades to a deterministic offline engine instead of failing intake:

- Extraction records only facts explicitly present in the submitted text; missing facts stay empty and route to `NEEDS_INFO`.
- Scope assessment matches only indexed contract and BOQ IDs, so citations can never be hallucinated.
- The case is stored with `ai_mode: "offline"`, the API response carries it, and the UI shows an offline-mode chip and notice on the case header plus the timeline rationale.
- Provider errors that are not availability failures (bad input, programming errors) still surface unchanged.
- Hard quota exhaustion (for example a daily free-tier limit with a multi-hour retry hint) is not retried; the second and later cases skip the dead provider for five minutes and answer immediately from the offline engine.
- If `LLM_API_KEY` is empty or still the `.env.example` placeholder, the app starts directly in offline demo mode instead of refusing requests.

PDF/XLSX ingestion (`pymupdf`, `openpyxl`) and voice transcription (`faster-whisper`) stay optional. When they are not installed, the API returns `422` with an actionable message (for example, paste the transcript manually) instead of a raw server error. Install them with `python -m pip install -e ".[documents,voice]"`.

## Running the Application

Start the FastAPI backend:

```powershell
uvicorn app.api.main:app --reload
```

Start the passwordless 3-role Streamlit UI (points to `SITEPROOF_API_URL`, default `http://127.0.0.1:8000`):

```powershell
streamlit run ui/streamlit_app.py
```

### Deploying from GitHub (single public link)

Streamlit Community Cloud can run this repository directly and give you one stable public URL:

1. Sign in at `https://share.streamlit.io` with GitHub (the repository is public).
2. **New app** -> repository `IABAI-2005/siteproof-ai` -> branch `main` -> main file `ui/streamlit_app.py` -> **Deploy**.
3. Leave secrets empty for the offline demo, or add `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY` under **Advanced settings** to use the live provider.

`requirements.txt` pins the hosting stack. On hosts that start only the Streamlit process, `ui/embedded_api.py` starts the FastAPI backend on a loopback port inside the same process, so a single app serves both layers. Set `SITEPROOF_EMBEDDED_API=0` to disable it when a separate API is deployed. Hosted storage is ephemeral: SQLite is reseeded on restart and exports live in memory.

### API Surface (`app/api/routes/`)

- **Projects (`projects.py`)**: `GET /api/projects`, `POST /api/projects` (multipart Contract PDF + BOQ CSV/XLSX + optional `column_mapping` JSON), `GET /api/projects/{project_id}/documents`
- **Cases (`cases.py`)**: `POST /api/cases/transcribe`, `POST /api/cases`, `GET /api/cases`, `GET /api/cases/{case_id}`, `POST /api/cases/{case_id}/needs-info`, `POST /api/cases/{case_id}/qs-action`, `POST /api/cases/{case_id}/pm-action`, `GET /api/cases/{case_id}/export?format=md|pdf`, `POST /api/cases/{case_id}/mark-sent`, `POST /api/cases/{case_id}/client-response`
- **Reminders (`reminders.py`)**: `POST /api/reminders/check`, `GET /api/reminders`

Error responses map `PermissionError` to HTTP `403` and `CitationValidationError`/`ValueError` to HTTP `422`.

## Running Tests (Offline, Zero Live API Calls)

```powershell
python -m pytest -q --basetemp="$env:TEMP\pytest-run"
```

## Evaluation Harness (`eval/run_eval.py`)

`eval/run_eval.py` executes the exact same `CoordinatorService.submit_instruction` and `submit_needs_info` path as the API/UI alongside `eval/baselines.py`, caching every LLM response under `.eval_cache/` via `eval/cache.py`.

> **Dataset provenance:** Every case in `data/dev_set/` and `data/test_set/` is **author-labelled (single author, not independently verified)** against the synthetic residential building project in `data/seed_project/`.

```powershell
# Dev-only threshold sweep (data/dev_set/, excluded from test metrics)
python -m eval.run_eval --split dev --sweep-thresholds 0.65 0.75 0.85

# Full 4-way test benchmark (data/test_set/)
python -m eval.run_eval --split test

# Offline replay against a warm cache (fails loudly with OfflineCacheMissError on any cache miss)
python -m eval.run_eval --split test --offline --cache-dir .eval_cache --output-dir eval/results
```

Outputs are written to `<output-dir>/<split>/cases/<case_id>.json` and `<output-dir>/<split>/summary.json` (or `threshold_<value>/` subdirectories plus top-level `dev/summary.json` for sweeps). Passing `--sweep-thresholds` with `--split test` raises `ValueError` to prevent dev/test leakage.
