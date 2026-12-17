import asyncio

import httpx
import respx
from sqlalchemy.exc import SQLAlchemyError

from app.analysis_jobs import dispatch_analysis
from app.analysis_state import AnalysisState as State
from app.analysis_state import transition
from app.models import Analysis


@respx.mock
async def test_dispatch_commits_running_before_webhook_and_only_runs_once(
    queued_analysis, workflow_settings
):
    factory, analysis_id, owner = queued_analysis

    async def acknowledge(request):
        async with factory() as session:
            assert (await session.get(Analysis, analysis_id)).status == "running"
        return httpx.Response(202)

    route = respx.post(str(workflow_settings.n8n_webhook_url)).mock(side_effect=acknowledge)
    await asyncio.gather(
        *[dispatch_analysis(factory, workflow_settings, analysis_id, owner) for _ in range(2)]
    )
    assert route.call_count == 1


@respx.mock
async def test_unreachable_n8n_marks_failure_without_exposing_upstream_text(
    queued_analysis, workflow_settings
):
    factory, analysis_id, owner = queued_analysis
    respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=httpx.ConnectError("private detail")
    )
    await dispatch_analysis(factory, workflow_settings, analysis_id, owner)
    async with factory() as session:
        record = await session.get(Analysis, analysis_id)
        assert record.status == "failed"
        assert record.error_code == "n8n_unreachable"
        assert "private detail" not in record.error_message


@respx.mock
async def test_fast_callback_wins_over_late_dispatch_failure(queued_analysis, workflow_settings):
    factory, analysis_id, owner = queued_analysis

    async def complete_before_acknowledgement(request):
        async with factory.begin() as session:
            await transition(session, analysis_id, owner, State.RUNNING, State.COMPLETED)
        raise httpx.ReadTimeout("late acknowledgement failure")

    respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=complete_before_acknowledgement
    )
    await dispatch_analysis(factory, workflow_settings, analysis_id, owner)
    async with factory() as session:
        assert (await session.get(Analysis, analysis_id)).status == "completed"


@respx.mock
async def test_unexpected_dispatch_error_is_safely_recorded(queued_analysis, workflow_settings):
    factory, analysis_id, owner = queued_analysis
    respx.post(str(workflow_settings.n8n_webhook_url)).mock(
        side_effect=ValueError("private detail")
    )
    await dispatch_analysis(factory, workflow_settings, analysis_id, owner)
    async with factory() as session:
        assert (await session.get(Analysis, analysis_id)).error_code == "n8n_failed"


async def test_storage_failure_is_logged_without_exception_details(workflow_settings, caplog):
    from unittest.mock import Mock
    from uuid import uuid4

    factory = Mock()
    factory.begin.side_effect = SQLAlchemyError("private detail")
    await dispatch_analysis(factory, workflow_settings, uuid4(), uuid4())
    assert "analysis_dispatch_storage_error" in caplog.text
    assert "private detail" not in caplog.text
