import asyncio
import secrets

from fastapi import Request
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.db import create_engine, database_url, get_session
from app.main import app, lifespan


def test_database_url_handles_special_characters_without_exposing_password() -> None:
    password = secrets.token_urlsafe(24) + "@:/%?#"
    url = database_url(Settings(db_password=SecretStr(password)))
    assert url.password == password
    assert password not in repr(url)
    assert password not in str(url)
    assert database_url(Settings(db_password=None)).password is None


async def test_request_session_rolls_back_uncommitted_work(database_settings: Settings) -> None:
    engine = create_engine(database_settings)
    app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    request = Request({"type": "http", "app": app})
    try:
        async for session in get_session(request):
            await session.execute(text("SELECT 1"))
            assert session.in_transaction()
        assert not session.in_transaction()
    finally:
        await engine.dispose()


async def test_api_lifespan_initializes_and_disposes_the_engine() -> None:
    # Creating an engine does not open a database connection: health stays public.
    async with lifespan(app):
        assert isinstance(app.state.settings, Settings)
        assert app.state.session_factory.kw["expire_on_commit"] is False


async def test_api_lifespan_stops_the_enabled_reaper(monkeypatch) -> None:
    started, stopped = asyncio.Event(), asyncio.Event()

    async def reaper(factory, settings):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setenv("REAPER_ENABLED", "true")
    monkeypatch.setattr("app.main.reap_forever", reaper)
    async with lifespan(app):
        await asyncio.wait_for(started.wait(), timeout=1)
    assert stopped.is_set()
