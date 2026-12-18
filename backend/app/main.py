from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import create_db_engine, create_session_factory
from app.services.storage import AttachmentStorage, LocalFilesystemStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings: Settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    engine: Engine = create_db_engine(resolved_settings)
    session_factory: sessionmaker[Session] = create_session_factory(engine)
    attachment_storage: AttachmentStorage = LocalFilesystemStorage(
        resolved_settings.attachments_storage_dir,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app: FastAPI = FastAPI(
        title=resolved_settings.app_name,
        version="1.0.0",
        docs_url=None if resolved_settings.is_production else "/docs",
        redoc_url=None if resolved_settings.is_production else "/redoc",
        openapi_url=None if resolved_settings.is_production else "/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.db_engine = engine
    app.state.session_factory = session_factory
    app.state.attachment_storage = attachment_storage

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return app


app: FastAPI = create_app()
