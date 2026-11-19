"""Run only against a guarded disposable PostgreSQL API TEST at the current migration head."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from app.core.exceptions import RequirementVersionConflict
from app.db.models import RequirementVersion
from app.modules.requirements.schemas import RequirementUpdate
from app.modules.requirements.service import RequirementService
from tests.api.test_requirement_versions import history, legacy, setup
from tests.api.test_review_decision_history import _project
from tests.integration.test_review_transitions_postgres import _reviewers
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Requires authenticated disposable PostgreSQL API TEST",
)


def edit(
    client, project, identifier, reviewer, token, pids, ready=None, release=None, rollback=False
):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout = '10s'"))
        session.execute(text("SET LOCAL statement_timeout = '15s'"))
        pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        original_commit = session.commit

        def commit():
            session.flush()
            if ready:
                ready.set()
                assert release.wait(8)
            if rollback:
                raise RuntimeError("controlled rollback")
            original_commit()

        try:
            with patch.object(session, "commit", side_effect=commit):
                RequirementService(session).update(
                    UUID(project),
                    UUID(identifier),
                    RequirementUpdate(title=f"Editor {reviewer}"),
                    reviewer,
                    token,
                )
            return "COMMITTED"
        except RequirementVersionConflict:
            session.rollback()
            return "STALE"
        except RuntimeError:
            session.rollback()
            return "ROLLED_BACK"


@pytest.mark.parametrize("legacy_object", [False, True])
@pytest.mark.parametrize("rollback", [False, True])
def test_two_editors_block_then_recheck_version_and_rollback_atomically(
    client, rollback, legacy_object
):
    engine = _target(client)
    project, identifier, path = setup(client)
    if legacy_object:
        identifier = legacy(client, project)
        path = f"/api/v1/projects/{project}/requirements/{identifier}"
    owner, editor = _reviewers(client, project)
    token = client.get(path).json()["data"]["content_etag"]
    ready, release = Event(), Event()
    holder_pids, waiter_pids = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(
            edit, client, project, identifier, owner, token, holder_pids, ready, release, rollback
        )
        try:
            assert ready.wait(5)
            holder_pid = holder_pids.get(timeout=2)
            waiter = pool.submit(edit, client, project, identifier, editor, token, waiter_pids)
            waiter_pid = waiter_pids.get(timeout=2)
            assert waiter_pid != holder_pid
            _assert_blocked(engine, waiter_pid, holder_pid)
            assert not waiter.done()
        finally:
            release.set()
        assert holder.result(timeout=10) == ("ROLLED_BACK" if rollback else "COMMITTED")
        assert waiter.result(timeout=10) == ("COMMITTED" if rollback else "STALE")
    rows = history(client, path)
    assert [row["version_number"] for row in rows] == [2, 1]
    assert rows[0]["actor_user_id"] == str(editor if rollback else owner)
    assert client.get(path + "/review-decisions").json()["data"] == []


def test_postgres_trigger_and_composite_scope_fk(client):
    _target(client)
    project, identifier, path = setup(client)
    other = _project(client)
    original = history(client, path)
    with client.app.state.session_factory() as session:
        row = session.scalar(
            select(RequirementVersion).where(RequirementVersion.requirement_id == UUID(identifier))
        )
        for statement in (
            update(RequirementVersion)
            .where(RequirementVersion.id == row.id)
            .values(change_note="tamper"),
            delete(RequirementVersion).where(RequirementVersion.id == row.id),
        ):
            with pytest.raises(DBAPIError) as raised:
                with session.begin_nested():
                    session.execute(statement)
            assert_postgres_error(
                raised.value, sqlstate="55000", message="Requirement versions are immutable"
            )
        values = {
            column.key: getattr(row, column.key) for column in RequirementVersion.__table__.columns
        }
        values.update(id=uuid4(), project_id=UUID(other), version_number=2)
        with pytest.raises(DBAPIError) as raised:
            with session.begin_nested():
                session.execute(insert(RequirementVersion).values(**values))
        assert_postgres_error(
            raised.value, sqlstate="23503", constraint="fk_requirement_version_subject"
        )
        session.rollback()
    assert history(client, path) == original
