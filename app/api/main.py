"""FastAPI bootstrap with startup seed hook and shared CoordinatorService."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
from pathlib import Path

from fastapi import FastAPI

from app.agents.instruction_agent import InstructionAgent
from app.agents.scope_agent import ScopeAgent
from app.agents.variation_agent import VariationAgent
from app.api.routes.cases import router as cases_router
from app.api.routes.projects import router as projects_router
from app.api.routes.reminders import router as reminders_router
from app.config import Settings
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.models import BOQItem, ContractClause, Project
from app.ingestion.indexer import index_project
from app.providers.llm_factory import create_llm_client
from data.seed_project.seed import build_seed_payload


_DEFAULT_SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed_project"


def _load_seed_payload(seed_dir: Path | None = None) -> tuple[dict, list[dict], list[dict]]:
    directory = seed_dir or _DEFAULT_SEED_DIR
    project_file = directory / "project.json"
    clauses_file = directory / "contract_clauses.json"
    boq_file = directory / "boq_items.json"
    if project_file.is_file() and clauses_file.is_file() and boq_file.is_file():
        return (
            json.loads(project_file.read_text(encoding="utf-8")),
            json.loads(clauses_file.read_text(encoding="utf-8")),
            json.loads(boq_file.read_text(encoding="utf-8")),
        )
    return build_seed_payload()


def _seed_matches_stored(
    existing: Project,
    target: Project,
    existing_clauses: list[ContractClause],
    target_clauses: list[ContractClause],
    existing_boq: list[BOQItem],
    target_boq: list[BOQItem],
) -> bool:
    if (
        existing.name != target.name
        or existing.description != target.description
        or existing.is_seed != target.is_seed
    ):
        return False
    clause_key = lambda c: (c.clause_id, c.title, c.text, c.page_num, tuple(c.required_evidence_hints))
    if sorted(clause_key(c) for c in existing_clauses) != sorted(clause_key(c) for c in target_clauses):
        return False
    boq_key = lambda b: (b.item_code, b.description, b.unit, b.quantity, b.unit_rate, b.section)
    return sorted(boq_key(b) for b in existing_boq) == sorted(boq_key(b) for b in target_boq)


def ensure_seed_project(
    repository: Repository,
    chroma_path: str | None = None,
    seed_dir: Path | None = None,
) -> Project:
    project_data, clause_rows, boq_rows = _load_seed_payload(seed_dir)
    project = Project(**project_data)
    clauses = [ContractClause(**row) for row in clause_rows]
    boq_items = [BOQItem(**row) for row in boq_rows]
    existing = repository.get_project(project.project_id)
    if existing is not None and _seed_matches_stored(
        existing,
        project,
        repository.list_clauses(project.project_id),
        clauses,
        repository.list_boq_items(project.project_id),
        boq_items,
    ):
        return existing
    if existing is not None:
        repository.connection.execute("DELETE FROM clauses WHERE project_id = ?", (project.project_id,))
        repository.connection.execute("DELETE FROM boq_items WHERE project_id = ?", (project.project_id,))
        repository.connection.commit()
    index_project(project, clauses, boq_items, repository, chroma_path=chroma_path)
    return project


class _UnconfiguredLLM:
    """Availability stub so a missing API key still yields a working offline workspace."""

    _MESSAGE = "LLM provider is not configured; running in offline demo mode."

    def generate_structured(self, prompt, schema):
        raise RuntimeError(self._MESSAGE)

    def generate_text(self, prompt):
        raise RuntimeError(self._MESSAGE)


def _try_build_default_coordinator(repository: Repository, settings: Settings) -> CoordinatorService | None:
    if not settings.llm_api_key or settings.llm_api_key == "your_key_here":
        llm_client = _UnconfiguredLLM()
    else:
        llm_client = create_llm_client(settings)
    return CoordinatorService(
        repository=repository,
        instruction_agent=InstructionAgent(llm_client),
        scope_agent=ScopeAgent(llm_client, repository),
        variation_agent=VariationAgent(),
        confidence_threshold=settings.confidence_threshold,
    )


def create_app(
    coordinator_service=None,
    *,
    repository: Repository | None = None,
    seed_on_startup: bool = False,
    chroma_path: str | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    resolved_repository = repository or getattr(coordinator_service, "repository", None)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        runtime_settings = settings or Settings()
        resolved_chroma = chroma_path if chroma_path is not None else runtime_settings.chroma_path
        active_repo = application.state.repository
        if seed_on_startup and active_repo is None:
            active_repo = Repository(connect(runtime_settings.database_path))
            application.state.repository = active_repo
            application.state.chroma_path = resolved_chroma
        if seed_on_startup and active_repo is not None:
            ensure_seed_project(active_repo, chroma_path=resolved_chroma)
        if seed_on_startup and application.state.coordinator_service is None and active_repo is not None:
            application.state.coordinator_service = _try_build_default_coordinator(active_repo, runtime_settings)
        yield

    application = FastAPI(title="SiteProof AI", lifespan=lifespan)
    application.state.coordinator_service = coordinator_service
    application.state.repository = resolved_repository
    application.state.chroma_path = chroma_path
    application.include_router(projects_router, prefix="/api")
    application.include_router(cases_router, prefix="/api")
    application.include_router(reminders_router, prefix="/api")
    return application


app = create_app(seed_on_startup=True)
