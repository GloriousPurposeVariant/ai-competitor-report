import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analysis_state import ERROR_MESSAGES, AnalysisState, transition
from app.config import Settings
from app.models import Analysis
from app.n8n_client import N8nError, trigger_analysis

logger = logging.getLogger(__name__)


async def dispatch_analysis(
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    analysis_id: UUID,
    customer_id: UUID,
) -> None:
    try:
        async with factory.begin() as session:
            if not await transition(
                session,
                analysis_id,
                customer_id,
                AnalysisState.QUEUED,
                AnalysisState.RUNNING,
            ):
                return
            record = (
                await session.scalars(
                    select(Analysis).where(
                        Analysis.id == analysis_id,
                        Analysis.customer_id == customer_id,
                    )
                )
            ).one()
            research = dict(record.input)
        # Commit running before HTTP dispatch, allowing an immediate callback.
        code: str
        try:
            await trigger_analysis(settings, analysis_id, research)
            logger.info("analysis_dispatched", extra={"analysis_id": str(analysis_id)})
            return
        except N8nError as exc:
            code = exc.code
        except Exception:
            code = "n8n_failed"
        async with factory.begin() as session:
            changed = await transition(
                session,
                analysis_id,
                customer_id,
                AnalysisState.RUNNING,
                AnalysisState.FAILED,
                error_code=code,
                error_message=ERROR_MESSAGES[code],
            )
        if changed:
            logger.warning(
                "analysis_dispatch_failed",
                extra={"analysis_id": str(analysis_id), "error_code": code},
            )
    except (SQLAlchemyError, OSError):
        # No exception text/SQL parameters in logs. The reaper handles lost dispatches.
        logger.error("analysis_dispatch_storage_error", extra={"analysis_id": str(analysis_id)})
