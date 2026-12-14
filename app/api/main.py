"""FastAPI bootstrap with injectable shared CoordinatorService."""

from fastapi import FastAPI

from app.api.routes.cases import router as cases_router


def create_app(coordinator_service=None) -> FastAPI:
    application = FastAPI(title="SiteProof AI")
    application.state.coordinator_service = coordinator_service
    application.include_router(cases_router, prefix="/api")
    return application


app = create_app()
