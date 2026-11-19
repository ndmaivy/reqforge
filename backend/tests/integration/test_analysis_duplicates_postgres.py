"""Concurrent enqueue tests on the guarded disposable PostgreSQL API database."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.core.exceptions import InvalidStateTransition
from app.db.models import AnalysisRun, User
from app.db.models.enums import AnalysisType
from app.modules.analysis.need_matching.policy import configured_policy
from app.modules.analysis.schemas import FeedbackAnalysisRequest, RequirementGenerationRequest
from app.modules.analysis.service import AnalysisService
from tests.api.test_analysis_duplicates import dispatch, run_data, setup_input
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


def enqueue(client, project, operation, identifier, key, pids, ready=None, release=None):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout = '10s'"))
        pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))
        commit = session.commit

        def hold_commit():
            if ready is not None:
                ready.set()
                assert release.wait(8)
            commit()

        try:
            with patch.object(session, "commit", side_effect=hold_commit):
                service = AnalysisService(session, client.app.state.ai_client)
                if operation == "feedback":
                    run, reused = service.start_feedback_analysis(
                        UUID(project),
                        FeedbackAnalysisRequest(mode="SELECTED", feedback_ids=[identifier]),
                        str(uuid4()),
                        10,
                        user,
                        key,
                        1,
                        configured_policy(client.app.state.settings),
                    )
                else:
                    run, reused = service.start_requirement_generation(
                        UUID(project),
                        RequirementGenerationRequest(need_ids=[identifier]),
                        str(uuid4()),
                        user,
                        key,
                        1,
                    )
                return str(run.id), reused
        except InvalidStateTransition:
            session.rollback()
            return "CONFLICT", False


@pytest.mark.parametrize("operation", ["feedback", "generation"])
@pytest.mark.parametrize("same_key", [False, True])
def test_two_concurrent_enqueues_publish_only_one_run(client, operation, same_key):
    engine = _target(client)
    project, identifier = setup_input(client, operation)
    ready, release = Event(), Event()
    first_pids, second_pids = Queue(), Queue()
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            enqueue, client, project, operation, identifier, key, first_pids, ready, release
        )
        try:
            assert ready.wait(5)
            holder_pid = first_pids.get(timeout=2)
            second = executor.submit(
                enqueue,
                client,
                project,
                operation,
                identifier,
                key if same_key else str(uuid4()),
                second_pids,
            )
            waiter_pid = second_pids.get(timeout=2)
            assert holder_pid != waiter_pid
            _assert_blocked(engine, waiter_pid, holder_pid)
            assert not second.done()
        finally:
            release.set()
        first_id, reused = first.result(timeout=10)
        assert not reused
        second_id, reused = second.result(timeout=10)
    if same_key:
        assert second_id == first_id and reused
    else:
        assert second_id == "CONFLICT"
    with client.app.state.session_factory() as session:
        operation_type = (
            AnalysisType.FEEDBACK_ANALYSIS
            if operation == "feedback"
            else AnalysisType.REQUIREMENT_GENERATION
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(AnalysisRun)
                .where(
                    AnalysisRun.project_id == UUID(project),
                    AnalysisRun.analysis_type == operation_type,
                )
            )
            == 1
        )
    dispatch(client, first_id)
    assert run_data(client, project, first_id)["status"] == "COMPLETED"
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 1
