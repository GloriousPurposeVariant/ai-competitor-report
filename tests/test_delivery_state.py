import asyncio
import secrets
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.delivery_state import DeliveryState as State
from app.delivery_state import transition_delivery
from app.models import Analysis, EmailConnection, EmailDelivery


async def add_delivery(factory, analysis_id, owner):
    async with factory.begin() as session:
        analysis = await session.get(Analysis, analysis_id)
        connection = EmailConnection(
            customer_id=owner,
            sender_email="sender@example.com",
            encrypted_refresh_token=secrets.token_urlsafe(32),
        )
        session.add(connection)
        await session.flush()
        delivery = EmailDelivery(
            customer_id=owner,
            analysis_id=analysis_id,
            connection_id=connection.id,
            sender_email=connection.sender_email,
            recipient_email=analysis.recipient_email,
        )
        session.add(delivery)
        await session.flush()
        return delivery.id


async def test_delivery_claim_is_atomic_and_owner_scoped(queued_analysis):
    factory, analysis_id, owner = queued_analysis
    delivery_id = await add_delivery(factory, analysis_id, owner)

    async def claim(customer_id):
        async with factory.begin() as session:
            return await transition_delivery(
                session, delivery_id, customer_id, State.QUEUED, State.SENDING
            )

    assert not await claim(uuid4())
    assert sorted(await asyncio.gather(claim(owner), claim(owner))) == [False, True]
    async with factory.begin() as session:
        assert await transition_delivery(
            session, delivery_id, owner, State.SENDING, State.SENT, message_id="abc123"
        )
        assert not await transition_delivery(
            session, delivery_id, owner, State.SENDING, State.FAILED, error_code="email_auth_failed"
        )
    async with factory() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        assert delivery.status == "sent"
        assert delivery.started_at and delivery.finished_at and delivery.sent_at
        assert delivery.provider_message_id == "abc123"
        assert (await session.scalar(select(Analysis.status))) == "queued"


@pytest.mark.parametrize(
    ("source", "target", "extra"),
    [
        (State.QUEUED, State.SENT, {"message_id": "abc"}),
        (State.SENT, State.SENDING, {}),
        (State.FAILED, State.SENDING, {}),
        (State.SENDING, State.SENT, {}),
        (State.SENDING, State.FAILED, {}),
        (State.SENDING, State.FAILED, {"error_code": "unsafe"}),
        (State.QUEUED, State.SENDING, {"message_id": "abc"}),
        (State.QUEUED, State.SENDING, {"error_code": "unsafe"}),
    ],
)
async def test_invalid_delivery_transitions(source, target, extra):
    with pytest.raises(ValueError):
        await transition_delivery(None, uuid4(), uuid4(), source, target, **extra)
