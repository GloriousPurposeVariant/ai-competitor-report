from enum import StrEnum
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.gmail_errors import ERROR_MESSAGES
from app.models import EmailDelivery


class DeliveryState(StrEnum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"


TRANSITIONS = {
    DeliveryState.QUEUED: {DeliveryState.SENDING, DeliveryState.FAILED},
    DeliveryState.SENDING: {DeliveryState.SENT, DeliveryState.FAILED},
}


async def transition_delivery(
    session: AsyncSession,
    delivery_id: UUID,
    customer_id: UUID,
    source: DeliveryState,
    target: DeliveryState,
    *,
    error_code: str | None = None,
    message_id: str | None = None,
) -> bool:
    if target not in TRANSITIONS.get(source, set()):
        raise ValueError("Illegal delivery status transition")
    if (target == DeliveryState.FAILED and error_code not in ERROR_MESSAGES) or (
        target != DeliveryState.FAILED and error_code is not None
    ):
        raise ValueError("Only failed deliveries require a known error")
    if (target == DeliveryState.SENT and not message_id) or (
        target != DeliveryState.SENT and message_id is not None
    ):
        raise ValueError("Only sent deliveries require a provider message ID")
    changes = {}
    if target == DeliveryState.SENDING:
        changes["started_at"] = func.now()
    else:
        changes["finished_at"] = func.now()
    if target == DeliveryState.SENT:
        changes["sent_at"] = func.now()
    result = await session.execute(
        update(EmailDelivery)
        .where(
            EmailDelivery.id == delivery_id,
            EmailDelivery.customer_id == customer_id,
            EmailDelivery.status == source,
        )
        .values(
            status=target,
            error_code=error_code,
            error_message=ERROR_MESSAGES[error_code] if error_code else None,
            provider_message_id=message_id,
            **changes,
        )
        .returning(EmailDelivery.id)
    )
    return result.scalar_one_or_none() is not None
