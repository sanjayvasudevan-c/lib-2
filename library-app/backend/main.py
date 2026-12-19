import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.internal import router as internal_router
from app.api.v1 import router as v1_router
from app.body_limit import BodyLimitMiddleware
from app.settings import Settings, get_settings

DEV_ORIGINS = ["http://localhost:8081", "http://localhost:19006", "http://localhost:5000"]


def _warm_assistant(settings: Settings) -> None:
    """Builds the search index before the first question, which would otherwise outlast the client's timeout."""
    try:
        from app.assistant.deps import get_assistant
        from app.cms.deps import get_pack_storage, get_store

        get_assistant(get_store(settings), get_pack_storage(settings)).holder.get()
    except Exception:  # noqa: BLE001 - the first request builds it instead
        logging.getLogger("startup").warning("assistant warm-up failed", exc_info=True)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    threading.Thread(target=_warm_assistant, args=(settings,), name="assistant-warmup", daemon=True).start()
    stop = None
    if settings.is_dev and settings.dev_scheduler:
        from app.cms.deps import get_pack_storage, get_store
        from app.jobs import dev_scheduler
        from app.ops.deps import get_notifier

        store = get_store(settings)
        stop = dev_scheduler.start(store, get_pack_storage(settings), get_notifier(store, settings, None))
    yield
    if stop:
        stop.set()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.check_secrets()
    dev = settings.is_dev

    app = FastAPI(
        title="Library Navigator API",
        version="2.0.0",
        lifespan=_lifespan,
        description="Local-first FastAPI + PostgreSQL backend for Library Navigator",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.settings = settings

    app.add_middleware(BodyLimitMiddleware)  # added first, so CORS wraps it and the 413 is readable by the browser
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
