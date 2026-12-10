"""Independent PostgreSQL sessions prove confirmation replay, rollback and immutable origin."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db.models import Feedback, FeedbackImportBatch
from app.modules.feedback.import_preview import ImportConfirmation, ImportPreviewService
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_document_import_preview import base, payload, preview
from tests.api.test_projects_feedback import create_project
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL"
)


@pytest.mark.parametrize("rollback", [False, True])
def test_two_confirmations_serialize_on_project_and_one_batch_survives_rollback(client, rollback):
    engine = _target(client)
    stop_worker(client)
    project = UUID(create_project(client)["id"])
    body = ImportConfirmation.model_validate(payload(preview(client, project).json()["data"]))
    actor = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    holder, waiter, release = Queue(), Queue(), Event()

    def confirm(first):
        with client.app.state.session_factory() as session:
            pid = session.scalar(text("SELECT pg_backend_pid()"))
            commit = session.commit

            def held_commit():
                holder.put(pid)
                assert release.wait(10)
                if rollback:
                    raise RuntimeError("Injected rollback")
                commit()

            if not first:
                waiter.put(pid)
            try:
                if first:
                    with patch.object(session, "commit", side_effect=held_commit):
                        return ImportPreviewService(session, client.app.state.settings).confirm(
                            project, actor, body
                        )
                return ImportPreviewService(session, client.app.state.settings).confirm(
                    project, actor, body
                )
            except RuntimeError:
                if not rollback:
                    raise
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(confirm, True)
        try:
            held_pid = holder.get(timeout=5)
            second = pool.submit(confirm, False)
            waited_pid = waiter.get(timeout=5)
            _assert_blocked(engine, waited_pid, held_pid)
            release.set()
            one, two = first.result(timeout=6), second.result(timeout=6)
        finally:
            release.set()
    if rollback:
        assert one is None
    else:
        assert one == two
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 1
        assert session.scalar(select(func.count()).select_from(Feedback)) == 2
        assert session.scalar(select(FeedbackImportBatch.preview_id)) is not None


def test_postgres_preview_unique_and_source_snapshot_immutable_guards(client):
    engine = _target(client)
    stop_worker(client)
    project = create_project(client)["id"]
    body = payload(preview(client, project).json()["data"])
    result = client.post(base(project) + "/confirm", json=body)
    assert result.status_code == 201
    with client.app.state.session_factory() as session:
        batch = session.scalar(select(FeedbackImportBatch))
        original = batch.source_snapshot
        for column, value in [("source_snapshot", {}), ("preview_id", uuid4())]:
            with pytest.raises(DBAPIError) as error:
                with session.begin_nested():
                    session.execute(
                        update(FeedbackImportBatch)
                        .where(FeedbackImportBatch.id == batch.id)
                        .values(**{column: value})
                    )
            assert_postgres_error(
                error.value, sqlstate="55000", message="Import batch origin is immutable"
            )
        with pytest.raises(DBAPIError) as error:
            with session.begin_nested():
                session.execute(
                    insert(FeedbackImportBatch).values(
                        id=uuid4(),
                        project_id=batch.project_id,
                        imported_by_id=batch.imported_by_id,
                        filename="duplicate.csv",
                        imported_count=1,
                        feedback_ids=[str(uuid4())],
                        preview_id=batch.preview_id,
                    )
                )
        assert_postgres_error(
            error.value, sqlstate="23505", constraint="uq_feedback_import_preview"
        )
        session.expire_all()
        assert session.get(FeedbackImportBatch, batch.id).source_snapshot == original
    assert (engine.url.database, engine.url.port) in {
        ("reqforge_file_api_test", 55444),
        ("reqforge_tests12_api_test", 55447),
        ("reqforge_sources_api_test", 55453),
        ("reqforge_sources_import_bug_api_test", 55453),
    }  # Never execute this destructive test on Manual databases.
