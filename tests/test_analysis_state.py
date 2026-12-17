import asyncio
import secrets
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.analysis_state import AnalysisState as State
from app.analysis_state import transition
from app.models import Analysis, Customer


@pytest.fixture
async def queued_analysis(model_engine: AsyncEngine):
    factory = async_sessionmaker(model_engine, expire_on_commit=False)
    owner, analysis_id = uuid4(), uuid4()
    async with factory.begin() as session:
        session.add(Customer(id=owner, name="A", api_key_hash=secrets.token_hex(32)))
        await session.flush()
        session.add(
            Analysis(id=analysis_id, customer_id=owner, input={}, recipient_email="r@example.com")
        )
    return factory, analysis_id, owner


async def test_only_one_worker_claims_a_queued_analysis(queued_analysis) -> None:
    factory, analysis_id, owner = queued_analysis

    async def claim() -> bool:
        async with factory.begin() as session:
            return await transition(session, analysis_id, owner, State.QUEUED, State.RUNNING)

    assert sorted(await asyncio.gather(claim(), claim())) == [False, True]
    async with factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert record.started_at is not None
        assert record.finished_at is None


async def test_terminal_results_and_ownership_cannot_be_overwritten(queued_analysis) -> None:
    factory, analysis_id, owner = queued_analysis
    async with factory.begin() as session:
        assert not await transition(session, analysis_id, uuid4(), State.QUEUED, State.RUNNING)
        assert await transition(session, analysis_id, owner, State.QUEUED, State.RUNNING)
        assert await transition(
            session,
            analysis_id,
            owner,
            State.RUNNING,
            State.COMPLETED,
            report_json={"summary": "Accepted result"},
        )
    async with factory.begin() as session:
        assert not await transition(session, analysis_id, owner, State.RUNNING, State.FAILED)
        record = await session.get(Analysis, analysis_id)
        assert record.status == "completed"
        assert record.finished_at is not None
        assert record.report_json == {"summary": "Accepted result"}


@pytest.mark.parametrize(
    "source,target",
    [
        (State.QUEUED, State.COMPLETED),
        (State.COMPLETED, State.FAILED),
        (State.FAILED, State.RUNNING),
        (State.RUNNING, State.QUEUED),
    ],
)
async def test_illegal_transitions_are_rejected(queued_analysis, source, target) -> None:
    factory, analysis_id, owner = queued_analysis
    async with factory() as session:
        with pytest.raises(ValueError, match="Illegal"):
            await transition(session, analysis_id, owner, source, target)


async def test_transitions_cannot_change_ownership_or_input(queued_analysis) -> None:
    factory, analysis_id, owner = queued_analysis
    async with factory() as session:
        with pytest.raises(ValueError, match="Only result"):
            await transition(session, analysis_id, owner, State.QUEUED, State.RUNNING, input={})
