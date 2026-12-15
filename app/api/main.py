"""FastAPI bootstrap with startup seed hook and shared CoordinatorService."""

from __future__ import annotations

from contextlib import asynccontextmanager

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


def ensure_seed_project(repository: Repository, chroma_path: str | None = None) -> Project:
    project_data, clause_rows, boq_rows = build_seed_payload()
    existing = repository.get_project(project_data["project_id"])
    if existing is not None:
        return existing
    project = Project(**project_data)
    clauses = [ContractClause(**row) for row in clause_rows]
    boq_items = [BOQItem(**row) for row in boq_rows]
    index_project(project, clauses, boq_items, repository, chroma_path=chroma_path)
    return project


def _try_build_default_coordinator(repository: Repository, settings: Settings) -> CoordinatorService | None:
    if not settings.llm_api_key or settings.llm_api_key == "your_key_here":
        return None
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
