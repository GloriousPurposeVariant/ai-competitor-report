import logging
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis_jobs import dispatch_analysis
from app.analysis_schemas import AnalysisAccepted, AnalysisDetail, AnalysisInput
from app.auth import authenticate_customer
from app.db import get_session
from app.models import Analysis, Customer, EmailDelivery

router = APIRouter(prefix="/analyses", tags=["analyses"])
logger = logging.getLogger(__name__)
Owner = Annotated[Customer, Depends(authenticate_customer)]
Session = Annotated[AsyncSession, Depends(get_session)]


@router.post("", status_code=202)
async def create_analysis(
    body: AnalysisInput, request: Request, tasks: BackgroundTasks, customer: Owner, session: Session
) -> AnalysisAccepted:
    record = Analysis(
        customer_id=customer.id,
        input=body.model_dump(mode="json", exclude={"recipient_email"}),
        recipient_email=str(body.recipient_email),
    )
    session.add(record)
    await session.commit()
    logger.info("analysis_created", extra={"analysis_id": str(record.id)})
    tasks.add_task(
        dispatch_analysis,
        request.app.state.session_factory,
        request.app.state.settings,
        record.id,
        customer.id,
    )
    return AnalysisAccepted(analysis_id=record.id)


async def owned_analysis(analysis_id: UUID, customer: Owner, session: Session) -> Analysis:
    record = await session.scalar(
        select(Analysis).where(Analysis.id == analysis_id, Analysis.customer_id == customer.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return record


OwnedAnalysis = Annotated[Analysis, Depends(owned_analysis)]


@router.get("/{analysis_id}")
async def analysis_detail(record: OwnedAnalysis, session: Session) -> AnalysisDetail:
    delivery_status = await session.scalar(
        select(EmailDelivery.status)
        .where(
            EmailDelivery.analysis_id == record.id,
            EmailDelivery.customer_id == record.customer_id,
        )
        .order_by(EmailDelivery.created_at.desc(), EmailDelivery.id.desc())
        .limit(1)
    )
    return AnalysisDetail(
        analysis_id=record.id,
        status=record.status,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        error_code=record.error_code,
        error_message=record.error_message,
        delivery_status=delivery_status or "not_requested",
        report_json=record.report_json if record.status == "completed" else None,
        report_markdown=record.report_markdown if record.status == "completed" else None,
    )


@router.get("/{analysis_id}/report")
async def analysis_report(
    record: OwnedAnalysis, format: Literal["json", "markdown", "html"] = "json"
) -> Response:
    if record.status != "completed":
        raise HTTPException(status_code=409, detail="Report is not ready")
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if format == "json" and record.report_json is not None:
        return JSONResponse(record.report_json, headers=headers)
    if format == "markdown" and record.report_markdown is not None:
        return Response(record.report_markdown, media_type="text/markdown", headers=headers)
    if format == "html" and record.report_html is not None:
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return HTMLResponse(record.report_html, headers=headers)
    raise HTTPException(status_code=409, detail="Report format is unavailable")
