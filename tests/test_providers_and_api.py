from app.config import Settings
from app.providers.llm_base import with_retries
from fastapi.testclient import TestClient
from app.api.main import create_app
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import EvidenceStatus, InstructionForm, ScopeLabel
from app.domain.models import BOQItem, ContractClause, EvidenceItem, InstructionRecord, Project, ScopeAssessment


def test_default_settings_read_model_from_env_without_hardcoded_default(monkeypatch):
    import pytest

    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("WHISPER_MODEL_SIZE", raising=False)

    bare = Settings(_env_file=None)
    assert bare.llm_model == ""
    assert bare.embedding_model == ""
    assert bare.whisper_model_size == ""
    assert bare.llm_provider in {"gemini", "openai"}
    assert bare.confidence_threshold == 0.75
    with pytest.raises(ValueError, match="LLM_MODEL"):
        bare.require_llm_model()

    monkeypatch.setenv("LLM_MODEL", "env-configured-model")
    configured = Settings(_env_file=None)
    assert configured.require_llm_model() == "env-configured-model"


def test_rate_limit_retry():
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] < 3:
            raise RuntimeError("429 rate limit")
        return "ok"

    assert with_retries(flaky, retries=3, backoff_seconds=0) == "ok"
    assert calls["count"] == 3


def test_llm_factory_dispatches_configured_provider_and_rejects_unknown(monkeypatch):
    import pytest
    from app.providers import llm_factory

    captured = {}

    class StubGemini:
        def __init__(self, api_key, model):
            captured["gemini"] = (api_key, model)

    class StubOpenAI:
        def __init__(self, api_key, model, base_url):
            captured["openai"] = (api_key, model, base_url)

    monkeypatch.setattr(llm_factory, "GeminiClient", StubGemini)
    monkeypatch.setattr(llm_factory, "OpenAIClient", StubOpenAI)

    gemini_client = llm_factory.create_llm_client(Settings(
        llm_provider="gemini", llm_model="configured-a", llm_api_key="test-key-1",
    ))
    assert isinstance(gemini_client, StubGemini)
    assert captured["gemini"] == ("test-key-1", "configured-a")

    openai_client = llm_factory.create_llm_client(Settings(
        llm_provider="OPENAI", llm_model="configured-b", llm_api_key="test-key-2",
        openai_base_url="http://localhost:8000/v1",
    ))
    assert isinstance(openai_client, StubOpenAI)
    assert captured["openai"] == ("test-key-2", "configured-b", "http://localhost:8000/v1")

    with pytest.raises(ValueError, match="LLM_MODEL"):
        llm_factory.create_llm_client(Settings(
            _env_file=None, llm_provider="gemini", llm_model="", llm_api_key="test-key-1",
        ))

    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        llm_factory.create_llm_client(Settings(_env_file=None, llm_provider="unknown-provider"))


def test_llm_clients_gemini_and_openai_with_mocked_sdks(monkeypatch):
    import sys
    import types
    import pytest
    from app.providers.gemini_client import GeminiClient
    from app.providers.openai_client import OpenAIClient

    expected = ScopeAssessment(
        scope_label=ScopeLabel.WITHIN_SCOPE, confidence=0.91, rationale="Covered by baseline.",
    )

    class FakeGenaiModels:
        def generate_content(self, *, model, contents, config=None):
            if config is None:
                return types.SimpleNamespace(text=f"echo:{model}:{contents}")
            if "json-fallback" in contents:
                return types.SimpleNamespace(parsed=None, text=expected.model_dump_json())
            return types.SimpleNamespace(parsed=expected, text="")

    class FakeGenaiClient:
        def __init__(self, *, api_key):
            self.api_key = api_key
            self.models = FakeGenaiModels()

    fake_google = types.ModuleType("google")
    fake_genai = types.ModuleType("google.genai")
    fake_genai.Client = FakeGenaiClient
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)

    with pytest.raises(ValueError, match="API key is required"):
        GeminiClient("", "configured-model")
    with pytest.raises(ValueError, match="model name is required"):
        GeminiClient("test-key", "")

    gemini = GeminiClient("test-key", "configured-model")
    assert gemini.generate_text("hello") == "echo:configured-model:hello"
    assert gemini.generate_structured("parsed", ScopeAssessment) == expected
    assert gemini.generate_structured("json-fallback", ScopeAssessment) == expected

    class FakeCompletions:
        def create(self, *, model, messages):
            prompt = messages[0]["content"]
            content = expected.model_dump_json() if "structured" in prompt else f"oa:{model}:{prompt}"
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=content))])

    class FakeOpenAI:
        def __init__(self, *, api_key, base_url=None):
            self.api_key = api_key
            self.base_url = base_url
            self.chat = types.SimpleNamespace(completions=FakeCompletions())

    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    openai_client = OpenAIClient("test-key", "configured-model", "http://localhost:8000/v1")
    assert openai_client.generate_text("ping") == "oa:configured-model:ping"
    assert openai_client.generate_structured("structured", ScopeAssessment) == expected


def _collect_schema_keys(node):
    keys = set()
    if isinstance(node, dict):
        for key, value in node.items():
            keys.add(key)
            keys.update(_collect_schema_keys(value))
    elif isinstance(node, list):
        for item in node:
            keys.update(_collect_schema_keys(item))
    return keys


def _find_empty_object_nodes(node):
    empty = []
    if isinstance(node, dict):
        if str(node.get("type", "")).lower() == "object" and not node.get("properties"):
            empty.append(node)
        for value in node.values():
            empty.extend(_find_empty_object_nodes(value))
    elif isinstance(node, list):
        for item in node:
            empty.extend(_find_empty_object_nodes(item))
    return empty


def test_gemini_structured_strips_additional_properties_and_unsupported_keywords(monkeypatch):
    import json
    import sys
    import types
    from app.providers.gemini_client import GeminiClient, UNSUPPORTED_SCHEMA_KEYWORDS
    from eval.baselines import BaselinePrediction

    captured_schemas = []

    instruction_payload = {
        "work": "Install 15 electrical sockets",
        "requested_quantity": 15.0,
        "installed_quantity": 15.0,
        "boq_quantity": 10.0,
        "location": "Floor 3",
        "deadline": None,
        "requester": "Eng. A",
        "form": "written",
        "field_confidences": [
            {"key": "work", "value": 0.95},
            {"key": "location", "value": 0.88},
        ],
        "missing_fields": [],
    }
    scope_payload = {
        "scope_label": "Possibly additional",
        "confidence": 0.91,
        "rationale": "Quantity exceeds BOQ baseline.",
        "conflict_detected": False,
        "conflict_summary": None,
        "zero_match": False,
        "cited_clause_ids": ["Clause-1.1"],
        "cited_boq_ids": ["BOQ-01"],
    }
    baseline_payload = {
        "instruction": instruction_payload,
        "scope": scope_payload,
        "missing_evidence": ["photo"],
    }

    class FakeGenaiModels:
        def generate_content(self, *, model, contents, config=None):
            captured_schemas.append(config["response_schema"])
            if contents == "instruction-parsed":
                return types.SimpleNamespace(parsed=instruction_payload, text="")
            if contents == "instruction-text":
                return types.SimpleNamespace(parsed=None, text=json.dumps(instruction_payload))
            if contents == "scope":
                return types.SimpleNamespace(parsed=scope_payload, text="")
            return types.SimpleNamespace(parsed=baseline_payload, text="")

    class FakeGenaiClient:
        def __init__(self, *, api_key):
            self.models = FakeGenaiModels()

    fake_google = types.ModuleType("google")
    fake_genai = types.ModuleType("google.genai")
    fake_genai.Client = FakeGenaiClient
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)

    gemini = GeminiClient("test-key", "configured-model")

    inst_from_parsed = gemini.generate_structured("instruction-parsed", InstructionRecord)
    inst_from_text = gemini.generate_structured("instruction-text", InstructionRecord)
    scope_res = gemini.generate_structured("scope", ScopeAssessment)
    baseline_res = gemini.generate_structured("baseline", BaselinePrediction)

    assert len(captured_schemas) == 4
    forbidden_keys = set(UNSUPPORTED_SCHEMA_KEYWORDS) | {"$defs", "$ref"}
    for sent_schema in captured_schemas:
        all_keys = _collect_schema_keys(sent_schema)
        assert "additionalProperties" not in all_keys
        assert "additional_properties" not in all_keys
        assert all_keys.isdisjoint(forbidden_keys)
        assert _find_empty_object_nodes(sent_schema) == []

    assert isinstance(inst_from_parsed, InstructionRecord)
    assert inst_from_parsed.field_confidences == {"work": 0.95, "location": 0.88}
    assert isinstance(inst_from_text, InstructionRecord)
    assert inst_from_text.field_confidences == {"work": 0.95, "location": 0.88}
    assert isinstance(scope_res, ScopeAssessment)
    assert scope_res.scope_label == ScopeLabel.POSSIBLY_ADDITIONAL
    assert isinstance(baseline_res, BaselinePrediction)
    assert baseline_res.instruction.field_confidences == {"work": 0.95, "location": 0.88}


def test_local_adapters_whisper_and_embedder(monkeypatch):
    import sys
    import types
    from pathlib import Path
    import pytest
    from app.providers.embeddings import LocalEmbedder
    from app.providers.stt_whisper import WhisperTranscriber

    seen_paths = []

    class FakeWhisperModel:
        def __init__(self, model_size, device="auto"):
            self.model_size = model_size
            self.device = device

        def transcribe(self, path):
            seen_paths.append(Path(path))
            assert Path(path).read_bytes() == b"RIFF-audio"
            segments = [types.SimpleNamespace(text="  Install 15 sockets "), types.SimpleNamespace(text="on Floor 3 ")]
            info = types.SimpleNamespace(language="ar")
            return segments, info

    fake_fw = types.ModuleType("faster_whisper")
    fake_fw.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)

    transcriber = WhisperTranscriber(model_size="small")
    assert transcriber.transcribe(b"RIFF-audio", "note.wav") == "Install 15 sockets on Floor 3"
    assert not seen_paths[0].exists()
    with pytest.raises(ValueError, match="Audio"):
        transcriber.transcribe(b"", "empty.wav")

    class FakeArray:
        def __init__(self, rows):
            self._rows = rows

        def tolist(self):
            return self._rows

    class FakeSentenceTransformer:
        def __init__(self, model_name):
            self.model_name = model_name

        def encode(self, texts, normalize_embeddings=True):
            assert normalize_embeddings is True
            return FakeArray([[float(len(text)), 1.0] for text in texts])

    fake_st = types.ModuleType("sentence_transformers")
    fake_st.SentenceTransformer = FakeSentenceTransformer
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_st)

    embedder = LocalEmbedder("configured-embedder")
    assert embedder.embed(["clause 1", "boq"]) == [[8.0, 1.0], [3.0, 1.0]]


def test_cases_us1_bootstrap_seed_hook_and_case_endpoints(tmp_path):
    from app.api.main import ensure_seed_project

    repository = Repository(connect(tmp_path / "app.db"))
    try:
        ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
        # Calling twice must remain idempotent
        ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))
        assert repository.get_project("seed-project-01") is not None
        assert repository.count("clauses") == 20
        assert repository.count("boq_items") == 30

        class StubInstruction:
            def extract(self, text, modality):
                return InstructionRecord(
                    work="Synthetic work item 1", requested_quantity=15, installed_quantity=None,
                    boq_quantity=10, location="Floor 1", requester="Unknown", form=InstructionForm.WRITTEN,
                    field_confidences={"work": 0.95, "requested_quantity": 0.95, "boq_quantity": 0.95, "location": 0.95, "requester": 0.2},
                    missing_fields=["requester", "installed_quantity"],
                )

        class StubScope:
            def assess(self, project_id, case_id, instruction):
                ready = instruction.installed_quantity is not None and instruction.requester != "Unknown"
                label = ScopeLabel.POSSIBLY_ADDITIONAL if ready else ScopeLabel.INSUFFICIENT_INFO
                evidence = [
                    EvidenceItem(
                        evidence_id=eid, case_id=case_id, name=eid, source="test",
                        status=EvidenceStatus.PRESENT if (ready or eid in {"photo", "written_instruction"}) else EvidenceStatus.MISSING,
                    )
                    for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
                ]
                return ScopeAssessment(
                    scope_label=label, confidence=0.9 if ready else 0.4, rationale="Assessed against seed project.",
                    cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                ), evidence

        service = CoordinatorService(repository, StubInstruction(), StubScope())
        app = create_app(service, repository=repository, seed_on_startup=True, chroma_path=str(tmp_path / "chroma"))
        with TestClient(app) as client:
            created = client.post("/api/cases", json={
                "project_id": "seed-project-01", "actor_role": "SITE_ENGINEER", "modality": "TEXT",
                "raw_text": "Need 15 units of synthetic work item 1 on Floor 1.",
            })
            assert created.status_code == 200
            case_id = created.json()["case"]["case_id"]
            assert created.json()["case"]["status"] == "NEEDS_INFO"

            listed = client.get("/api/cases", params={"project_id": "seed-project-01"})
            assert listed.status_code == 200
            assert [item["case"]["case_id"] for item in listed.json()] == [case_id]

            updated = client.post(f"/api/cases/{case_id}/needs-info", json={
                "actor_role": "SITE_ENGINEER", "structured_updates": {"requester": "Eng. A", "installed_quantity": 15},
            })
            assert updated.status_code == 200
            assert updated.json()["case"]["status"] == "UNDER_REVIEW"

            fetched = client.get(f"/api/cases/{case_id}")
            assert fetched.status_code == 200
            assert fetched.json()["case"]["case_id"] == case_id
            assert fetched.json()["draft"] is not None
    finally:
        repository.connection.close()


def test_transcribe_and_uploads_routes(tmp_path):
    repository = Repository(connect(tmp_path / "uploads.db"))
    try:
        from app.api.main import ensure_seed_project

        ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))

        class StubInstruction:
            def extract(self, text, modality):
                return InstructionRecord(
                    work=text[:40], requested_quantity=15, installed_quantity=15,
                    boq_quantity=10, location="Floor 1", requester="Eng. A", form=InstructionForm.WRITTEN,
                    field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
                )

        class StubScope:
            def assess(self, project_id, case_id, instruction):
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9, rationale="Exceeds BOQ.",
                    cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                ), [
                    EvidenceItem(
                        evidence_id=eid, case_id=case_id, name=eid, source="test",
                        status=EvidenceStatus.MISSING if eid == "photo" else EvidenceStatus.PRESENT,
                    )
                    for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
                ]

        class StubTranscriber:
            def transcribe_with_metadata(self, audio_bytes, filename):
                return {"transcript": f"heard {len(audio_bytes)} bytes", "detected_language": "ar"}

        service = CoordinatorService(
            repository, StubInstruction(), StubScope(),
            transcriber=StubTranscriber(), evidence_dir=tmp_path / "evidence",
        )
        client = TestClient(create_app(service))

        transcribed = client.post(
            "/api/cases/transcribe",
            files={"audio": ("site_note.wav", b"RIFF-audio", "audio/wav")},
        )
        assert transcribed.status_code == 200
        assert transcribed.json() == {"transcript": "heard 10 bytes", "detected_language": "ar"}

        bad_audio = client.post(
            "/api/cases/transcribe",
            files={"audio": ("bad.exe", b"nope", "application/octet-stream")},
        )
        assert bad_audio.status_code == 422

        photo_intake = client.post(
            "/api/cases",
            data={
                "project_id": "seed-project-01",
                "actor_role": "SITE_ENGINEER",
                "modality": "PHOTO_CAPTION",
                "raw_text": "Caption for extra cable tray",
            },
            files={"photo": ("tray.jpg", b"\xff\xd8\xff\xe0jpg", "image/jpeg")},
        )
        assert photo_intake.status_code == 200, photo_intake.text
        assert photo_intake.json()["case"]["status"] == "UNDER_REVIEW"
        assert len(photo_intake.json()["case"]["attachment_paths"]) == 1

        report_intake = client.post(
            "/api/cases",
            data={
                "project_id": "seed-project-01",
                "actor_role": "SITE_ENGINEER",
                "modality": "SITE_REPORT",
            },
            files={"report": ("daily.txt", b"Daily report extra conduit", "text/plain")},
        )
        assert report_intake.status_code == 200, report_intake.text
        report_case_id = report_intake.json()["case"]["case_id"]
        assert report_intake.json()["case"]["status"] == "NEEDS_INFO"

        resolved = client.post(
            f"/api/cases/{report_case_id}/needs-info",
            data={
                "actor_role": "SITE_ENGINEER",
                "structured_updates": "{}",
            },
            files={"photo": ("followup.png", b"\x89PNG\r\n\x1a\npng", "image/png")},
        )
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["case"]["status"] == "UNDER_REVIEW"
    finally:
        repository.connection.close()


def _make_pdf_bytes(lines: list[str]) -> bytes:
    from io import BytesIO
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    doc.build([Paragraph(line, styles["BodyText"]) for line in lines])
    return buffer.getvalue()


def test_projects_api_lists_seed_creates_mapped_project_and_returns_documents(tmp_path):
    repository = Repository(connect(tmp_path / "projects.db"))
    try:
        app = create_app(repository=repository, seed_on_startup=True, chroma_path=str(tmp_path / "chroma"))
        with TestClient(app) as client:
            listed = client.get("/api/projects")
            assert listed.status_code == 200
            assert [p["project_id"] for p in listed.json()] == ["seed-project-01"]

            contract_pdf = _make_pdf_bytes(["Clause 1.1 General Works", "Written notice required for extra works."])
            boq_csv = "code,desc,unit,qty,rate,loc\nE-01,Electrical socket,nr,10,50,Floor 3\n".encode("utf-8")
            created = client.post(
                "/api/projects",
                data={
                    "name": "Tower B Fit-Out",
                    "description": "Custom BOQ columns",
                    "column_mapping": '{"item_code":"code","description":"desc","quantity":"qty","unit_rate":"rate","section":"loc"}',
                },
                files={
                    "contract": ("contract.pdf", contract_pdf, "application/pdf"),
                    "boq": ("boq.csv", boq_csv, "text/csv"),
                },
            )
            assert created.status_code == 200, created.text
            payload = created.json()
            project_id = payload["project"]["project_id"]
            assert payload["clauses_indexed"] >= 1
            assert payload["boq_items_indexed"] == 1

            docs = client.get(f"/api/projects/{project_id}/documents")
            assert docs.status_code == 200, docs.text
            assert docs.json()["clauses"][0]["clause_id"] == "Clause-1.1"
            assert docs.json()["boq_items"][0]["item_code"] == "E-01"
    finally:
        repository.connection.close()


def test_projects_api_rejects_invalid_boq_mapping_atomically_and_indexes_unnumbered_pdf(tmp_path):
    repository = Repository(connect(tmp_path / "projects_edge.db"))
    try:
        app = create_app(repository=repository, seed_on_startup=True, chroma_path=str(tmp_path / "chroma"))
        with TestClient(app) as client:
            before_projects = repository.count("projects")
            before_clauses = repository.count("clauses")
            before_boq = repository.count("boq_items")

            contract_pdf = _make_pdf_bytes(["General conditions without explicit clause numbers.", "All extra work requires written approval."])
            bad_boq_csv = "code,desc\nE-01,Missing required columns\n".encode("utf-8")
            rejected = client.post(
                "/api/projects",
                data={"name": "Broken Project", "project_id": "proj-broken"},
                files={
                    "contract": ("unnumbered.pdf", contract_pdf, "application/pdf"),
                    "boq": ("boq.csv", bad_boq_csv, "text/csv"),
                },
            )
            assert rejected.status_code == 422
            assert "Missing required BOQ columns" in rejected.json()["detail"]
            assert repository.get_project("proj-broken") is None
            assert repository.count("projects") == before_projects
            assert repository.count("clauses") == before_clauses
            assert repository.count("boq_items") == before_boq

            valid_boq = "item_code,description,unit,quantity,unit_rate,section\nB-01,Cable tray,m,50,20,MEP\n".encode("utf-8")
            created = client.post(
                "/api/projects",
                data={"name": "Unnumbered Contract Project", "project_id": "proj-unnumbered"},
                files={
                    "contract": ("unnumbered.pdf", contract_pdf, "application/pdf"),
                    "boq": ("boq.csv", valid_boq, "text/csv"),
                },
            )
            assert created.status_code == 200, created.text
            docs = client.get("/api/projects/proj-unnumbered/documents")
            assert docs.status_code == 200
            assert docs.json()["clauses"][0]["clause_id"] == "Page-1-Chunk-1"
            assert docs.json()["boq_items"][0]["item_code"] == "B-01"
    finally:
        repository.connection.close()


def test_reminders_api_check_and_list(tmp_path):
    repository = Repository(connect(tmp_path / "reminders.db"))
    try:
        from app.api.main import ensure_seed_project

        ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))

        class StubInstruction:
            def extract(self, text, modality):
                return InstructionRecord(
                    work="Kerb work", requested_quantity=15, installed_quantity=15,
                    boq_quantity=10, location="Floor 1", requester="Eng. A", form=InstructionForm.WRITTEN,
                    field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester", "form")},
                )

        class StubScope:
            def assess(self, project_id, case_id, instruction):
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9, rationale="Exceeds BOQ.",
                    cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                ), [
                    EvidenceItem(evidence_id=eid, case_id=case_id, name=eid, source="test", status=EvidenceStatus.PRESENT)
                    for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
                ]

        service = CoordinatorService(repository, StubInstruction(), StubScope())
        client = TestClient(create_app(service, repository=repository))

        case_id = client.post("/api/cases", json={
            "project_id": "seed-project-01", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "kerb",
        }).json()["case"]["case_id"]
        client.post(f"/api/cases/{case_id}/qs-action", json={"actor_role": "QS", "action": "APPROVE_TO_PM"})
        client.post(f"/api/cases/{case_id}/pm-action", json={"actor_role": "PM", "action": "APPROVE_AND_SUBMIT"})

        # Unsent SUBMITTED case must NOT fire reminders even at +10 days
        unsent = client.post("/api/reminders/check", json={"project_id": "seed-project-01", "simulated_days_offset": 10})
        assert unsent.status_code == 200
        assert unsent.json() == []

        client.post(f"/api/cases/{case_id}/mark-sent", json={"actor_role": "PM"})
        fired = client.post("/api/reminders/check", json={"project_id": "seed-project-01", "simulated_days_offset": 6})
        assert fired.status_code == 200
        assert len(fired.json()) == 1
        assert fired.json()[0]["target_status"] == "AWAITING_CLIENT"

        listed = client.get("/api/reminders", params={"project_id": "seed-project-01"})
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert listed.json()[0]["case_id"] == case_id
    finally:
        repository.connection.close()


def test_default_app_startup_initializes_sqlite_and_seeds_project(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "default_boot.db"),
        chroma_path=str(tmp_path / "chroma"),
        llm_api_key="",
    )
    app = create_app(seed_on_startup=True, settings=settings)
    with TestClient(app) as client:
        response = client.get("/api/projects")
        assert response.status_code == 200
        assert [p["project_id"] for p in response.json()] == ["seed-project-01"]
    app.state.repository.connection.close()


def test_startup_seed_replaces_stale_project_clauses_and_boq_for_same_project_id(tmp_path):
    db_path = tmp_path / "stale_seed.db"
    repository = Repository(connect(db_path))
    repository.save_project(Project(
        project_id="seed-project-01",
        name="Cairo Office Fit-Out",
        description="Old placeholder project",
        is_seed=True,
    ))
    repository.save_clause(ContractClause(
        clause_id="Clause-99.1",
        project_id="seed-project-01",
        title="Stale clause",
        text="Old synthetic placeholder clause.",
    ))
    repository.save_boq_item(BOQItem(
        item_code="BOQ-99",
        project_id="seed-project-01",
        description="Synthetic work item 99",
        unit="nr",
        quantity=10,
        unit_rate=100,
        section="General",
    ))
    repository.connection.close()

    settings = Settings(
        database_path=str(db_path),
        chroma_path=str(tmp_path / "chroma"),
        llm_api_key="",
    )
    app = create_app(seed_on_startup=True, settings=settings)
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        assert len(projects) == 1
        assert projects[0]["project_id"] == "seed-project-01"
        assert projects[0]["name"] == "New Cairo Residential Building — Block B"

        docs = client.get("/api/projects/seed-project-01/documents").json()
        clause_ids = {c["clause_id"] for c in docs["clauses"]}
        boq_ids = {b["item_code"] for b in docs["boq_items"]}
        assert "Clause-99.1" not in clause_ids
        assert "BOQ-99" not in boq_ids
        assert len(docs["clauses"]) == 20
        assert len(docs["boq_items"]) == 30
    app.state.repository.connection.close()


def test_pm_action_route_forwards_return_reason_to_audit(tmp_path):
    repository = Repository(connect(tmp_path / "pm_reason.db"))
    try:
        from app.api.main import ensure_seed_project

        ensure_seed_project(repository, chroma_path=str(tmp_path / "chroma"))

        class StubInstruction:
            def extract(self, text, modality):
                return InstructionRecord(
                    work="Kerb", requested_quantity=15, installed_quantity=15,
                    boq_quantity=10, location="Zone A", requester="Eng. A", form=InstructionForm.WRITTEN,
                    field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "location", "requester", "form")},
                )

        class StubScope:
            def assess(self, project_id, case_id, instruction):
                return ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9, rationale="Exceeds BOQ.",
                    cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-01"],
                ), [
                    EvidenceItem(evidence_id=eid, case_id=case_id, name=eid, source="test", status=EvidenceStatus.PRESENT)
                    for eid in ("requester_identity", "installed_quantity", "photo", "written_instruction")
                ]

        service = CoordinatorService(repository, StubInstruction(), StubScope())
        client = TestClient(create_app(service, repository=repository))
        case_id = client.post("/api/cases", json={
            "project_id": "seed-project-01", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "kerb",
        }).json()["case"]["case_id"]
        client.post(f"/api/cases/{case_id}/qs-action", json={"actor_role": "QS", "action": "APPROVE_TO_PM"})

        returned = client.post(f"/api/cases/{case_id}/pm-action", json={
            "actor_role": "PM", "action": "RETURN_TO_QS", "reason": "Attach site sketch",
        })
        assert returned.status_code == 200
        assert returned.json()["case"]["status"] == "UNDER_REVIEW"
        detail = client.get(f"/api/cases/{case_id}").json()
        assert detail["audit_events"][-1]["reason"] == "Attach site sketch"
    finally:
        repository.connection.close()


def test_case_walkthrough_exports_sends_and_reopens_revised_draft():
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test"))
    repository.save_clause(ContractClause(
        clause_id="Clause-1.1", project_id="P-1", text="Variation notice required.",
    ))
    repository.save_boq_item(BOQItem(
        item_code="BOQ-1", project_id="P-1", description="Concrete kerb", unit="m",
        quantity=10, unit_rate=100, section="External works",
    ))

    class InstructionStub:
        calls = 0

        def extract(self, text, modality):
            self.calls += 1
            return InstructionRecord(
                work="Install concrete kerb", requested_quantity=20, installed_quantity=None,
                boq_quantity=10, location="Zone A", requester="Unknown", form=InstructionForm.WRITTEN,
                field_confidences={"work": 0.95, "requested_quantity": 0.95, "boq_quantity": 0.95,
                                   "location": 0.95, "requester": 0.2}, missing_fields=["installed_quantity"],
            )

    class ScopeStub:
        calls = 0

        def assess(self, project_id, case_id, instruction):
            self.calls += 1
            if self.calls == 1:
                return ScopeAssessment(
                    scope_label=ScopeLabel.INSUFFICIENT_INFO, confidence=0.4,
                    rationale="Installed quantity is missing.",
                ), [EvidenceItem(
                    evidence_id="photo", case_id=case_id, name="photo", source="test", status=EvidenceStatus.PRESENT,
                )]
            assessment = ScopeAssessment(
                scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.95,
                rationale="Quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
            )
            evidence = [EvidenceItem(
                evidence_id=name, case_id=case_id, name=name, source="test", status=EvidenceStatus.PRESENT,
            ) for name in ("requester_identity", "installed_quantity", "photo", "written_instruction")]
            return assessment, evidence

    service = CoordinatorService(repository, InstructionStub(), ScopeStub())
    client = TestClient(create_app(service))

    # Transient provider 503/429 errors map to HTTP 503 with clear detail instead of raw 500
    class BusyInstruction:
        def extract(self, text, modality):
            raise RuntimeError("503 UNAVAILABLE: high demand")

    busy_service = CoordinatorService(repository, BusyInstruction(), ScopeStub())
    busy_client = TestClient(create_app(busy_service))
    busy_resp = busy_client.post("/api/cases", json={
        "project_id": "P-1", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "kerb work",
    })
    assert busy_resp.status_code == 503
    assert "temporarily busy" in busy_resp.json()["detail"].lower()

    intake = client.post("/api/cases", json={
        "project_id": "P-1", "actor_role": "SITE_ENGINEER", "modality": "TEXT", "raw_text": "kerb work",
    })
    assert intake.status_code == 200
    case_id = intake.json()["case"]["case_id"]

    needs_info = client.post(f"/api/cases/{case_id}/needs-info", json={
        "actor_role": "SITE_ENGINEER", "structured_updates": {"requester": "Ahmed", "installed_quantity": 20},
    })
    assert needs_info.status_code == 200
    assert needs_info.json()["case"]["status"] == "UNDER_REVIEW"

    wrong_role = client.post(f"/api/cases/{case_id}/qs-action", json={
        "actor_role": "PM", "action": "APPROVE_TO_PM",
    })
    assert wrong_role.status_code == 403
    assert client.get(f"/api/cases/{case_id}").json()["case"]["status"] == "UNDER_REVIEW"

    protected_edit = client.post(f"/api/cases/{case_id}/qs-action", json={
        "actor_role": "QS", "action": "APPROVE_TO_PM", "raw_input_text": "tampered",
    })
    assert protected_edit.status_code == 403

    override = client.post(f"/api/cases/{case_id}/qs-action", json={
        "actor_role": "QS", "action": "OVERRIDE_AND_DRAFT",
        "override_scope_label": "Possibly additional",
        "override_clause_ids": ["Clause-1.1"], "override_boq_ids": ["BOQ-1"],
        "reason": "QS confirms the quantity exceeds the baseline.",
    })
    assert override.status_code == 200, override.text
    assert override.json()["draft"] is not None
    assert override.json()["scope"]["scope_label"] == "Possibly additional"

    out_of_order = client.post(f"/api/cases/{case_id}/pm-action", json={
        "actor_role": "PM", "action": "APPROVE_AND_SUBMIT",
    })
    assert out_of_order.status_code == 422
    assert client.get(f"/api/cases/{case_id}").json()["case"]["status"] == "UNDER_REVIEW"

    approved = client.post(f"/api/cases/{case_id}/qs-action", json={
        "actor_role": "QS", "action": "APPROVE_TO_PM",
    })
    assert approved.status_code == 200
    assert approved.json()["case"]["status"] == "PM_APPROVAL"
    original_draft_v1 = approved.json()["draft"]

    submitted = client.post(f"/api/cases/{case_id}/pm-action", json={
        "actor_role": "PM", "action": "APPROVE_AND_SUBMIT",
    })
    assert submitted.status_code == 200
    assert submitted.json()["case"]["status"] == "SUBMITTED"
    assert client.get(f"/api/cases/{case_id}/export?format=md").text.startswith("# Variation Request")
    pdf = client.get(f"/api/cases/{case_id}/export?format=pdf")
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF-")

    sent = client.post(f"/api/cases/{case_id}/mark-sent", json={"actor_role": "PM"})
    assert sent.json()["case"]["status"] == "AWAITING_CLIENT"
    revised = client.post(f"/api/cases/{case_id}/client-response", json={
        "actor_role": "QS", "outcome": "Revised", "reopen_for_revision": True,
    })
    assert revised.status_code == 200, revised.text
    assert revised.json()["case"]["status"] == "UNDER_REVIEW"
    assert [draft["version"] for draft in revised.json()["drafts"]] == [1, 2]
    assert revised.json()["drafts"][0] == original_draft_v1

