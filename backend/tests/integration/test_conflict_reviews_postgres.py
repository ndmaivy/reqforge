"""CON-02 actual independent PostgreSQL sessions; only guarded disposable TEST."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, insert, inspect, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db.models import Feedback, FeedbackConflictReviewEvent, FeedbackExclusion, User
from app.modules.feedback.conflict_reviews import (
    ConflictResolution,
    ConflictReviewError,
    ConflictReviewService,
)
from tests.api.test_analysis_duplicates import start, stop_worker
from tests.api.test_conflict_review import apply, preview, setup_pair
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL"
)


def decide(client, project, payload, ready=None, release=None, rollback=False, actor_id=None):
    with client.app.state.session_factory() as session:
        actor = actor_id or session.scalar(select(User.id).where(User.email == "test@example.com"))
        pid = session.scalar(text("SELECT pg_backend_pid()"))
        commit = session.commit

        def hold():
            if ready is not None:
                ready.put(pid)
                assert release.wait(10)
            if rollback:
                raise RuntimeError("Rollback injected")
            commit()

        try:
            with patch.object(session, "commit", side_effect=hold):
                ConflictReviewService(session).resolve(UUID(project), payload, actor)
            return "COMMITTED"
        except ConflictReviewError as exc:
            return exc.details["reason"]
        except RuntimeError:
            if not rollback:
                raise
            return "ROLLED_BACK"


def payload_for(client, project, rows):
    return ConflictResolution(
        feedback_a_id=rows[0]["id"],
        feedback_b_id=rows[1]["id"],
        expected_token=preview(client, project, rows)["token"],
        resolution="KEEP_A_EXCLUDE_B",
        review_note="BA policy decision",
    )


@pytest.mark.parametrize("rollback", [False, True])
def test_two_ba_decisions_are_serial_atomic_and_rollback_preserves_retry(client, rollback):
    engine = _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    from tests.integration.test_review_transitions_postgres import _reviewers

    first_actor, second_actor = _reviewers(client, project)
    assert first_actor != second_actor
    payload = payload_for(client, project, rows)
    opposite = payload.model_copy(update={"resolution": "KEEP_B_EXCLUDE_A"})
    ready, release = Queue(), Event()
    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(
            decide, client, project, payload, ready, release, rollback, first_actor
        )
        try:
            holder_pid = ready.get(timeout=5)
            with engine.connect() as connection:
                assert (
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM pg_locks WHERE pid=:pid "
                            "AND granted AND mode='RowShareLock'"
                        ),
                        {"pid": holder_pid},
                    )
                    > 0
                )
            assert (
                pool.submit(decide, client, project, opposite, actor_id=second_actor).result(
                    timeout=5
                )
                == "busy"
            )
        finally:
            release.set()
        assert holder.result(timeout=5) == ("ROLLED_BACK" if rollback else "COMMITTED")
    assert decide(client, project, opposite, actor_id=second_actor) == (
        "COMMITTED" if rollback else "stale"
    )
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 1
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 1
        event = session.scalar(select(FeedbackConflictReviewEvent))
        assert event.reviewer_id == (second_actor if rollback else first_actor)
        assert event.resolution == (opposite.resolution if rollback else payload.resolution)


def test_exclusion_gate_blocks_enqueue_then_selected_excluded_feedback_is_rejected(client):
    engine = _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    payload = payload_for(client, project, rows)
    ready, release, waiter = Queue(), Event(), Queue()
    from app.modules.analysis.service import lock_enqueue

    def observe(session, identifier):
        waiter.put(session.scalar(text("SELECT pg_backend_pid()")))
        return lock_enqueue(session, identifier)

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(decide, client, project, payload, ready, release)
        try:
            holder_pid = ready.get(timeout=5)
            with patch("app.modules.analysis.service.lock_enqueue", side_effect=observe):
                queued = pool.submit(start, client, project, "feedback", rows[1]["id"])
                waiter_pid = waiter.get(timeout=5)
                _assert_blocked(engine, waiter_pid, holder_pid)
                release.set()
                assert holder.result(timeout=5) == "COMMITTED"
                assert queued.result(timeout=5).status_code == 409
        finally:
            release.set()


def test_pending_ai_reservation_blocks_exclusion_without_partial_decision(client):
    _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    assert start(client, project, "feedback", rows[1]["id"]).status_code == 202
    response = apply(client, project, rows)
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "active_analysis"
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 0
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0


def test_running_validation_blocks_exclusion_until_snapshot_is_committed(client):
    import asyncio
    from uuid import uuid4

    from app.ai.client import StubAIClient
    from app.db.models import AnalysisRun
    from app.modules.analysis.dispatcher import AnalysisDispatcher
    from tests.api.test_validation_evidence import _create_requirement

    _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    requirement = _create_requirement(client, project)
    run_id = client.post(
        f"/api/v1/projects/{project}/analysis/requirements/{requirement}/validate",
        headers={"Idempotency-Key": str(uuid4())},
    ).json()["data"]["analysis_run_id"]
    entered, release = Event(), Event()

    class PausedAI(StubAIClient):
        async def validate_requirement(self, context):
            entered.set()
            assert await asyncio.to_thread(release.wait, 10)
            return await super().validate_requirement(context)

    dispatcher = AnalysisDispatcher(client.app.state.session_factory, PausedAI())
    with ThreadPoolExecutor(max_workers=1) as pool:
        work = pool.submit(asyncio.run, dispatcher.dispatch(UUID(run_id)))
        try:
            assert entered.wait(5)
            rejected = apply(client, project, rows)
            assert rejected.status_code == 409
            assert rejected.json()["error"]["details"]["reason"] == "active_analysis"
        finally:
            release.set()
        work.result(timeout=8)
    with client.app.state.session_factory() as session:
        run = session.get(AnalysisRun, UUID(run_id))
        assert run.status.value == "COMPLETED"
        assert {
            item["feedback_id"]
            for item in run.input_snapshot["context"]["validation_evidence_candidates"]
        } == {item["id"] for item in rows}
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0


def test_postgres_append_only_decisions_exclusions_and_feedback_fk(client):
    engine = _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    fks = inspect(engine).get_foreign_keys("feedback_conflict_cases")
    fk = next(
        item["name"]
        for item in fks
        if item["constrained_columns"] == ["feedback_b_id", "project_id"]
    )
    with client.app.state.session_factory() as session:
        event = session.scalar(select(FeedbackConflictReviewEvent))
        statements = [
            (update(FeedbackConflictReviewEvent).values(review_note="rewrite"), "55000", None),
            (delete(FeedbackConflictReviewEvent), "55000", None),
            (update(FeedbackExclusion).values(event_id=event.id), "55000", None),
            (delete(FeedbackExclusion), "55000", None),
            (delete(Feedback).where(Feedback.id == UUID(rows[1]["id"])), "23503", fk),
        ]
        for statement, sqlstate, constraint in statements:
            with pytest.raises(DBAPIError) as raised:
                with session.begin_nested():
                    session.execute(statement)
            assert_postgres_error(raised.value, sqlstate=sqlstate, constraint=constraint)


def test_postgres_rejects_inconsistent_pair_reason_and_exclusion_provenance(client):
    """Exercise migrated constraints and INSERT trigger, not just ORM/service validation."""
    engine = _target(client)
    stop_worker(client)
    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    exclusion_fk = next(
        item["name"]
        for item in inspect(engine).get_foreign_keys("feedback_exclusions")
        if item["constrained_columns"] == ["event_id", "project_id", "feedback_id"]
    )
    with client.app.state.session_factory() as session:
        event = session.scalar(select(FeedbackConflictReviewEvent))
        base = {
            "id": uuid4(), "case_id": event.case_id, "project_id": event.project_id,
            "sequence": 2, "resolution": event.resolution, "reviewer_id": event.reviewer_id,
            "kept_feedback_id": event.kept_feedback_id,
            "excluded_feedback_id": event.excluded_feedback_id,
            "review_note": "Explicit BA decision", "snapshot": event.snapshot,
        }
        attempts = [
            (
                insert(FeedbackConflictReviewEvent).values({
                    **base, "kept_feedback_id": event.excluded_feedback_id,
                    "excluded_feedback_id": event.kept_feedback_id,
                }),
                "23514", None, "Decision must match canonical feedback pair",
            ),
            (
                insert(FeedbackConflictReviewEvent).values({**base, "review_note": "   "}),
                "23514", "ck_conflict_exclusion_note", None,
            ),
            (
                insert(FeedbackConflictReviewEvent).values({**base, "sequence": 0}),
                "23514", "ck_conflict_event_sequence", None,
            ),
            (
                insert(FeedbackConflictReviewEvent).values({**base, "sequence": event.sequence}),
                "23505", "uq_conflict_event_sequence", None,
            ),
            (
                insert(FeedbackExclusion).values(
                    feedback_id=event.kept_feedback_id,
                    project_id=event.project_id, event_id=event.id,
                ),
                "23503", exclusion_fk, None,
            ),
        ]
        for statement, sqlstate, constraint, message in attempts:
            with pytest.raises(DBAPIError) as raised:
                with session.begin_nested():
                    session.execute(statement)
            assert_postgres_error(
                raised.value, sqlstate=sqlstate, constraint=constraint, message=message
            )
        # Every rejected write rolled back to its savepoint; valid history is intact.
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 1
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 1
