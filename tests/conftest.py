"""Shared pytest fixtures.

Integration tests run against the project's MySQL 8 test schema
(``saish_test`` on 127.0.0.1:3307). Start it first if it isn't running:

    powershell -ExecutionPolicy Bypass -File scripts/mysql_dev.ps1 start

The schema is recreated from the models at the start of a test session and
emptied before every test, so the dev database (``saish``) is never touched.
"""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.brain import Brain
from app.config import Settings
from app.main import create_app
from app.models import Base
from app.scheduler import Scheduler
from app.services.users import get_or_create_user
from helpers import FakeNotifier, walk_plan

TEST_DB_URL = (
    "mysql+aiomysql://saish:saish_dev_password@127.0.0.1:3307/saish_test?charset=utf8mb4"
)


@pytest.fixture(scope="session")
def settings(tmp_path_factory) -> Settings:
    """Demo-mode settings: no LLM, no WhatsApp, no scheduler, temp data dir."""
    tmp = tmp_path_factory.mktemp("saish-test-data")
    s = Settings(
        _env_file=None,
        data_dir=str(tmp),
        database_url=TEST_DB_URL,
        enable_llm=False,
        tts_enabled=False,
        scheduler_enabled=False,
        whatsapp_app_secret="test-app-secret",
        whatsapp_verify_token="test-verify-token",
        whatsapp_token="",
        whatsapp_phone_number_id="",
        llm_api_key="",
        dashboard_wa_id="919999999999",
        dashboard_token="",
    )
    s.ensure_dirs()
    return s


@pytest.fixture(scope="session")
async def engine(settings):
    eng = create_async_engine(TEST_DB_URL, future=True, pool_pre_ping=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest.fixture(autouse=True)
async def _clean_db(engine):
    """Every test starts with empty tables."""
    async with engine.begin() as conn:
        await conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(text(f"DELETE FROM `{table.name}`"))
        await conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    yield


@pytest.fixture(scope="session")
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture(scope="session")
async def app(settings, engine):
    """The real FastAPI app in demo mode (lifespan started, scheduler off)."""
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture(scope="session")
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture
async def db(session_factory):
    """A direct DB session for service-level tests (rolled back on teardown)."""
    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest.fixture
def user_factory(db):
    """Create an onboarded user in the test's ``db`` session."""

    async def _make(wa_id: str = "919999999999", name: str = "Tester", **overrides):
        user, _ = await get_or_create_user(db, wa_id, tz_name="Asia/Kolkata", name=name)
        user.onboarding_step = "done"
        for key, value in overrides.items():
            setattr(user, key, value)
        await db.flush()
        return user

    return _make


@pytest.fixture
def plan_walker(db):
    """``await plan_walker(user, day, wrong_kinds=(...))`` in the test's ``db`` session."""

    async def _walk(user, day: date, *, wrong_kinds: tuple[str, ...] = ()):
        return await walk_plan(db, user, day, wrong_kinds=wrong_kinds)

    return _walk


@pytest.fixture
def fake_notifier():
    return FakeNotifier()


@pytest.fixture
def scheduler(settings, session_factory, fake_notifier):
    """The real Scheduler writing to the test DB, but 'sending' into FakeNotifier."""
    return Scheduler(session_factory, settings, fake_notifier)


@pytest.fixture
def brain(settings):
    """Demo-mode Brain (no LLM, no speech)."""
    return Brain(settings)


@pytest.fixture
def make_brain(settings):
    """Factory for a Brain with a stub LLM or speech service (for live-mode branches)."""
    return lambda **kw: Brain(settings, kw.get("llm"), kw.get("speech"))
