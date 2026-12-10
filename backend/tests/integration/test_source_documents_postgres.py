"""New source schema on guarded PG; assertions use real locks and exact SQLSTATE."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.exceptions import InvalidStateTransition
from app.db.models import SourceAnchor, SourceDocument
from app.modules.documents.service import DocumentService
from app.modules.feedback.import_preview import ImportConfirmation, ImportPreviewService
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_document_import_preview import payload, preview
from tests.api.test_projects_feedback import create_project
from tests.api.test_source_documents import import_pdf
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target
from tests.postgres_safety import assert_postgres_error

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Guarded PostgreSQL only"
)


def test_available_bytes_and_anchor_reject_direct_mutation(client):
    engine = _target(client)
    project = create_project(client)["id"]
    _, draft, _, _ = import_pdf(client, project)
    with client.app.state.session_factory() as session:
        anchor = session.scalar(select(SourceAnchor.id))
    for sql, params in [
        (
            "UPDATE source_documents SET filename='tampered.pdf' WHERE id=:id",
            {"id": draft["document_id"]},
        ),
        ("DELETE FROM source_documents WHERE id=:id", {"id": draft["document_id"]}),
        ("UPDATE source_anchors SET quote='tampered' WHERE id=:id", {"id": anchor}),
        ("DELETE FROM source_anchors WHERE id=:id", {"id": anchor}),
    ]:
        with pytest.raises(DBAPIError) as err, engine.begin() as connection:
            connection.execute(text(sql), params)
        assert_postgres_error(err.value, sqlstate="23514")


@pytest.mark.parametrize("first", ["confirm", "cancel"])
def test_cancel_and_confirm_serialize_without_lost_file_or_half_import(client, first):
    engine = _target(client)
    stop_worker(client)
    project = UUID(create_project(client)["id"])
    draft = preview(client, project).json()["data"]
    body = ImportConfirmation.model_validate(payload(draft))
    actor = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    document_id = UUID(draft["document_id"])
    pids, held, release = Queue(), Event(), Event()

    def action(kind, holder):
        with client.app.state.session_factory() as session:
            pids.put(session.scalar(text("SELECT pg_backend_pid()")))
            commit = session.commit

            def controlled_commit():
                if holder:
                    held.set()
                    assert release.wait(8)
                commit()

            session.commit = controlled_commit
            try:
                if kind == "confirm":
                    ImportPreviewService(session, client.app.state.settings).confirm(
                        project, actor, body
                    )
                else:
                    DocumentService(session).cancel(project, document_id, actor)
                return "OK"
            except (InvalidStateTransition, Exception) as exc:
                from app.modules.documents.service import DocumentUnavailable

                session.rollback()
                if isinstance(exc, (InvalidStateTransition, DocumentUnavailable)):
                    return "CONFLICT"
                raise

    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(action, first, True)
        holder_pid = pids.get(timeout=5)
        assert held.wait(5)
        b = pool.submit(action, "cancel" if first == "confirm" else "confirm", False)
        waiter_pid = pids.get(timeout=5)
        try:
            _assert_blocked(engine, waiter_pid, holder_pid)
        finally:
            release.set()
        assert a.result(timeout=8) == "OK"
        assert b.result(timeout=8) == "CONFLICT"
    with client.app.state.session_factory() as session:
        document = session.get(SourceDocument, document_id)
        assert (document is not None and document.status == "AVAILABLE") == (first == "confirm")


def test_requirement_citation_is_append_only_and_composite_fk_blocks_other_project(client):
    from uuid import uuid4

    from app.db.models import RequirementDocumentCitation

    engine = _target(client)
    project = create_project(client)["id"]
    _, draft, _, _ = import_pdf(client, project)
    requirement = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "Documented requirement",
            "description": "Requires a real uploaded file.",
            "type": "FUNCTIONAL",
            "source_document_id": draft["document_id"],
        },
    ).json()["data"]
    with client.app.state.session_factory() as session:
        citation = session.scalar(
            select(RequirementDocumentCitation).where(
                RequirementDocumentCitation.requirement_id == UUID(requirement["id"]),
            )
        )
        identifier, actor = citation.id, citation.created_by_id
    for sql in (
        "UPDATE requirement_document_citations SET created_at=now() WHERE id=:id",
        "DELETE FROM requirement_document_citations WHERE id=:id",
    ):
        with pytest.raises(DBAPIError) as err, engine.begin() as connection:
            connection.execute(text(sql), {"id": identifier})
        assert_postgres_error(err.value, sqlstate="23514")
    other = create_project(client, "Separate source project")["id"]
    target = client.post(
        f"/api/v1/projects/{other}/requirements",
        json={
            "title": "Other requirement",
            "description": "Another Project.",
            "type": "FUNCTIONAL",
        },
    ).json()["data"]
    with pytest.raises(DBAPIError) as err, engine.begin() as connection:
        connection.execute(
            text("""INSERT INTO requirement_document_citations
          (id,project_id,requirement_id,document_id,created_by_id,created_at)
          VALUES (:id,:project,:requirement,:document,:actor,now())"""),
            {
                "id": uuid4(),
                "project": other,
                "requirement": target["id"],
                "document": draft["document_id"],
                "actor": actor,
            },
        )
    assert_postgres_error(err.value, sqlstate="23503", constraint="fk_citation_document_project")
