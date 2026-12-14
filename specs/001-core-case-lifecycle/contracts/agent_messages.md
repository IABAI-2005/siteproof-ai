# Interface Contract: Typed Agent Messages, Provider Env & Eval Dataset Schema

## 1. Internal Typed Agent Messages (`AgentMessage.message_type`)
Agents never call each other directly; the Coordinator constructs, stores, and routes typed payloads:
- `INSTRUCTION_EXTRACTION_REQUEST` (`Coordinator` -> `InstructionAgent`): `{ case_id, raw_text, modality, existing_record? }`
- `INSTRUCTION_EXTRACTED` (`InstructionAgent` -> `Coordinator`): `{ record: InstructionRecord }`
- `SCOPE_ASSESSMENT_REQUEST` (`Coordinator` -> `ScopeAgent`): `{ case_id, project_id, record: InstructionRecord, retrieved_clauses, retrieved_boq_items }`
- `SCOPE_ASSESSED` (`ScopeAgent` -> `Coordinator`): `{ assessment: ScopeAssessment, evidence_checklist: list[EvidenceItem], warnings: list[str] }`
- `NEEDS_INFO_REQUESTED` (`Coordinator` -> `VariationAgent` -> `Site Engineer`): `{ round_num, missing_items: list[str], low_confidence_fields: list[str] }`
- `DRAFT_VARIATION_REQUEST` (`Coordinator` -> `VariationAgent`): `{ case_id, record, assessment, evidence_checklist, warnings, zero_boq_match: bool }`
- `VARIATION_DRAFT_CREATED` (`VariationAgent` -> `Coordinator`): `{ draft: VariationDraft }`

## 2. Environment Configuration Contract (`.env.example`)
```ini
LLM_PROVIDER=gemini                 # gemini | openai
LLM_MODEL=gemini-3.5-flash          # swappable without touching agents
LLM_API_KEY=your_key_here
OPENAI_BASE_URL=                    # optional for OpenAI-compatible endpoints
WHISPER_MODEL_SIZE=small
EMBEDDING_MODEL=all-MiniLM-L6-v2
CONFIDENCE_THRESHOLD=0.75           # calibrated on data/dev_set only
NEEDS_INFO_REMINDER_DAYS=2
AWAITING_CLIENT_REMINDER_DAYS=5
DATABASE_PATH=./data/siteproof.db
CHROMA_PATH=./data/chroma
```

## 3. Evaluation Dataset Case Schema (`data/dev_set/*.json` & `data/test_set/*.json`)
```json
{
  "case_id": "TEST-001",
  "project_id": "seed-project-01",
  "language": "mixed_ar_en",
  "modality": "TEXT",
  "initial_input": "Consultant wants 15 extra electrical points on Floor 3...",
  "simulated_engineer_responses": {
    "round_1": {
      "requester": "Eng. Tarek Mansour",
      "installed_quantity": 0,
      "photo_attached": true
    }
  },
  "ground_truth": {
    "extracted_fields": {
      "work": "electrical socket outlet points",
      "requested_quantity": 15,
      "location": "Floor 3",
      "form": "verbal"
    },
    "expected_scope_label": "Possibly additional",
    "expected_clause_ids": ["Clause-13.1"],
    "expected_boq_ids": ["BOQ-E-04"],
    "expected_missing_evidence_initial": ["requester_identity", "installed_quantity", "photo", "written_instruction"],
    "has_conflict": false
  }
}
```
- **Rule**: Ground truth is authored and reviewed by the team (never LLM-generated). `data/dev_set/` is excluded from `eval/run_eval.py` test metrics.
