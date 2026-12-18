from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.delivery_state import DeliveryState as State
from app.delivery_state import transition_delivery
from app.models import EmailDelivery
from app.models.customer import GmailOAuthState


async def reap_deliveries(
    factory: async_sessionmaker[AsyncSession], settings: Settings, *, now: datetime | None = None
) -> int:
    now = now or datetime.now(UTC)
    expired = or_(
        and_(
            EmailDelivery.status == "queued",
            EmailDelivery.created_at < now - timedelta(minutes=settings.queued_timeout_minutes),
        ),
        and_(
            EmailDelivery.status == "sending",
            func.coalesce(EmailDelivery.started_at, EmailDelivery.created_at)
            < now - timedelta(minutes=settings.delivery_timeout_minutes),
        ),
    )
    count = 0
    async with factory.begin() as session:
        records = await session.scalars(
            select(EmailDelivery)
            .where(expired)
            .order_by(EmailDelivery.created_at, EmailDelivery.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        for record in records:
            source = State(record.status)
            code = "email_dispatch_timeout" if source == State.QUEUED else "email_delivery_unknown"
            count += await transition_delivery(
                session, record.id, record.customer_id, source, State.FAILED, error_code=code
            )
        expired_states = (
            select(GmailOAuthState.id)
            .where(GmailOAuthState.expires_at <= now)
            .order_by(GmailOAuthState.expires_at)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        await session.execute(delete(GmailOAuthState).where(GmailOAuthState.id.in_(expired_states)))
    return count
