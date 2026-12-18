import json
import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis_state import ERROR_MESSAGES, AnalysisState, transition
from app.callback_schemas import (
    CallbackIdentity,
    CompletedCallback,
    callback_adapter,
    verify_callback,
)
from app.config import Settings
from app.db import get_session
from app.models import Analysis
from app.report_evidence import validate_report
from app.report_renderer import render_report

router = APIRouter(prefix="/internal/n8n", tags=["internal"])
logger = logging.getLogger(__name__)
MAX_CALLBACK_BYTES = 2 * 1024 * 1024


def reject_nonfinite(value: str) -> None:
    raise ValueError("Non-finite JSON numbers are not supported")


@router.post("/callback/{analysis_id}")
async def receive_callback(
    analysis_id: UUID, request: Request, session: Annotated[AsyncSession, Depends(get_session)]
) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    if settings.n8n_callback_secret is None:
        raise HTTPException(status_code=503, detail="Callback authentication is not configured")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_CALLBACK_BYTES:
            raise HTTPException(status_code=413, detail="Callback is too large")
    raw = bytes(body)
    if not verify_callback(
        raw, request.headers.get("X-N8N-Signature"), settings.n8n_callback_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid callback signature")
    try:
        payload = json.loads(raw, parse_constant=reject_nonfinite)
        identity = CallbackIdentity.model_validate(payload)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(status_code=400, detail="Invalid callback identity or JSON") from None
    if identity.analysis_id != analysis_id:
        raise HTTPException(status_code=409, detail="Callback analysis ID does not match")

    # Internal HMAC authorization permits lookup by ID; use its stored owner for updates.
    record = await session.get(Analysis, analysis_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if record.status in ("completed", "failed"):
        logger.info("analysis_callback_ignored", extra={"analysis_id": str(analysis_id)})
        return {"status": "ignored"}
    if record.status != "running":
        raise HTTPException(status_code=409, detail="Analysis is not running")

    invalid = False
    changes: dict[str, Any]
    try:
        result = callback_adapter.validate_python(payload)
    except ValidationError:
        invalid = True
        target = AnalysisState.FAILED
        changes = {
            "error_code": "invalid_callback",
            "error_message": ERROR_MESSAGES["invalid_callback"],
        }
    else:
        changes = {"n8n_execution_id": result.n8n_execution_id}
        if isinstance(result, CompletedCallback):
            try:
                report = validate_report(result.report_json, result.sources, record.input)
                rendered = render_report(report)
            except (ValueError, KeyError):
                invalid = True
                target = AnalysisState.FAILED
                changes.update(
                    error_code="invalid_report", error_message=ERROR_MESSAGES["invalid_report"]
                )
            else:
                target = AnalysisState.COMPLETED
                changes.update(
                    report_json=report.model_dump(mode="json"),
                    report_markdown=rendered.markdown,
                    report_html=rendered.html,
                    sources=[source.model_dump(mode="json") for source in result.sources],
                )
        else:
            target = AnalysisState.FAILED
            changes.update(
                error_code=result.error_code, error_message=ERROR_MESSAGES[result.error_code]
            )
    changed = await transition(
        session, analysis_id, record.customer_id, AnalysisState.RUNNING, target, **changes
    )
    await session.commit()
    if not changed:
        logger.info("analysis_callback_ignored", extra={"analysis_id": str(analysis_id)})
        return {"status": "ignored"}
    logger.info(
        "analysis_callback_applied",
        extra={"analysis_id": str(analysis_id), "error_code": changes.get("error_code")},
    )
    if invalid:
        raise HTTPException(status_code=422, detail="Invalid callback result")
    return {"status": "accepted"}
