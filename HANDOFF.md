# SiteProof AI — Browser Audit Handoff

## 1. Current 7-Step Plan Status

1. **Inspect codebase, DB, and browser tooling** — **DONE**
2. **Fix startup seed refresh and tests** — **DONE** (`209dcd4`)
3. **Fix NEEDS_INFO prompts and evidence inputs** — **DONE** (`0224843`)
4. **Fix UI timeout, labels, i18n, reminders** — **DONE** (`89d1b2f`, `31339f7`, `3071581`, `edef993`, `c19db33`)
5. **Audit full flow in real browser** — **DONE** (`scripts/browser_audit.py` exited `0` and captured 9 screenshots in `screenshots/audit_*.png`)
6. **Fix browser audit findings and capture screenshots** — **IN PROGRESS** (major findings fixed & committed; 3 minor findings from the completed `browser_audit.py` run remain below)
7. **Run full pytest, restart servers, report** — **PENDING** (run full pytest after fixing the remaining minor audit items, restart `run.ps1` if backend changed, verify HTTP 200 on `8000/docs` and `8501`, and deliver final report)

---

## 2. Bugs & UX Issues

### Found and Fixed (Committed on `master`)
- **`209dcd4`** — **Stale seed project on startup (Issue #1):** `app/api/main.py::ensure_seed_project` now loads `data/seed_project/{project,contract_clauses,boq_items}.json`, compares stored project/clauses/BOQ against the JSON files, and deletes/re-indexes stale data (such as old `"Cairo Office Fit-Out"` / `"Synthetic work item N"`) for the same `project_id`. Added unit test in `tests/test_providers_and_api.py`.
- **`0224843`** — **NEEDS_INFO prompts & missing evidence inputs (Issues #3 & #4):**
  - Filtered `CoordinatorService._prompts` to exclude `boq_quantity` and `deadline` (and non-blocking `written_instruction` on verbal instructions).
  - Extended `CoordinatorService.submit_needs_info` and `POST /api/cases/{case_id}/needs-info` to accept `evidence_confirmations` (short note/reference per `evidence_id`) and `evidence_files` (`evidence_file_<evidence_id>` uploads), persisted across rounds so a case exits `NEEDS_INFO` in Round 1 without waiting for the 3-round cap.
  - Added on-demand export regeneration in `CoordinatorService.get_export` from SQLite drafts if missing in memory.
  - Updated `VariationAgent.generate` so `zero_boq_match_notice` is always `True` whenever `cited_boq_ids` is empty.
  - Added unit tests in `tests/test_domain_and_db.py`.
- **`89d1b2f`** — **UI timeout, spinners, dynamic evidence controls, EN/AR labels, zero-BOQ text, and reminder defaults (Issues #2, #4 UI, #5, #6):**
  - Raised `SiteProofAPIClient` timeout to `180s` (`SITEPROOF_API_TIMEOUT`), added localized `st.spinner(...)` on submit/clarify/transcribe/QS/PM/index actions, and added `submit_case_with_timeout_recovery` so a created case never shows a false timeout error.
  - Added dynamic per-evidence controls in `ui/views/engineer_view.py` (confirmation checkbox + short note/reference input + optional file upload) for every missing evidence item (`written_instruction`, `inspection_record`, `measurement_sheet`, etc.).
  - Added EN/AR human-readable labels in `ui/i18n.py` (`evidence_item_label`, `evidence_source_label`, `audit_action_label`, `message_type_label`, `agent_name_label`), removed raw enum text from visible status pills (`ui/theme.py`), formatted Agent Message Trace payloads as badges instead of raw JSON, and replaced `"None"` with `"No matching BOQ item"` / `"لا يوجد بند مطابق في جدول الكميات"` on zero-match BOQ.
  - Defaulted `Simulate +N days` to `0` and hid stale sidebar reminder alerts until `Check reminders` is clicked.
  - Showed `Reopen to QS review` checkbox only when `outcome == "Revised"`, and added a PM `Closed cases & final archives` section.
  - Added unit/AppTest coverage in `tests/test_ui_smoke.py`.
- **`31339f7`** — **Visual & RTL fixes caught in Chrome:** Raised `[data-testid="stMainBlockContainer"]` top padding (`4.5rem`) so the hero banner is never clipped under Streamlit's top bar, aligned Arabic RTL `st.subheader` headings (`[data-testid="stHeadingWithActionElements"]`), and keyed selectboxes by `lang` so option labels refresh immediately on EN/AR toggle.
- **`3071581`** — **FastAPI event-loop blocking & raw 500 on Gemini 503:** Wrapped blocking `submit_instruction`, `submit_needs_info`, and `transcribe_voice` calls in `starlette.concurrency.run_in_threadpool` in `app/api/routes/cases.py` so `GET /api/cases` and `/docs` stay responsive while Gemini runs, and mapped transient provider 429/503 errors to HTTP `503` with a clear message instead of raw `500 Internal Server Error`.
- **`edef993`** — **Feedback banner language sync:** Updated `set_feedback` / `render_feedback_banner` in `ui/theme.py` (and all callers in `engineer_view.py`, `qs_view.py`, `pm_view.py`) to store translation keys + params so active banners immediately translate when toggling EN/AR.
- **`0516121`** — **Active role reset on AR → EN toggle:** Removed `bind="query-params"` from `active_role_switcher` and `selected_project_id` in `ui/streamlit_app.py` (which caused Streamlit to reset `active_role` to `None` and fall through to the PM workspace when localized radio labels changed), and added an EN → AR → EN regression assertion in `tests/test_ui_smoke.py`.
- **`c19db33`** — **Second-case auto-selection:** Updated `_handle_intake_success` in `ui/views/engineer_view.py` to update `eng_selected_case_id_{lang}` and clear the opposite language key so submitting a second case immediately selects it in the Engineer inspect dropdown.

### Found but Not Yet Fixed
1. **Uploaded evidence filename exposes raw `evidence_id` prefix (`inspection_record`):**
   - `CoordinatorService.submit_needs_info` (`app/coordinator/coordinator.py`) stores uploaded evidence files as `f"{ev_id}_{validated_name}"` (producing `inspection_record_inspection.pdf`), which `case_timeline.py` displays in the Evidence Checklist `Detail` column, causing `browser_audit.py` to flag `Banned raw token visible: 'inspection_record'` on QS EN/AR and PM screens.
   - **Fix:** Store evidence attachments under `case_dir / ev_id / safe_name` (or display the clean basename without the `{ev_id}_` prefix in `case_timeline.py`).
2. **Sidebar `Active project` selectbox truncation in Arabic RTL (`audit_live_engineer_ar.png`):**
   - In Arabic RTL, BaseWeb's selectbox value still clips the start of the English project name (`lding — Block B (seed-project-01)`). Inspect the inner BaseWeb `[data-baseweb="select"]` single-value span CSS in `ui/theme.py` to keep LTR project names left-aligned cleanly.
3. **Two test-script verification quirks from `scripts/browser_audit.py`:**
   - `phase2_mock_e2e.audit_and_trace_render` returned `false` because `await browser.reload()` reset `active_role_switcher` back to `SITE_ENGINEER` (since `bind="query-params"` was removed from `active_role_switcher`); re-select `"Project Manager"` after reload in `browser_audit.py` (and check `audit_pm_closed_en.png` / `audit_pm_closed_ar.png` visually!).
   - `phase1_live.ar_modality_translated` returned `false` in `document.body.innerText` check even though `رسالة نصية / واتساب` IS visibly rendered in `screenshots/audit_live_engineer_ar.png` (confirm why `innerText` missed it or wait for the selectbox text).
4. **Live Gemini submit not yet completed end-to-end:**
   - Both live Gemini attempts during this audit hit Gemini's transient `503 UNAVAILABLE` / rerun cancellation (see Section 5). Only 1 live call remains in the 3-call budget — do NOT exceed 3 total unless the user explicitly raises the cap.
5. **Visual inspection pending on newly captured PM screenshots:**
   - Read and verify `screenshots/audit_pm_approval_en.png`, `screenshots/audit_pm_closed_en.png`, and `screenshots/audit_pm_closed_ar.png` (already captured by `task-499`).

---

## 3. What `scripts/browser_audit.py` Covers & Still Needs to Verify

### Already Verified Passing (`task-499`, exit code `0`, 0 live Gemini calls)
- **Phase 1 (Live app on `http://localhost:8501` + `http://127.0.0.1:8000`):**
  - Fresh seed project `"New Cairo Residential Building — Block B"` visible; stale `"Cairo Office Fit-Out"` absent.
  - `Simulate +N days` defaults to `0`; no stale alerts shown before clicking `Check reminders`.
  - Arabic RTL computed direction (`direction: rtl`) and language persistence after `Page.reload()`.
  - Narrow laptop viewport (`1024x768`) checked for horizontal overflow (0 overflow issues).
- **Phase 2 (Mock-LLM FastAPI + Streamlit full end-to-end walkthrough):**
  - **Engineer:** English case (`photo` + `written_instruction` note + `inspection_record` PDF) and Arabic case (`طوب 12 سم للقواطيع الداخلية 200 متر مربع` + requester + qty + photo + confirmation checkbox) both show human-readable labels and exit `NEEDS_INFO` into `UNDER_REVIEW` in Round 1/3 (without waiting for 3-round cap).
  - **QS:** Queue displays cases; zero-match case shows `"No matching BOQ item"` (EN) and `"لا يوجد بند مطابق في جدول الكميات"` (AR); send-back to Engineer preserves `auto_round_count == 1`; override with mandatory reason preserves original AI value (`Ambiguous` -> `Possibly additional`) in audit log; zero-match draft states `"No matching BOQ item was found"`; approve to PM succeeds.
  - **PM & Exports:** Approve & submit; `.md` and `.pdf` return HTTP `200`, PDF has `%PDF-` header and readable extracted work text, MD has disclaimer and zero-match notice; `Mark Sent to Client`; `Revised` + Reopen preserves Draft v1 and creates Draft v2; `Accepted`, `Rejected`, and `Revised` + Close all transition to `CLOSED`.
  - **Role enforcement:** Engineer `qs-action` → `403`, QS `pm-action` → `403`, Engineer `mark-sent` → `403`.
  - **Confidence bars:** All `.sp-conf-pct` values match `\d{1,3}%` (no raw floats).

### Still Needs Verification
1. Re-run `scripts/browser_audit.py` after fixing the `inspection_record_` filename prefix and re-selecting `"Project Manager"` after reload on `audit_pm_closed_*` so `dom_issues == []` and `audit_and_trace_render == true`.
2. Visually inspect `screenshots/audit_pm_approval_en.png`, `screenshots/audit_pm_closed_en.png`, `screenshots/audit_pm_closed_ar.png` (and re-capture any screen modified by the remaining fixes).
3. Verify `Check reminders` button with `+0` vs `+6` days inside `browser_audit.py` (currently only initial state before clicking is asserted in `browser_audit.py`, while `tests/test_ui_smoke.py` tests clicking it).
4. Run full `pytest` suite after final fixes and verify `git status` is clean.

---

## 4. Exact Commands

### Restart Servers (Run Outside Sandbox / Host Shell so Browser Can Reach Localhost)
```powershell
cd D:\Agents
.\stop.ps1
.\run.ps1
```
Verify both endpoints return HTTP `200`:
```powershell
(Invoke-WebRequest http://127.0.0.1:8000/docs -UseBasicParsing).StatusCode
(Invoke-WebRequest http://localhost:8501 -UseBasicParsing).StatusCode
```
*(Note: From an agent tool session on Windows, keep the servers alive by launching `.\run.ps1` with `IsDaemon: true` and `BypassSandbox: true`, waiting on the PIDs in `$env:TEMP\siteproof-run\pids.json`.)*

### Run Full Test Suite
```powershell
cd D:\Agents
C:\Python315\python.exe -m pytest -q --basetemp="$env:TEMP\pytest-run"
```

### Run Browser Audit Script (0 Live Gemini Calls)
```powershell
cd D:\Agents
C:\Python315\python.exe scripts\browser_audit.py
```

---

## 5. Binding Rules Still in Force

- **Do NOT run the evaluation (`T043`)** (`eval/run_eval.py`). Leave `T043` unchecked `[ ]` in `specs/001-core-case-lifecycle/tasks.md`.
- **Live Gemini calls cap:** **At most 3 in total** across this entire audit.
  - **Used so far: 2 attempts** (1 failed with Gemini `503 UNAVAILABLE` during `task-364`; 1 started during `task-389` before Streamlit rerun cancelled it; **0** used in `task-499`).
  - **Remaining budget: at most 1 live Gemini call** (note: a full `submit_instruction` requires 2 Gemini calls — Instruction + Scope — so do NOT run another live `submit_instruction`; use mocked paths or existing cases).
- **Never commit `.env` or any `.db` file** (verify `git ls-files | Select-String -Pattern "(^\.env$|\.db$)"` is empty).
- **Do NOT change agent prompts** (`app/agents/instruction_agent.py`, `app/agents/scope_agent.py` prompts) **or domain models** (`app/domain/models.py`, `app/domain/enums.py`).
- **Commit after each fix** and run the full `pytest` suite before finishing.
