"""Real session contention for matching publication/resolution on disposable PostgreSQL."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier, Event
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.exceptions import InvalidStateTransition
from app.db.models import User
from app.modules.analysis.dispatcher import AnalysisDispatcher
from app.modules.analysis.need_matching.schemas import MatchingResolution
from app.modules.analysis.need_matching.service import MatchingProposalService
from tests.api.test_analysis_duplicates import dispatch, run_data, start
from tests.api.test_matching_pipeline import MatchingAI, count_links, prepare, proposals
from tests.api.test_validation_evidence import _create_feedback
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


def _resolve_session(
    client,
    project,
    proposal,
    need,
    action,
    pids,
    ready=None,
    release=None,
    rollback=False,
    review_note="BA checked the evidence.",
):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout='10s'"))
        pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))
        commit = session.commit

        def hold():
            if ready:
                ready.set()
                assert release.wait(8)
            if rollback:
                raise RuntimeError("Injected transaction rollback")
            commit()

        try:
            with patch.object(session, "commit", side_effect=hold):
                MatchingProposalService(session).resolve(
                    UUID(project),
                    UUID(proposal),
                    MatchingResolution(
                        resolution=action,
                        need_id=need if action == "LINK_EXISTING" else None,
                        review_note=review_note,
                    ),
                    user,
                )
            return "COMMITTED"
        except (InvalidStateTransition, RuntimeError):
            session.rollback()
            return "ROLLED_BACK" if rollback else "CONFLICT"


@pytest.mark.parametrize(
    ("first_action", "rollback", "review_note"),
    [
        ("LINK_EXISTING", False, "BA checked the evidence."),
        ("NO_NEED", False, "BA checked the evidence."),
        ("LINK_EXISTING", True, "BA checked the evidence."),
        ("LINK_EXISTING", False, None),
        ("LINK_EXISTING", True, None),
    ],
)
def test_resolution_is_serial_atomic_and_only_one_reviewer_wins(
    client, first_action, rollback, review_note
):
    engine = _target(client)
    project, feedback, need, ai = prepare(client)
    ai.need_id = None
    run = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    dispatch(client, run)
    before = proposals(client, project)["data"][0]
    ready, release = Event(), Event()
    holders, waiters = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            _resolve_session,
            client,
            project,
            before["id"],
            need,
            first_action,
            holders,
            ready,
            release,
            rollback,
            review_note,
        )
        try:
            assert ready.wait(5)
            holder = holders.get(timeout=2)
            next_action = "NO_NEED" if first_action == "LINK_EXISTING" else "LINK_EXISTING"
            second = executor.submit(
                _resolve_session, client, project, before["id"], need, next_action, waiters
            )
            _assert_blocked(engine, waiters.get(timeout=2), holder)
        finally:
            release.set()
        assert first.result(timeout=10) == ("ROLLED_BACK" if rollback else "COMMITTED")
        assert second.result(timeout=10) == ("COMMITTED" if rollback else "CONFLICT")
    after = proposals(client, project)["data"][0]
    assert after["matching_snapshot"] == before["matching_snapshot"]
    assert after["reviewed_by_id"] is not None
    assert after["resolution"] == (next_action if rollback else first_action)
    assert after["review_note"] == ("BA checked the evidence." if rollback else review_note)
    assert count_links(client, feedback) == int(after["resolution"] == "LINK_EXISTING")
    assert (
        client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json()["data"] == []
    )


def test_parallel_analysis_frozen_empty_pool_does_not_create_two_new_needs(client):
    _target(client)
    project, first_feedback, _, _ = prepare(client, needs=False)
    second_feedback = _create_feedback(client, project, "Cho phép đăng nhập Google.")
    runs = [
        UUID(start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"])
        for feedback in (first_feedback, second_feedback)
    ]
    barrier = Barrier(2)

    class ParallelAI(MatchingAI):
        async def analyze_feedback(self, context):
            await asyncio.to_thread(barrier.wait, 5)
            return await super().analyze_feedback(context)

    def execute(identifier):
        asyncio.run(
            AnalysisDispatcher(client.app.state.session_factory, ParallelAI()).dispatch(identifier)
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(execute, identifier) for identifier in runs]
        for future in futures:
            future.result(timeout=10)
    assert all(
        run_data(client, project, str(identifier))["status"] == "COMPLETED" for identifier in runs
    )
    rows = proposals(client, project)["data"]
    assert sorted(row["status"] for row in rows) == ["APPLIED", "PENDING_REVIEW"]
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 1
    assert count_links(client, first_feedback) + count_links(client, second_feedback) == 1
    assert (
        next(row for row in rows if row["status"] == "PENDING_REVIEW")["reason"]
        == "candidate_snapshot_changed"
    )


def test_need_edited_during_provider_call_does_not_receive_stale_automatic_link(client):
    _target(client)
    project, feedback, need, _ = prepare(client)
    started, release = Event(), Event()

    class PausedAI(MatchingAI):
        async def analyze_feedback(self, context):
            started.set()
            assert await asyncio.to_thread(release.wait, 8)
            return await super().analyze_feedback(context)

    run = UUID(start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"])
    owner = AnalysisDispatcher(client.app.state.session_factory, PausedAI(need))
    future = client.portal.start_task_soon(owner.dispatch, run)
    try:
        assert started.wait(5)
        assert (
            client.patch(
                f"/api/v1/projects/{project}/needs/{need}",
                json={"description": "Hủy liên kết Google."},
            ).status_code
            == 200
        )
    finally:
        release.set()
    future.result(timeout=10)
    row = proposals(client, project)["data"][0]
    assert row["reason"] == "candidate_snapshot_changed" and count_links(client, feedback) == 0
    assert row["matching_snapshot"]["candidate_scores"][0]["candidate_frame"]["source"].endswith(
        "Đăng nhập Google."
    )


def test_postgres_rejects_snapshot_update_delete_and_second_resolution(client):
    _target(client)
    project, feedback, need, ai = prepare(client)
    ai.need_id = None
    run = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    dispatch(client, run)
    row = proposals(client, project)["data"][0]
    with client.app.state.session_factory() as session:
        for sql, message in [
            (
                "UPDATE feedback_matching_proposals SET reason='changed' WHERE id=:id",
                "evidence is immutable",
            ),
            ("DELETE FROM feedback_matching_proposals WHERE id=:id", "history cannot be deleted"),
        ]:
            with pytest.raises(DBAPIError) as raised:
                with session.begin_nested():
                    session.execute(text(sql), {"id": UUID(row["id"])})
            assert_postgres_error(raised.value, sqlstate="P0001", message=message)
        for table, identifier, constraint in [
            ("analysis_runs", run, "feedback_matching_proposals_analysis_run_id_fkey"),
            ("feedback", feedback, "feedback_matching_proposals_feedback_id_fkey"),
        ]:
            with pytest.raises(DBAPIError) as raised:
                with session.begin_nested():
                    session.execute(
                        text(f"DELETE FROM {table} WHERE id=:id"), {"id": UUID(identifier)}
                    )
            assert_postgres_error(raised.value, sqlstate="23503", constraint=constraint)
    result = client.post(
        f"/api/v1/projects/{project}/matching-proposals/{row['id']}/resolve",
        json={
            "resolution": "LINK_EXISTING",
            "need_id": need,
            "review_note": "BA resolved matching.",
        },
    )
    assert result.status_code == 200
    with client.app.state.session_factory() as session:
        with pytest.raises(DBAPIError) as raised:
            with session.begin_nested():
                session.execute(
                    text("UPDATE feedback_matching_proposals SET review_note='again' WHERE id=:id"),
                    {"id": UUID(row["id"])},
                )
        assert_postgres_error(raised.value, sqlstate="P0001", message="single human resolution")
    assert proposals(client, project)["data"][0]["matching_snapshot"] == row["matching_snapshot"]


def test_project_archived_during_ai_call_cannot_publish_matching_artifacts(client):
    _target(client)
    project, feedback, need, _ = prepare(client)
    started, release = Event(), Event()

    class PausedAI(MatchingAI):
        async def analyze_feedback(self, context):
            started.set()
            assert await asyncio.to_thread(release.wait, 8)
            return await super().analyze_feedback(context)

    run = UUID(start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"])
    future = client.portal.start_task_soon(
        AnalysisDispatcher(client.app.state.session_factory, PausedAI(need)).dispatch, run
    )
    try:
        assert started.wait(5)
        assert client.post(f"/api/v1/projects/{project}/archive").status_code == 200
    finally:
        release.set()
    future.result(timeout=10)
    assert run_data(client, project, str(run))["status"] == "FAILED"
    assert proposals(client, project)["data"] == [] and count_links(client, feedback) == 0
