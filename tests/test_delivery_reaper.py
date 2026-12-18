from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import Settings
from app.delivery_reaper import reap_deliveries
from app.models import Analysis, EmailDelivery
from app.models.customer import GmailOAuthState
from tests.test_delivery_state import add_delivery


@pytest.mark.parametrize(
    ("status", "age", "expected"),
    [
        ("queued", 2, "email_dispatch_timeout"),
        ("sending", 6, "email_delivery_unknown"),
        ("queued", 0, None),
        ("sending", 2, None),
        ("sent", 30, None),
        ("failed", 30, None),
    ],
)
async def test_reaper_distinguishes_unsent_from_unknown(queued_analysis, status, age, expected):
    factory, analysis_id, owner = queued_analysis
    delivery_id = await add_delivery(factory, analysis_id, owner)
    now = datetime.now(UTC)
    async with factory.begin() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        delivery.status = status
        delivery.created_at = delivery.started_at = now - timedelta(minutes=age)
        if status == "sent":
            delivery.sent_at = now
            delivery.provider_message_id = "abc123"
    assert await reap_deliveries(factory, Settings(_env_file=None), now=now) == int(
        expected is not None
    )
    assert await reap_deliveries(factory, Settings(_env_file=None), now=now) == 0
    async with factory() as session:
        delivery = await session.get(EmailDelivery, delivery_id)
        assert delivery.status == ("failed" if expected else status)
        assert delivery.error_code == expected
        if expected:
            assert delivery.finished_at is not None and delivery.provider_message_id is None
        assert (await session.scalar(select(Analysis.status))) == "queued"


async def test_reaper_removes_only_expired_pkce_attempts(queued_analysis):
    factory, _, owner = queued_analysis
    now = datetime.now(UTC)
    async with factory.begin() as session:
        for seconds in (-1, 60):
            session.add(
                GmailOAuthState(
                    customer_id=owner,
                    encrypted_code_verifier="expired-test-placeholder",
                    expires_at=now + timedelta(seconds=seconds),
                )
            )
    await reap_deliveries(factory, Settings(_env_file=None), now=now)
    async with factory() as session:
        records = list(await session.scalars(select(GmailOAuthState)))
        assert len(records) == 1 and records[0].expires_at > now
