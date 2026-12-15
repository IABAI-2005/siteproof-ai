"""FastAPI bootstrap with startup seed hook and shared CoordinatorService."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.cases import router as cases_router
from app.api.routes.projects import router as projects_router
from app.api.routes.reminders import router as reminders_router
from app.db.repository import Repository
from app.domain.models import BOQItem, ContractClause, Project
from app.ingestion.indexer import index_project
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


def create_app(
    coordinator_service=None,
    *,
    repository: Repository | None = None,
    seed_on_startup: bool = False,
    chroma_path: str | None = None,
) -> FastAPI:
    resolved_repository = repository or getattr(coordinator_service, "repository", None)

    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        if seed_on_startup and resolved_repository is not None:
            ensure_seed_project(resolved_repository, chroma_path=chroma_path)
        yield

    application = FastAPI(title="SiteProof AI", lifespan=lifespan)
    application.state.coordinator_service = coordinator_service
    application.state.repository = resolved_repository
    application.state.chroma_path = chroma_path
    application.include_router(projects_router, prefix="/api")
    application.include_router(cases_router, prefix="/api")
    application.include_router(reminders_router, prefix="/api")
    return application


app = create_app()
