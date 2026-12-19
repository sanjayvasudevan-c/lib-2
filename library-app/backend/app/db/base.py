"""SQLAlchemy 2 database engine, session management, and FastAPI dependency."""
from __future__ import annotations

import os
from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_DATABASE_URL = "postgresql+psycopg://library:library_dev_password@127.0.0.1:5433/library_nav"


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Ensure SQLAlchemy uses psycopg v3 driver for postgres:// or postgresql:// URLs."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url.split("://", 1)[0]:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_database_url(explicit: str | None = None) -> str:
    return normalize_database_url(explicit or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)


@lru_cache(maxsize=8)
def _engine_for_url(url: str) -> Engine:
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def get_engine(url: str | None = None) -> Engine:
    return _engine_for_url(get_database_url(url))


def get_session_factory(url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), autoflush=False, autocommit=False, expire_on_commit=False)


def reset_engine() -> None:
    for eng in list(_engine_for_url.cache_info().hits and [] or []):  # noqa: F841
        pass
    _engine_for_url.cache_clear()


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
