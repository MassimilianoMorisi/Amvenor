from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


def create_db_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        echo=settings.db_echo,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )


def get_db(request: Request) -> Iterator[Session]:
    session_factory: object = request.app.state.session_factory
    if not isinstance(session_factory, sessionmaker):
        raise RuntimeError("Database session factory is not initialized.")

    session: object = session_factory()
    if not isinstance(session, Session):
        raise RuntimeError("Database session factory did not return a Session.")

    with session:
        yield session
