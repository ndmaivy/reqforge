"""Independent PostgreSQL owners, crash simulation, heartbeat and fenced publication."""

import asyncio
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier, Event
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from sqlalchemy import text

from app.ai.client import StubAIClient
from app.modules.analysis.dispatcher import AnalysisDispatcher
from app.modules.analysis.leases import AnalysisLeases
from app.modules.analysis.worker import AnalysisWorker
from tests.api.test_analysis_duplicates import dispatch, run_data, setup_input, start
from tests.api.test_analysis_leases import expire
from tests.api.test_validation_correctness import PausedValidationAI
from tests.api.test_validation_evidence import _create_feedback, _create_project
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


def _pending(client, operation="feedback"):
    _target(client)
    project, identifier = setup_input(client, operation)
    client.app.state.settings.analysis_max_attempts = 3
    run_id = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    return project, identifier, UUID(run_id)


def test_two_owners_atomic_claim_and_independent_runs_can_execute_in_parallel(client):
    project, _, run_id = _pending(client)
    factory = client.app.state.session_factory
    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=5)
        return AnalysisLeases(factory).claim(run_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(claim) for _ in range(2)]
        assert sorted(f.result(timeout=5) or 0 for f in futures) == [0, 1]
    expire(client, run_id)
    AnalysisLeases(factory).recover()
    # Independent candidate sets: same-Project snapshot drift is tested in test_matching_postgres.
    other_project = _create_project(client)
    feedback = _create_feedback(
        client, other_project, "Users need a history export for medication."
    )
    other = UUID(
        start(client, other_project, "feedback", feedback).json()["data"]["analysis_run_id"]
    )
    both_in_provider = Barrier(2)

    class ParallelAI(StubAIClient):
        async def analyze_feedback(self, context):
            await asyncio.to_thread(both_in_provider.wait, 5)
            return await super().analyze_feedback(context)

    def execute(identifier):
        asyncio.run(AnalysisDispatcher(factory, ParallelAI()).dispatch(identifier))

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(execute, identifier) for identifier in [run_id, other]]
        for future in futures:
            future.result(timeout=10)
    assert all(
        run_data(client, project_id, str(identifier))["status"] == "COMPLETED"
        for project_id, identifier in [(project, run_id), (other_project, other)]
    )
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 1
    assert client.get(f"/api/v1/projects/{other_project}/needs").json()["meta"]["total"] == 1


@pytest.mark.parametrize("phase", ["after_claim", "after_response", "after_commit"])
@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_process_crash_and_restart_keep_one_committed_result(client, phase, operation):
    project, _, run_id = _pending(client, operation)
    code = """
import asyncio,os,sys
from uuid import UUID
from sqlalchemy import create_engine
from app.ai.client import StubAIClient
from app.db.session import create_session_factory
from app.modules.analysis.leases import AnalysisLeases
from app.modules.analysis.dispatcher import AnalysisDispatcher
factory=create_session_factory(create_engine(os.environ['TEST_DATABASE_URL']))
identifier=UUID(sys.argv[1])
if sys.argv[2]=='after_claim':
    assert AnalysisLeases(factory).claim(identifier)==1
else:
    dispatcher=AnalysisDispatcher(factory,StubAIClient())
    if sys.argv[2]=='after_response':
        name='_analyze_feedback' if sys.argv[3]=='feedback' else '_generate_requirements'
        original=getattr(dispatcher,name)
        async def crash(session,run):
            await original(session,run)
            os._exit(0)
        setattr(dispatcher,name,crash)
    asyncio.run(dispatcher.dispatch(identifier))
os._exit(0)
"""
    child = subprocess.run(
        [sys.executable, "-c", code, str(run_id), phase, operation],
        capture_output=True,
        timeout=10,
    )
    assert child.returncode == 0, "Crash subprocess failed"
    leases = AnalysisLeases(client.app.state.session_factory)
    if phase == "after_commit":
        before = run_data(client, project, str(run_id))
        assert before["status"] == "COMPLETED"
        assert leases.recover() == 0
        dispatch(client, str(run_id))
        assert run_data(client, project, str(run_id)) == before
    else:
        assert run_data(client, project, str(run_id))["status"] == "RUNNING"
        entity = "needs" if operation == "feedback" else "requirements"
        assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 0
        expire(client, str(run_id))
        assert leases.recover() == 1
        dispatch(client, str(run_id))
        assert run_data(client, project, str(run_id))["attempt_count"] == 2
        assert run_data(client, project, str(run_id))["status"] == "COMPLETED"
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 1
    if operation == "feedback":
        assert (
            client.get(
                f"/api/v1/projects/{project}/matching-proposals",
                params={"analysis_run_id": str(run_id)},
            ).json()["meta"]["total"]
            == 1
        )


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_old_owner_cannot_commit_after_new_owner_claims(client, operation):
    project, _, run_id = _pending(client, operation)
    factory = client.app.state.session_factory
    ready, release, claimed = Event(), Event(), Event()
    old_pids, new_pids = Queue(), Queue()
    old = AnalysisDispatcher(factory, StubAIClient())
    new = AnalysisDispatcher(factory, StubAIClient())
    import app.modules.analysis.dispatcher as module

    original = old._analyze_feedback if operation == "feedback" else old._generate_requirements

    async def pause_after_response(session, run):
        await original(session, run)
        old_pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        ready.set()
        assert await asyncio.to_thread(release.wait, 8)

    setattr(
        old,
        "_analyze_feedback" if operation == "feedback" else "_generate_requirements",
        pause_after_response,
    )
    original_claim = new.leases.claim

    def claim(identifier):
        token = original_claim(identifier)
        assert token == 2
        claimed.set()
        return token

    new.leases.claim = claim
    original_lock = module.lock_inputs

    def observe_lock(session, model, identifiers):
        # Old owner has already passed its input lock when this hook is installed.
        new_pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        return original_lock(session, model, identifiers)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(asyncio.run, old.dispatch(run_id))
        try:
            assert ready.wait(5)
            holder = old_pids.get(timeout=2)
            expire(client, str(run_id))
            assert new.leases.recover() == 1
            with patch.object(module, "lock_inputs", observe_lock):
                second = executor.submit(asyncio.run, new.dispatch(run_id))
                assert claimed.wait(5)
                waiter = new_pids.get(timeout=2)
                _assert_blocked(client.app.state.engine, waiter, holder)
                release.set()
                first.result(timeout=10)
                second.result(timeout=10)
        finally:
            release.set()
    result = run_data(client, project, str(run_id))
    assert result["status"] == "COMPLETED" and result["attempt_count"] == 2
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 1


def test_background_heartbeat_keeps_long_healthy_validation_owned(client):
    project, need = setup_input(client, "generation")
    _target(client)
    generation = start(client, project, "generation", need).json()["data"]["analysis_run_id"]
    dispatch(client, generation)
    requirement = client.get(f"/api/v1/projects/{project}/requirements").json()["data"][0]["id"]
    response = client.post(
        f"/api/v1/projects/{project}/analysis/requirements/{requirement}/validate",
        headers={"Idempotency-Key": requirement},
    )
    run_id = UUID(response.json()["data"]["analysis_run_id"])
    provider = PausedValidationAI()
    owner = AnalysisDispatcher(client.app.state.session_factory, provider)
    owner.leases.lease_seconds = 1
    renewals = Queue()
    renew = owner.leases.renew

    def observed(identifier, token):
        result = renew(identifier, token)
        renewals.put(result)
        return result

    owner.leases.renew = observed
    future = client.portal.start_task_soon(owner.dispatch, run_id)
    try:
        assert provider.started.wait(5)
        for _ in range(4):
            assert renewals.get(timeout=3) is True
            assert owner.leases.recover() == 0
        assert run_data(client, project, str(run_id))["attempt_count"] == 1
    finally:
        provider.release.set()
    future.result(timeout=10)
    assert run_data(client, project, str(run_id))["status"] == "COMPLETED"


def test_periodic_recovery_finds_job_not_stale_at_startup(client):
    project, _, run_id = _pending(client)
    dispatcher = AnalysisDispatcher(client.app.state.session_factory, StubAIClient())
    assert dispatcher.leases.claim(run_id) == 1
    recovered = Event()
    original = dispatcher.leases.recover

    def observe():
        count = original()
        if count:
            recovered.set()
        return count

    dispatcher.leases.recover = observe
    dispatcher.dispatch = AsyncMock()  # Observe recovery independently of retry execution.
    worker = AnalysisWorker(client.app.state.session_factory, dispatcher, 0.05, 300)
    worker.stale_seconds = 0.03  # Accelerate scheduler only, not lease expiry.
    client.portal.call(worker.start)
    try:
        assert run_data(client, project, str(run_id))["status"] == "RUNNING"
        expire(client, str(run_id))
        assert recovered.wait(5)
        assert run_data(client, project, str(run_id))["status"] == "PENDING"
    finally:
        client.portal.call(worker.stop)


def test_lost_heartbeat_cancels_provider_and_worker_can_dispatch_again(client):
    project, _, run_id = _pending(client)
    provider_started, release_renew, renewal_started = Event(), Event(), Event()
    dispatcher = AnalysisDispatcher(client.app.state.session_factory, StubAIClient())
    dispatcher.leases.lease_seconds = 1

    class WaitingAI(StubAIClient):
        async def analyze_feedback(self, context):
            provider_started.set()
            await asyncio.Event().wait()  # Cancellation, not a timing sleep, ends this call.

    dispatcher.ai_client = WaitingAI()
    original_renew = dispatcher.leases.renew

    def renew(identifier, token):
        renewal_started.set()
        assert release_renew.wait(5)
        return original_renew(identifier, token)

    dispatcher.leases.renew = renew
    future = client.portal.start_task_soon(dispatcher.dispatch, run_id)
    try:
        assert provider_started.wait(5) and renewal_started.wait(5)
        expire(client, str(run_id))
        assert dispatcher.leases.recover() == 1
    finally:
        release_renew.set()
    future.result(timeout=5)  # Ownership cancellation is contained to this attempt.
    assert run_data(client, project, str(run_id))["status"] == "PENDING"
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 0
    dispatcher.ai_client = StubAIClient()
    client.portal.call(dispatcher.dispatch, run_id)
    assert run_data(client, project, str(run_id))["status"] == "COMPLETED"
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 1


def test_recovery_skips_locked_run_and_recovers_it_on_next_sweep(client):
    project, _, first = _pending(client)
    feedback = _create_feedback(client, project, "Users need to export their medication history.")
    second = UUID(start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"])
    leases = AnalysisLeases(client.app.state.session_factory)
    assert leases.claim(first) == leases.claim(second) == 1
    expire(client, str(first))
    expire(client, str(second))
    with client.app.state.engine.begin() as connection:
        connection.execute(
            text("SELECT id FROM analysis_runs WHERE id=:id FOR NO KEY UPDATE"), {"id": first}
        )
        # An independent connection must recover the other run without waiting on this lock.
        assert leases.recover() == 1
        assert run_data(client, project, str(first))["status"] == "RUNNING"
        assert run_data(client, project, str(second))["status"] == "PENDING"
    assert leases.recover() == 1
    assert leases.recover() == 0
