import secrets
from uuid import uuid4

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.models import Analysis, Customer, EmailConnection, EmailDelivery


async def test_analysis_and_delivery_have_independent_states(model_engine: AsyncEngine) -> None:
    async with async_sessionmaker(model_engine, expire_on_commit=False)() as session:
        owner = Customer(name="Customer A", api_key_hash=secrets.token_hex(32))
        session.add(owner)
        await session.flush()
        analysis = Analysis(
            customer_id=owner.id,
            input={"company": "A"},
            recipient_email="recipient@example.test",
            status="completed",
        )
        connection = EmailConnection(
            customer_id=owner.id,
            sender_email="sender@example.test",
            encrypted_refresh_token=secrets.token_urlsafe(32),
        )
        session.add_all([analysis, connection])
        await session.flush()
        session.add(
            EmailDelivery(
                customer_id=owner.id,
                analysis_id=analysis.id,
                connection_id=connection.id,
                sender_email=connection.sender_email,
                recipient_email=analysis.recipient_email,
                status="failed",
                error_code="email_auth_failed",
            )
        )
        await session.commit()
        assert analysis.status == "completed"
        assert analysis.input == {"company": "A"}
        assert analysis.created_at.tzinfo is not None
        assert (await session.scalars(select(EmailDelivery))).one().status == "failed"


@pytest.mark.parametrize(
    "violation", ["owner", "connection", "recipient", "sender", "status", "sent"]
)
async def test_delivery_constraints_reject_invalid_links(
    model_engine: AsyncEngine, violation: str
) -> None:
    owner, other, analysis, connection, other_connection = [uuid4() for _ in range(5)]
    async with model_engine.begin() as db:
        for customer_id in [owner, other]:
            await db.execute(
                insert(Customer).values(
                    id=customer_id,
                    name="Customer",
                    api_key_hash=secrets.token_hex(32),
                )
            )
        await db.execute(
            insert(Analysis).values(
                id=analysis,
                customer_id=owner,
                input={},
                recipient_email="recipient@example.test",
            )
        )
        for customer_id, connection_id in [(owner, connection), (other, other_connection)]:
            await db.execute(
                insert(EmailConnection).values(
                    id=connection_id,
                    customer_id=customer_id,
                    sender_email="sender@example.test",
                    encrypted_refresh_token=secrets.token_urlsafe(32),
                )
            )
    values = dict(
        analysis_id=analysis,
        customer_id=other if violation == "owner" else owner,
        connection_id=other_connection if violation == "connection" else connection,
        recipient_email="override@example.test"
        if violation == "recipient"
        else "recipient@example.test",
        sender_email="RECIPIENT@example.test" if violation == "sender" else "sender@example.test",
        status={"status": "invalid", "sent": "sent"}.get(violation, "queued"),
    )
    with pytest.raises(IntegrityError):
        async with model_engine.begin() as db:
            await db.execute(insert(EmailDelivery).values(**values))
