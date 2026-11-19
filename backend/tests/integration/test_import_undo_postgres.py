"""Real PostgreSQL locks/constraints, only on the guarded disposable API database."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.exceptions import FeedbackNotFound, ImportUndoBlocked
from app.db.models import Feedback, FeedbackImportBatch, User
from app.modules.feedback.import_batches import ImportBatchService
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_feedback_import_undo import batch_path, import_rows
from tests.api.test_projects_feedback import create_project
from tests.integration.test_analysis_duplicates_postgres import enqueue
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


def undo(
    client, project, batch, ready=None, release=None, rollback=False, pids=None, actor_id=None
):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout = '8s'"))
        if pids is not None:
            pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        user = actor_id or session.scalar(select(User.id).where(User.email == "test@example.com"))
        commit = session.commit

        def hold_commit():
            if ready is not None:
                ready.set()
                assert release.wait(10)
            if rollback:
                raise RuntimeError("Injected rollback before commit")
            commit()

        try:
            with patch.object(session, "commit", side_effect=hold_commit):
                ImportBatchService(session).undo(UUID(project), UUID(batch), user)
            return "UNDONE"
        except ImportUndoBlocked as exc:
            return exc.details["reason"]
        except RuntimeError:
            if not rollback:
                raise
            return "ROLLED_BACK"


@pytest.mark.parametrize("rollback", [False, True])
def test_parallel_undos_fail_fast_and_rollback_preserves_retry(client, rollback):
    _target(client)
    stop_worker(client)
    project = create_project(client)["id"]
    batch = import_rows(client, project)["import_batch_id"]
    editors = []
    for index in range(2):
        email = f"import-editor-{index}@example.test"
        registered = client.post(
            "/api/v1/auth/register",
            json={"full_name": f"Import editor {index}", "email": email,
                  "password": "test-editor-password"},
        )
        assert registered.status_code == 201
        member = client.post(
            f"/api/v1/projects/{project}/members", json={"email": email, "role": "EDITOR"}
        )
        assert member.status_code == 201
        editors.append(UUID(registered.json()["data"]["user"]["id"]))
    assert editors[0] != editors[1]
    ready, release = Event(), Event()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            undo, client, project, batch, ready, release, rollback, actor_id=editors[0]
        )
        try:
            assert ready.wait(5)
            assert pool.submit(
                undo, client, project, batch, actor_id=editors[1]
            ).result(timeout=5) == "project_busy"
        finally:
            release.set()
        assert first.result(timeout=8) == ("ROLLED_BACK" if rollback else "UNDONE")
    response = client.post(batch_path(project, batch) + "/undo")
    assert response.status_code == (200 if rollback else 409)
    with client.app.state.session_factory() as session:
        remaining = session.scalars(
            select(Feedback).where(Feedback.import_batch_id == UUID(batch))
        )
        assert not list(remaining)
        saved = session.get(FeedbackImportBatch, UUID(batch))
        assert saved.status == "UNDONE"
        if not rollback:
            assert saved.undone_by_id == editors[0]


def test_analysis_reservation_blocks_undo_before_feedback_lock_wait(client):
    _target(client)
    stop_worker(client)
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    ready, release = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(
            enqueue, client, project, "feedback", batch["feedback_ids"][0], str(uuid4()),
            Queue(), ready, release,
        )
        try:
            assert ready.wait(5)
            assert undo(client, project, batch["import_batch_id"]) == "project_busy"
        finally:
            release.set()
        first.result(timeout=8)
    assert undo(client, project, batch["import_batch_id"]) == "active_analysis"


@pytest.mark.parametrize("rollback", [False, True])
def test_undo_gates_new_analysis_until_commit_or_rollback(client, rollback):
    engine = _target(client)
    stop_worker(client)
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    ready, release = Event(), Event()
    holder_pids, waiter_pids = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            undo, client, project, batch["import_batch_id"], ready, release, rollback, holder_pids
        )
        try:
            assert ready.wait(5)
            second = pool.submit(
                enqueue, client, project, "feedback", batch["feedback_ids"][0],
                str(uuid4()), waiter_pids,
            )
            _assert_blocked(engine, waiter_pids.get(timeout=2), holder_pids.get(timeout=2))
            assert not second.done()
        finally:
            release.set()
        assert first.result(timeout=8) == ("ROLLED_BACK" if rollback else "UNDONE")
        if rollback:
            run_id, reused = second.result(timeout=8)
            assert UUID(run_id) and not reused
        else:
            with pytest.raises(FeedbackNotFound):
                second.result(timeout=8)


def test_import_origin_trigger_and_cross_project_fk(client):
    engine = _target(client)
    project = create_project(client)["id"]
    other = create_project(client)["id"]
    batch = import_rows(client, project)
    identifier = UUID(batch["import_batch_id"])
    for statement in (
        "UPDATE feedback_import_batches SET filename = 'replaced' WHERE id = :id",
        "DELETE FROM feedback_import_batches WHERE id = :id",
    ):
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                with pytest.raises(DBAPIError) as error:
                    connection.execute(text(statement), {"id": identifier})
                assert_postgres_error(error.value, sqlstate="55000")
            finally:
                transaction.rollback()
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with pytest.raises(DBAPIError) as error:
                connection.execute(
                    text("UPDATE feedback SET project_id = :project WHERE id = :id"),
                    {"project": UUID(other), "id": UUID(batch["feedback_ids"][0])},
                )
            assert_postgres_error(
                error.value, sqlstate="23503", constraint="fk_feedback_import_batch_project"
            )
        finally:
            transaction.rollback()
