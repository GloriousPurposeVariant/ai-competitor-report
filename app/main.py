from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.db import create_engine
from app.identity import router as identity_router


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_engine(settings)
    application.state.settings = settings
    application.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Competitive Analysis API", version="0.1.0", lifespan=lifespan)
app.include_router(identity_router)


@app.get("/healthz", tags=["health"])
async def healthz() -> dict[str, str]:
    """Report process liveness, independent of external services."""
    return {"status": "ok"}
