import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.analyses import router as analyses_router
from app.api_errors import install_error_handlers
from app.callbacks import router as callbacks_router
from app.config import Settings
from app.connections import router as connections_router
from app.db import create_engine
from app.deliveries import router as deliveries_router
from app.identity import router as identity_router
from app.reaper import reap_forever


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_engine(settings)
    application.state.settings = settings
    application.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    reaper = (
        asyncio.create_task(reap_forever(application.state.session_factory, settings))
        if settings.reaper_enabled
        else None
    )
    try:
        yield
    finally:
        if reaper is not None:
            reaper.cancel()
            with suppress(asyncio.CancelledError):
                await reaper
        await engine.dispose()


app = FastAPI(title="Competitive Analysis API", version="0.1.0", lifespan=lifespan)
install_error_handlers(app)
app.include_router(identity_router)
app.include_router(analyses_router)
app.include_router(callbacks_router)
app.include_router(connections_router)
app.include_router(deliveries_router)


@app.get("/healthz", tags=["health"])
async def healthz() -> dict[str, str]:
    """Report process liveness, independent of external services."""
    return {"status": "ok"}
