"""Real lock contention checks; use only the guarded disposable API-test database."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

from app.core.exceptions import InvalidStateTransition
from app.db.models import User
from app.modules.requirements.repository import RequirementRepository
from app.modules.requirements.schemas import RequirementApprovalRequest, RequirementUpdate
from app.modules.requirements.service import RequirementService
from tests.api.test_validation_correctness import PausedValidationAI, _detail, _history
from tests.api.test_validation_evidence import (
    _create_project,
    _create_requirement,
    _start_validation,
    _wait_run,
)
from tests.postgres_safety import migration_head

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


def _target(client):
    engine = client.app.state.engine
    # Import verification uses separate containers, never the existing Manual/API server.
    verification_ports = {
        "reqforge_imp01_api_test": 55434,
        "reqforge_imp02_api_test": 55436,
        "reqforge_imp03_api_test": 55437,
        "reqforge_imp04_api_test": 55438,
        "reqforge_con01_api_test": 55439,
        "reqforge_con02_api_test": 55440,
        "reqforge_con02_final_api_test": 55441,
        "reqforge_con03_api_test": 55442,
        "reqforge_file_api_test": 55444,
        "reqforge_con03_refresh_api_test": 55446,
        "reqforge_tests12_api_test": 55447,
        "reqforge_notification_api_test": 55448,
        "reqforge_remaining_gaps_api_test": 55449,
        "reqforge_hybrid_con_api_test": 55451,
        "reqforge_pre_e2e_api_test": 55452,
        "reqforge_sources_api_test": 55453,
        "reqforge_sources_import_bug_api_test": 55453,
        "reqforge_phase2_validation_api_test": 55453,
    }
    expected_port = verification_ports.get(engine.url.database, 55432)
    assert (engine.url.host, engine.url.port) == ("127.0.0.1", expected_port)
    assert engine.url.database in {
        "reqforge_gap5b_api_test",
        "reqforge_gap2b_api_test",
        "reqforge_gap6b_api_test",
        "reqforge_imp01_api_test",
        "reqforge_imp02_api_test",
        "reqforge_imp03_api_test",
        "reqforge_imp04_api_test",
        "reqforge_con01_api_test",
        "reqforge_con02_api_test",
        "reqforge_con02_final_api_test",
        "reqforge_con03_api_test",
        "reqforge_file_api_test",
        "reqforge_con03_refresh_api_test",
        "reqforge_tests12_api_test",
        "reqforge_notification_api_test",
        "reqforge_remaining_gaps_api_test",
        "reqforge_hybrid_con_api_test",
        "reqforge_pre_e2e_api_test",
        "reqforge_sources_api_test",
        "reqforge_sources_import_bug_api_test",
        "reqforge_phase2_validation_api_test",
    }
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT current_database()")) == engine.url.database
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == migration_head()
    return engine


def _assert_blocked(engine, waiter_pid, holder_pid):
    # Success depends on PostgreSQL's lock graph, not an assumed sleeping duration.
    deadline = time.monotonic() + 5
    tick = Event()
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            blockers = connection.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": waiter_pid})
            if holder_pid in blockers:
                return
            tick.wait(0.01)
    raise AssertionError("Expected PostgreSQL row-lock contention was not observed")


def _review_action(client, project, requirement, action, pids, ready=None, release=None):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout = '10s'"))
        session.execute(text("SET LOCAL statement_timeout = '15s'"))
        pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))
        base_token = RequirementService(session).get(UUID(requirement)).content_etag
        original_commit = session.commit

        def commit():
            if ready is not None:
                ready.set()
                assert release.wait(8), "Test must release the lock holder"
            original_commit()

        try:
            with patch.object(session, "commit", side_effect=commit):
                service = RequirementService(session)
                if action == "approve":
                    service.approve(
                        UUID(project), UUID(requirement), RequirementApprovalRequest(), user
                    )
                else:
                    service.update(
                        UUID(project),
                        UUID(requirement),
                        RequirementUpdate(description="New content committed by the lock holder."),
                        user,
                        if_match=base_token,
                    )
            return "COMMITTED"
        except InvalidStateTransition:
            session.rollback()
            return "REJECTED"


@pytest.mark.parametrize("first_action", ["edit", "approve"])
def test_two_postgres_sessions_serialize_edit_and_approve(client, first_action):
    engine = _target(client)
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    ready, release = Event(), Event()
    holder_pids, waiter_pids = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as executor:
        holder = executor.submit(
            _review_action,
            client,
            project,
            requirement,
            first_action,
            holder_pids,
            ready,
            release,
        )
        try:
            assert ready.wait(5)
            holder_pid = holder_pids.get(timeout=2)
            waiter = executor.submit(
                _review_action,
                client,
                project,
                requirement,
                "approve" if first_action == "edit" else "edit",
                waiter_pids,
            )
            waiter_pid = waiter_pids.get(timeout=2)
            assert holder_pid != waiter_pid
            _assert_blocked(engine, waiter_pid, holder_pid)
            assert not waiter.done()
        finally:
            release.set()
        assert holder.result(timeout=10) == "COMMITTED"
        assert waiter.result(timeout=10) == "REJECTED"
    detail = _detail(client, project, requirement)
    events = _history(client, project, requirement)
    if first_action == "edit":
        assert detail["status"] == "NEEDS_REVIEW" and detail["validation_outdated"]
        assert events == []
    else:
        assert detail["status"] == "APPROVED" and not detail["validation_outdated"]
        assert len(events) == 1
        assert events[0]["validation_analysis_run_id"] == run["id"]


def test_validation_publication_waits_for_approval_and_preserves_decision_run(client):
    engine = _target(client)
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    first = _start_validation(client, project, requirement)
    provider = PausedValidationAI()
    client.app.state.analysis_dispatcher.ai_client = provider
    publication_pids = Queue()
    original_lock = RequirementRepository.lock_validation_publication

    def publication_lock(repository, requirement_id):
        repository.session.execute(text("SET LOCAL lock_timeout = '10s'"))
        publication_pids.put(repository.session.scalar(text("SELECT pg_backend_pid()")))
        return original_lock(repository, requirement_id)

    ready, release = Event(), Event()
    holder_pids = Queue()
    with patch.object(RequirementRepository, "lock_validation_publication", publication_lock):
        pending = client.post(
            f"/api/v1/projects/{project}/analysis/requirements/{requirement}/validate",
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert pending.status_code == 202
        run_id = pending.json()["data"]["analysis_run_id"]
        with ThreadPoolExecutor(max_workers=1) as executor:
            try:
                assert provider.started.wait(5)
                holder = executor.submit(
                    _review_action,
                    client,
                    project,
                    requirement,
                    "approve",
                    holder_pids,
                    ready,
                    release,
                )
                assert ready.wait(5)
                holder_pid = holder_pids.get(timeout=2)
                provider.release.set()
                waiter_pid = publication_pids.get(timeout=5)
                _assert_blocked(engine, waiter_pid, holder_pid)
            finally:
                release.set()
                provider.release.set()
            assert holder.result(timeout=10) == "COMMITTED"
        second = _wait_run(client, project, run_id)
    assert second["status"] == "COMPLETED"
    events = _history(client, project, requirement)
    assert len(events) == 1
    assert events[0]["validation_analysis_run_id"] == first["id"]
    assert events[0]["validation_status_snapshot"] == "CURRENT"
    detail = _detail(client, project, requirement)
    assert detail["latest_validation_run_id"] == second["id"]
    assert detail["status"] == "APPROVED" and not detail["validation_outdated"]
