import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.models import Analysis
from app.reaper import reap_forever, reap_once


async def test_reaper_fails_only_stale_work_and_preserves_completed_reports(
    queued_analysis, workflow_settings
):
    factory, queued_id, owner = queued_analysis
    now = datetime.now(UTC)
    old = now - timedelta(minutes=20)
    async with factory.begin() as session:
        (await session.get(Analysis, queued_id)).created_at = old
        records = [
            Analysis(
                customer_id=owner,
                input={},
                recipient_email="r@example.com",
                status=status,
                created_at=created,
                started_at=started,
                report_json=report,
            )
            for status, created, started, report in [
                ("running", old, old, None),
                ("running", old, None, None),
                ("running", old, now, None),
                ("queued", now, None, None),
                ("completed", old, old, {"summary": "keep"}),
                ("failed", old, old, None),
            ]
        ]
        session.add_all(records)
    assert await reap_once(factory, workflow_settings, now=now) == 3
    async with factory() as session:
        queued = await session.get(Analysis, queued_id)
        assert queued.error_code == "dispatch_timeout" and queued.finished_at
        for index, expected in enumerate(
            ["failed", "failed", "running", "queued", "completed", "failed"]
        ):
            record = await session.get(Analysis, records[index].id)
            assert record.status == expected
            if index < 2:
                assert record.error_code == "n8n_timeout" and record.finished_at
            if index == 4:
                assert record.report_json == {"summary": "keep"}
    assert await reap_once(factory, workflow_settings, now=now) == 0


async def test_concurrent_reapers_claim_stale_rows_once(queued_analysis, workflow_settings):
    factory, analysis_id, _ = queued_analysis
    async with factory.begin() as session:
        (await session.get(Analysis, analysis_id)).created_at = datetime.now(UTC) - timedelta(
            minutes=20
        )
    counts = await asyncio.gather(*[reap_once(factory, workflow_settings) for _ in range(2)])
    assert sum(counts) == 1


async def test_reaper_skips_rows_locked_by_another_transaction(queued_analysis, workflow_settings):
    factory, analysis_id, _ = queued_analysis
    async with factory.begin() as session:
        (await session.get(Analysis, analysis_id)).created_at = datetime.now(UTC) - timedelta(
            minutes=20
        )
    async with factory.begin() as session:
        await session.scalar(select(Analysis).where(Analysis.id == analysis_id).with_for_update())
        assert await reap_once(factory, workflow_settings) == 0
    assert await reap_once(factory, workflow_settings) == 1


async def test_reaper_logs_storage_failure_and_remains_cancellable(
    workflow_settings, monkeypatch, caplog
):
    reap = AsyncMock(side_effect=SQLAlchemyError("private database details"))
    monkeypatch.setattr("app.reaper.reap_once", reap)
    deliveries = AsyncMock(side_effect=SQLAlchemyError("private delivery database details"))
    monkeypatch.setattr("app.reaper.reap_deliveries", deliveries)
    monkeypatch.setattr("app.reaper.asyncio.sleep", AsyncMock(side_effect=asyncio.CancelledError))
    with pytest.raises(asyncio.CancelledError):
        await reap_forever(None, workflow_settings)
    deliveries.assert_awaited_once()
    assert "analysis_reaper_storage_error" in caplog.text
    assert "private database details" not in caplog.text
