from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Analysis


class AnalysisState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


TRANSITIONS = {
    AnalysisState.QUEUED: {AnalysisState.RUNNING, AnalysisState.FAILED},
    AnalysisState.RUNNING: {AnalysisState.COMPLETED, AnalysisState.FAILED},
}
ERROR_MESSAGES = {
    "n8n_unreachable": "Could not reach n8n or receive its acknowledgement.",
    "n8n_rejected": "n8n rejected the request. Check the webhook configuration.",
    "n8n_not_configured": "n8n integration secrets are not configured.",
    "n8n_timeout": "n8n did not return a result before the analysis deadline.",
    "dispatch_timeout": "Analysis dispatch did not start before its deadline.",
    "invalid_callback": "n8n returned a result that does not match the callback schema.",
    "llm_error": "The inference provider could not complete the analysis.",
    "research_failed": "The workflow could not gather the required public information.",
    "n8n_failed": "The n8n workflow failed before producing a report.",
    "invalid_report": "The generated report did not pass validation.",
}
RESULT_FIELDS = {
    "error_code",
    "error_message",
    "n8n_execution_id",
    "report_json",
    "report_markdown",
    "report_html",
    "sources",
}


async def transition(
    session: AsyncSession,
    analysis_id: UUID,
    customer_id: UUID,
    source: AnalysisState,
    target: AnalysisState,
    **changes: Any,
) -> bool:
    """Compare and update in one SQL statement; the caller owns the transaction."""
    if target not in TRANSITIONS.get(source, set()):
        raise ValueError("Illegal analysis status transition")
    if changes.keys() - RESULT_FIELDS:
        raise ValueError("Only result fields can change during a status transition")
    if target == AnalysisState.RUNNING:
        changes["started_at"] = func.now()
    else:
        changes["finished_at"] = func.now()
    result = await session.execute(
        update(Analysis)
        .where(
            Analysis.id == analysis_id,
            Analysis.customer_id == customer_id,
            Analysis.status == source,
        )
        .values(status=target, **changes)
        .returning(Analysis.id)
    )
    return result.scalar_one_or_none() is not None
