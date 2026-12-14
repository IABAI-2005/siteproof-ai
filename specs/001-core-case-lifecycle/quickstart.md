# Quickstart Validation Guide: SiteProof AI

**Prerequisites**: Python 3.11+, dependencies installed (`pip install -e .`), `.env` copied from `.env.example` with `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash`, and `LLM_API_KEY` set.

## 1. Automated Verification by Track & Integration
- **Run all track unit & integration tests (offline/mocked LLM)**:
  ```powershell
  pytest tests/
  ```
- **Expected**: All 7 test modules pass (`test_domain_and_db.py`, `test_providers_and_api.py`, `test_ingestion.py`, `test_instruction_scope_agents.py`, `test_variation_and_export.py`, `test_ui_smoke.py`, `test_integration_e2e.py`), proving 0 role-gate leaks, 0 fabricated citations, max 3 automatic `NEEDS_INFO` rounds, QS send-back round preservation, verbal-instruction warning non-blocking, and valid `reportlab` PDF output.

## 2. Evaluation Harness Validation (Phase 5 — Shared Code Path)
- **Step A — Tune threshold on Dev Set (excluded from test metrics)**:
  ```powershell
  python -m eval.run_eval --split dev --sweep-thresholds 0.65 0.75 0.85
  ```
- **Step B — Run Full 4-Way Benchmark on Test Set**:
  ```powershell
  python -m eval.run_eval --split test
  ```
- **Expected**: Outputs measured comparison table for (1) Full Multi-Agent (final post-loop), (2) Full Multi-Agent (first-turn), (3) Single-prompt baseline, and (4) Fixed no-loop pipeline across extraction accuracy, scope accuracy, `Possibly additional` recall, evidence completeness, invalid action rate (`0%`), human intervention rate, and processing time. Re-running hits `.eval_cache/` with 0 duplicate LLM calls.

## 3. End-to-End Interactive UI Walkthrough (Phase 6)
1. Start FastAPI backend: `uvicorn app.api.main:app --reload`
2. Start Streamlit UI: `streamlit run ui/streamlit_app.py`
3. Verify the pre-seeded synthetic project loads automatically (`~15–25` clauses, `~25–40` BOQ lines).
4. **Site Engineer role**:
   - Upload an Arabic/mixed voice note -> edit transcript before extraction -> confirm -> verify structured English record + `NEEDS_INFO` request.
   - Submit structured answers across 1–2 rounds -> verify automatic escalation on round 3 for an ambiguous/incomplete test case.
   - Submit a verbal `Possibly additional` instruction with photo + requester + installed quantity (no written instruction) -> verify it enters `UNDER_REVIEW` with a draft and missing-written-instruction warning.
5. **QS role**:
   - Inspect Audit Timeline & Agent Message Trace.
   - Override an escalated case (or zero-BOQ-match case) to `Possibly additional` -> verify audit log records original AI value, QS value, and reason -> trigger/edit draft -> approve to `PM_APPROVAL`.
6. **PM role**:
   - Approve to `SUBMITTED` -> download generated Markdown and `reportlab` PDF variation request -> click `Mark Sent to Client` (`AWAITING_CLIENT`).
7. **Reminders & Revision**:
   - Click `Simulate +6 days / Check Reminders` -> verify `AWAITING_CLIENT` reminder logged.
   - Record Client Response = `Revised` -> choose Reopen to `UNDER_REVIEW` -> verify Draft v1 is preserved alongside Draft v2.
