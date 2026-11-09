import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.ai.client import StubAIClient
from app.db.models import AnalysisRun
from app.modules.analysis.leases import AnalysisLeases
from tests.api.test_analysis_duplicates import dispatch, run_data, setup_input, start


def expire(client, run_id):
    with client.app.state.session_factory() as session:
        session.get(AnalysisRun, UUID(str(run_id))).heartbeat_at = datetime.now(UTC) - timedelta(
            days=1
        )
        session.commit()


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_abandoned_claim_recovery_keeps_run_and_releases_terminal_reservation(client, operation):
    project, identifier = setup_input(client, operation)
    client.app.state.settings.analysis_max_attempts = 2
    run_id = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    leases = AnalysisLeases(client.app.state.session_factory)
    assert leases.claim(UUID(run_id)) == 1
    assert leases.claim(UUID(run_id)) is None
    assert leases.renew(UUID(run_id), 1)
    assert leases.recover() == 0
    expire(client, run_id)
    assert not leases.renew(UUID(run_id), 1)
    assert leases.recover() == 1
    assert leases.claim(UUID(run_id)) == 2
    assert not leases.renew(UUID(run_id), 1)
    leases.fail(UUID(run_id), 1, "OLD_ERROR", "Lost owner must not overwrite run")
    assert run_data(client, project, run_id)["status"] == "RUNNING"
    expire(client, run_id)
    assert leases.recover() == 1
    final = run_data(client, project, run_id)
    assert final["status"] == "FAILED" and final["attempt_count"] == 2
    assert final["error_code"] == "STALE_RUN_EXHAUSTED"
    assert leases.claim(UUID(run_id)) is None
    assert start(client, project, operation, identifier).status_code == 202
    assert run_data(client, project, run_id) == final


def test_backoff_exhausted_pending_and_missing_run_are_safe(client):
    project, feedback = setup_input(client, "feedback")
    run_id = UUID(start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"])
    leases = AnalysisLeases(client.app.state.session_factory)
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, run_id)
        row.next_attempt_at = datetime.now(UTC) + timedelta(days=1)
        session.commit()
    assert leases.claim(run_id) is None
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, run_id)
        row.attempt_count = row.max_attempts
        session.commit()
    leases.recover()
    assert run_data(client, project, run_id)["status"] == "FAILED"
    from uuid import uuid4

    leases.fail(uuid4(), 1, "MISSING", "Missing run")


def test_recovery_then_retry_commits_one_result_and_does_not_recover_completed(client):
    project, feedback = setup_input(client, "feedback")
    client.app.state.settings.analysis_max_attempts = 2
    run_id = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    leases = AnalysisLeases(client.app.state.session_factory)
    assert leases.claim(UUID(run_id)) == 1
    expire(client, run_id)
    leases.recover()
    dispatch(client, run_id)
    completed = run_data(client, project, run_id)
    assert completed["status"] == "COMPLETED" and completed["attempt_count"] == 2
    assert leases.recover() == 0
    leases.fail(UUID(run_id), 1, "STALE", "Must not clobber completion")
    assert run_data(client, project, run_id) == completed
    with client.app.state.session_factory() as session:
        assert len(list(session.scalars(select(AnalysisRun)))) == 1


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_failed_publication_fence_rolls_back_all_artifacts(client, operation):
    project, identifier = setup_input(client, operation)
    run_id = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    dispatcher = client.app.state.analysis_dispatcher
    original = dispatcher.leases.owned_update

    def expired(session, identifier, token, **values):
        return original(session, identifier, token + 1, **values)

    with patch.object(dispatcher.leases, "owned_update", side_effect=expired):
        dispatch(client, run_id)
    result = run_data(client, project, run_id)
    assert result["status"] == "RUNNING" and result["output_json"] is None
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 0
    expire(client, run_id)
    # max_attempts=1 in this fixture: expired ownership becomes terminal.
    assert dispatcher.leases.recover() == 1
    assert run_data(client, project, run_id)["status"] == "FAILED"


def test_heartbeat_loss_cancels_only_its_owner_after_transient_database_error(client):
    setup_input(client, "feedback")
    dispatcher = client.app.state.analysis_dispatcher
    owner = Mock()

    async def observe():
        lost = asyncio.Event()
        with (
            patch("app.modules.analysis.dispatcher.asyncio.sleep", return_value=None),
            patch.object(dispatcher.leases, "renew", side_effect=[SQLAlchemyError(), False]),
        ):
            await dispatcher._heartbeat(UUID(int=1), 1, owner, lost)
        assert lost.is_set()

    client.portal.call(observe)
    owner.cancel.assert_called_once_with()


def test_graceful_cancellation_rolls_back_and_schedules_retry(client):
    project, feedback = setup_input(client, "feedback")
    client.app.state.settings.analysis_max_attempts = 2
    run_id = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    dispatcher = client.app.state.analysis_dispatcher

    async def cancel_active_attempt():
        started = asyncio.Event()

        class WaitingAI(StubAIClient):
            async def analyze_feedback(self, context):
                started.set()
                await asyncio.Event().wait()

        dispatcher.ai_client = WaitingAI()
        task = asyncio.create_task(dispatcher.dispatch(UUID(run_id)))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    client.portal.call(cancel_active_attempt)
    result = run_data(client, project, run_id)
    assert result["status"] == "PENDING" and result["error_code"] == "WORKER_STOPPED"
    assert result["next_attempt_at"] is not None
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 0
    dispatcher.ai_client = StubAIClient()
    with client.app.state.session_factory() as session:
        session.get(AnalysisRun, UUID(run_id)).next_attempt_at = None
        session.commit()
    dispatch(client, run_id)
    assert run_data(client, project, run_id)["status"] == "COMPLETED"
