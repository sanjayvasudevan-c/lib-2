from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.internal import router as internal_router
from app.api.v1 import router as v1_router
from app.settings import Settings, get_settings

DEV_ORIGINS = ["http://localhost:8081", "http://localhost:19006", "http://localhost:5000"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.check_secrets()
    dev = settings.is_dev

    app = FastAPI(
        title="Library Navigator API",
        version="2.0.0",
        description="Local-first FastAPI + PostgreSQL backend for Library Navigator",
    )
    app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(dict.fromkeys([*settings.cors_origins, *(DEV_ORIGINS if dev else [])])),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Internal-Secret"],
    )

    @app.get("/health")
    def health_check():
        return {"status": "ok", "service": "library-backend", "db": "postgresql"}

    app.include_router(v1_router, prefix="/v1")
    app.include_router(internal_router, prefix="/internal")

    if dev:
        from app.api.v1.dev import router as dev_router

        app.include_router(dev_router, prefix="/v1/dev")

    return app


def __getattr__(name: str):
    """`uvicorn main:app` builds the app on first use, so importing this module never needs the secrets."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
