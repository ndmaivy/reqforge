"""Metadata publication ordering and Hybrid rollback on disposable PostgreSQL only."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.core.exceptions import InvalidStateTransition
from app.db.models import (
    Feedback,
    FeedbackConflictReviewEvent,
    FeedbackDetectionRun,
    FeedbackExclusion,
    User,
)
from app.modules.analysis.service import AnalysisService
from app.modules.feedback.hybrid_detection import DetectionRequest, HybridDetectionService
from app.modules.feedback.schemas import FeedbackUpdate
from app.modules.feedback.service import FeedbackService
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_hybrid_detection import setup as hybrid_setup
from tests.api.test_projects_feedback import create_project
from tests.api.test_validation_evidence import _create_requirement
from tests.integration.test_analysis_duplicates_postgres import enqueue
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.unit.test_hybrid_contradictions import Fake

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL"
)


def metadata_edit(client, project, identifier, ready=None, release=None, pids=None, rollback=False):
    with client.app.state.session_factory() as session:
        actor = session.scalar(select(User.id).where(User.email == "test@example.com"))
        if pids is not None:
            pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        commit = session.commit

        def controlled_commit():
            session.flush()
            if ready is not None:
                ready.set()
                assert release.wait(8)
            if rollback:
                raise RuntimeError("Injected metadata commit failure")
            commit()

        try:
            with patch.object(session, "commit", side_effect=controlled_commit):
                FeedbackService(session).update(
                    UUID(project),
                    UUID(identifier),
                    FeedbackUpdate(
                        content="Updated with metadata", source_metadata={"question_code": "AFTER"}
                    ),
                    actor,
                )
            return "COMMITTED"
        except InvalidStateTransition as exc:
            session.rollback()
            return exc.details["reason"]
        except RuntimeError:
            session.rollback()
            if not rollback:
                raise
            return "ROLLED_BACK"


def unused(client):
    _target(client)
    stop_worker(client)
    project = create_project(client)["id"]
    response = client.post(
        f"/api/v1/projects/{project}/feedback",
        json={
            "content": "Original metadata content",
            "source_metadata": {"question_code": "BEFORE"},
        },
    )
    assert response.status_code == 201
    return project, response.json()["data"]["id"]


@pytest.mark.parametrize("rollback", [False, True])
def test_metadata_transaction_gates_new_analysis_and_rolls_back_atomically(client, rollback):
    project, identifier = unused(client)
    ready, release = Event(), Event()
    first_pids, second_pids = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            metadata_edit, client, project, identifier, ready, release, first_pids, rollback
        )
        try:
            assert ready.wait(5)
            second = pool.submit(
                enqueue, client, project, "feedback", identifier, str(uuid4()), second_pids
            )
            _assert_blocked(
                client.app.state.engine, second_pids.get(timeout=3), first_pids.get(timeout=3)
            )
        finally:
            release.set()
        assert first.result(timeout=5) == ("ROLLED_BACK" if rollback else "COMMITTED")
        run, reused = second.result(timeout=5)
        assert UUID(run) and not reused
    detail = client.get(f"/api/v1/projects/{project}/feedback/{identifier}").json()["data"]
    assert detail["source_metadata"]["question_code"] == ("BEFORE" if rollback else "AFTER")
    assert detail["content"] == (
        "Original metadata content" if rollback else "Updated with metadata"
    )
    assert detail["source_metadata_editable"] is False


def test_analysis_reservation_rejects_metadata_without_partial_update_or_deadlock(client):
    project, identifier = unused(client)
    requirement = _create_requirement(client, project)
    ready, release = Event(), Event()

    def validation_reservation():
        with client.app.state.session_factory() as session:
            actor = session.scalar(select(User.id).where(User.email == "test@example.com"))
            commit = session.commit

            def held_commit():
                # Flush a real run so its Project FK lock exists before probing.
                # Validation enqueue does not hold a Feedback row lock.
                session.flush()
                ready.set()
                assert release.wait(8)
                commit()

            with patch.object(session, "commit", side_effect=held_commit):
                AnalysisService(session, client.app.state.ai_client).start_requirement_validation(
                    UUID(project), UUID(requirement), str(uuid4()), actor, str(uuid4()), 1
                )

    with ThreadPoolExecutor(max_workers=1) as pool:
        reservation = pool.submit(validation_reservation)
        try:
            assert ready.wait(5)
            assert metadata_edit(client, project, identifier) == "busy"
        finally:
            release.set()
        reservation.result(timeout=5)
    detail = client.get(f"/api/v1/projects/{project}/feedback/{identifier}").json()["data"]
    assert detail["content"] == "Original metadata content"
    assert detail["source_metadata"]["question_code"] == "BEFORE"
    assert metadata_edit(client, project, identifier) == "active_analysis"


@pytest.mark.parametrize("failed_commit", [1, 2])
def test_hybrid_commit_failure_never_publishes_partial_results_or_ba_actions(client, failed_commit):
    _target(client)
    project, feedback = hybrid_setup(client)
    stop_worker(client)
    ai = Fake()
    with client.app.state.session_factory() as session:
        actor = session.scalar(select(User.id).where(User.email == "test@example.com"))
        commit = session.commit
        count = 0

        def injected():
            nonlocal count
            count += 1
            session.flush()
            if count == failed_commit:
                raise RuntimeError("Injected Hybrid commit failure")
            commit()

        with patch.object(session, "commit", side_effect=injected), pytest.raises(RuntimeError):
            asyncio.run(
                HybridDetectionService(session, client.app.state.settings, ai).detect(
                    UUID(project),
                    actor,
                    DetectionRequest(idempotency_key="rollback"),
                )
            )
        session.rollback()
    with client.app.state.session_factory() as session:
        runs = list(session.scalars(select(FeedbackDetectionRun)))
        assert len(runs) == (0 if failed_commit == 1 else 1)
        if runs:
            assert runs[0].status == "RUNNING" and runs[0].results == []
            # Same key remains a read; never silently repeat provider work after ambiguous commit.
            replay = asyncio.run(
                HybridDetectionService(session, client.app.state.settings, ai).detect(
                    UUID(project),
                    actor,
                    DetectionRequest(idempotency_key="rollback"),
                )
            )
            assert replay["status"] == "RUNNING"
        assert len(ai.calls) == (0 if failed_commit == 1 else 1)
        for model in (FeedbackConflictReviewEvent, FeedbackExclusion):
            assert session.scalar(select(func.count()).select_from(model)) == 0
        assert [session.get(Feedback, UUID(row["id"])).content for row in feedback] == [
            row["content"] for row in feedback
        ]
