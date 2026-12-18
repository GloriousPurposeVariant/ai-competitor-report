import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analysis_state import ERROR_MESSAGES, AnalysisState, transition
from app.config import Settings
from app.delivery_reaper import reap_deliveries
from app.models import Analysis

logger = logging.getLogger(__name__)


async def reap_once(
    factory: async_sessionmaker[AsyncSession], settings: Settings, *, now: datetime | None = None
) -> int:
    now = now or datetime.now(UTC)
    expired_running = and_(
        Analysis.status == "running",
        func.coalesce(Analysis.started_at, Analysis.created_at)
        < now - timedelta(minutes=settings.analysis_timeout_minutes),
    )
    expired_queued = and_(
        Analysis.status == "queued",
        Analysis.created_at < now - timedelta(minutes=settings.queued_timeout_minutes),
    )
    count = 0
    expired_ids = []
    async with factory.begin() as session:
        records = await session.scalars(
            select(Analysis)
            .where(or_(expired_running, expired_queued))
            .order_by(Analysis.created_at, Analysis.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        for record in records:
            source = AnalysisState(record.status)
            code = "n8n_timeout" if source == AnalysisState.RUNNING else "dispatch_timeout"
            changed = await transition(
                session,
                record.id,
                record.customer_id,
                source,
                AnalysisState.FAILED,
                error_code=code,
                error_message=ERROR_MESSAGES[code],
            )
            count += changed
            if changed:
                expired_ids.append((record.id, code))
    for identifier, code in expired_ids:
        logger.warning(
            "analysis_expired", extra={"analysis_id": str(identifier), "error_code": code}
        )
    return count


async def reap_forever(factory: async_sessionmaker[AsyncSession], settings: Settings) -> None:
    while True:
        try:
            await reap_once(factory, settings)
        except (SQLAlchemyError, OSError):
            logger.error("analysis_reaper_storage_error")
        try:
            await reap_deliveries(factory, settings)
        except (SQLAlchemyError, OSError):
            logger.error("delivery_reaper_storage_error")
        await asyncio.sleep(settings.reaper_interval_seconds)
