"""Async SQLAlchemy engine / session helpers.

Production database is MySQL 8 (``mysql+aiomysql://…``). SQLite
(``sqlite+aiosqlite:///…``) is still supported for lightweight local tests.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import PROJECT_ROOT, Settings
from app.models import Base

SessionFactory = async_sessionmaker[AsyncSession]


def _resolve_url(url: str) -> str:
    """Make relative SQLite paths resolve against the project root, not CWD."""
    prefix = "sqlite+aiosqlite:///./"
    if url.startswith(prefix):
        rel = url[len(prefix):]
        abs_path = (PROJECT_ROOT / rel).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{abs_path.as_posix()}"
    if url.startswith("sqlite+aiosqlite:///"):
        raw = url[len("sqlite+aiosqlite:///"):]
        if raw and raw != ":memory:":
            Path(raw).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    return url


def make_engine(settings: Settings) -> AsyncEngine:
    settings.data_path.mkdir(parents=True, exist_ok=True)
    settings.ensure_dirs()
    url = _resolve_url(settings.database_url)
    if url.startswith("sqlite"):
        return create_async_engine(url, future=True)
    # MySQL: verify connections before handing them out and recycle stale ones,
    # since MySQL's wait_timeout closes idle connections server-side.
    return create_async_engine(
        url,
        future=True,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=10,
        max_overflow=20,
    )


def make_session_factory(engine: AsyncEngine) -> SessionFactory:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def session_scope(factory: SessionFactory) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        yield session
