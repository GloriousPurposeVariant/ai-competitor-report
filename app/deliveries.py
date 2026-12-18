import logging
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import select

from app.analyses import OwnedAnalysis, Owner, Session
from app.connections import PRIVATE_HEADERS, email_http_error
from app.delivery_jobs import send_delivery
from app.delivery_schemas import DeliveryAccepted, DeliveryDetail, DeliveryRequest
from app.email_errors import EmailError
from app.email_providers import provider_for
from app.models import Analysis, EmailConnection, EmailDelivery

router = APIRouter(prefix="/analyses", tags=["deliveries"])
logger = logging.getLogger(__name__)


@router.post("/{analysis_id}/deliveries", status_code=202)
async def create_delivery(
    analysis_id: UUID,
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    customer: Owner,
    session: Session,
    body: DeliveryRequest | None = None,
) -> DeliveryAccepted:
    response.headers.update(PRIVATE_HEADERS)
    # Serialize creation per analysis; the partial unique index is a second guard.
    analysis = await session.scalar(
        select(Analysis)
        .where(Analysis.id == analysis_id, Analysis.customer_id == customer.id)
        .with_for_update()
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    try:
        if (
            analysis.status != "completed"
            or not analysis.report_html
            or not analysis.report_markdown
        ):
            raise EmailError("email_report_not_ready")
        previous = list(
            await session.scalars(
                select(EmailDelivery).where(
                    EmailDelivery.analysis_id == analysis.id,
                    EmailDelivery.customer_id == customer.id,
                )
            )
        )
        if any(record.status in {"queued", "sending"} for record in previous):
            raise EmailError("delivery_in_progress")
        if any(record.status == "sent" for record in previous):
            raise EmailError("delivery_already_sent")
        if any(record.error_code == "email_delivery_unknown" for record in previous):
            raise EmailError("delivery_outcome_unknown")
        connection = await session.scalar(
            select(EmailConnection).where(
                EmailConnection.customer_id == customer.id,
                EmailConnection.status == "active",
                EmailConnection.provider_identity.is_not(None),
            )
        )
        if connection is None:
            raise EmailError("email_connection_required")
        provider_for(connection.provider, request.app.state.settings)
        if connection.sender_email.casefold() == analysis.recipient_email.casefold():
            raise EmailError("email_same_recipient")
    except EmailError as error:
        raise email_http_error(error, 409) from None
    delivery = EmailDelivery(
        analysis_id=analysis.id,
        customer_id=customer.id,
        connection_id=connection.id,
        sender_email=connection.sender_email,
        recipient_email=analysis.recipient_email,
    )
    session.add(delivery)
    await session.commit()
    logger.info(
        "delivery_created",
        extra={"analysis_id": str(analysis.id), "delivery_id": str(delivery.id)},
    )
    tasks.add_task(
        send_delivery,
        request.app.state.session_factory,
        request.app.state.settings,
        delivery.id,
        customer.id,
    )
    return DeliveryAccepted(delivery_id=delivery.id)


@router.get("/{analysis_id}/deliveries")
async def list_deliveries(
    record: OwnedAnalysis, session: Session, response: Response
) -> list[DeliveryDetail]:
    response.headers.update(PRIVATE_HEADERS)
    deliveries = await session.scalars(
        select(EmailDelivery)
        .where(
            EmailDelivery.analysis_id == record.id, EmailDelivery.customer_id == record.customer_id
        )
        .order_by(EmailDelivery.created_at.desc(), EmailDelivery.id.desc())
    )
    return [DeliveryDetail.model_validate(delivery) for delivery in deliveries]
