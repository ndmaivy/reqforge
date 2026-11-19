"""IMP-03: read saved provenance without guessing origin or physical file row numbers."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import Feedback, FeedbackImportBatch, ReviewDecisionEvent
from tests.api.import_helpers import confirmed_import
from tests.api.test_feedback_import_undo import batch_path, import_rows
from tests.api.test_projects_feedback import create_project


def detail(client, project, identifier, **kwargs):
    return client.get(f"/api/v1/projects/{project}/feedback/{identifier}", **kwargs)


def test_each_file_has_its_own_origin_and_import_time_is_not_feedback_creation_time(client):
    project = create_project(client)["id"]
    first = import_rows(client, project, "survey_A.csv", 2)
    second = import_rows(client, project, "survey_B.csv", 1)
    with client.app.state.session_factory() as session:
        item = session.get(Feedback, UUID(first["feedback_ids"][0]))
        item.created_at = datetime(2000, 1, 1, tzinfo=UTC)
        session.commit()
    for batch in (first, second):
        metadata = client.get(batch_path(project, batch["import_batch_id"])).json()["data"]
        for position, identifier in enumerate(batch["feedback_ids"], 1):
            data = detail(client, project, identifier).json()["data"]
            assert data["origin"]["kind"] == "FILE_IMPORT"
            assert data["origin"]["batch_position"] == position
            origin = data["origin"]["import_batch"]
            for key in (
                "id",
                "filename",
                "created_at",
                "imported_by_id",
                "imported_count",
                "status",
            ):
                assert origin[key] == metadata[key]
            assert "feedback_ids" not in origin  # Do not copy the entire manifest into each detail.
    data = detail(client, project, first["feedback_ids"][0]).json()["data"]
    assert data["created_at"].startswith("2000-")
    assert data["origin"]["import_batch"]["created_at"] != data["created_at"]


def test_position_is_accepted_import_order_not_physical_csv_row(client):
    project = create_project(client)["id"]
    content = b"content,source\nFirst,SURVEY\n\nSecond,SURVEY\n ,\nThird,SURVEY\n"
    imported = confirmed_import(
        client,
        f"/api/v1/projects/{project}/feedback/import",
        files={
            "file": ("with-empty-rows.csv", content, "text/csv"),
        },
    )
    assert imported.status_code == 201
    batch = imported.json()["data"]
    assert batch["imported_count"] == 3
    for position, identifier in enumerate(batch["feedback_ids"], 1):
        origin = detail(client, project, identifier).json()["data"]["origin"]
        assert origin["batch_position"] == position
        assert "file_row_number" not in origin


@pytest.mark.parametrize("source", [None, "Manual Record", "survey_A.csv"])
def test_manual_creator_is_distinct_from_unknown_legacy_and_source_labels_are_not_proof(
    client, source
):
    project = create_project(client)["id"]
    manual = client.post(
        f"/api/v1/projects/{project}/feedback",
        json={
            "content": "Entered manually",
            "source": source,
        },
    ).json()["data"]
    assert manual["origin"] == {
        "kind": "MANUAL",
        "import_batch": None,
        "batch_position": None,
        "location": None,
        "extracted_content": None,
        "was_edited": None,
    }
    with client.app.state.session_factory() as session:
        legacy = Feedback(project_id=UUID(project), content="Legacy", source=source)
        session.add(legacy)
        session.commit()
        identifier = str(legacy.id)
    legacy = detail(client, project, identifier).json()["data"]
    assert legacy["origin"] == {
        "kind": "UNKNOWN",
        "import_batch": None,
        "batch_position": None,
        "location": None,
        "extracted_content": None,
        "was_edited": None,
    }
    assert legacy["import_batch_id"] is None
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{identifier}",
            json={
                "origin": {"kind": "MANUAL"},
            },
        ).status_code
        == 422
    )


def test_public_form_is_not_manual_and_no_public_token_or_submission_key_is_exposed(client):
    project = create_project(client)["id"]
    created = client.post(
        f"/api/v1/projects/{project}/public-feedback-form", json={"title": "Test form"}
    )
    assert created.status_code == 201
    token = created.json()["data"]["token"]
    response = client.post(
        f"/api/v1/public/feedback/{token}",
        json={
            "content": "Public form submission",
            "submission_key": "private-submission-key",
        },
    )
    assert response.status_code == 201
    identifier = response.json()["data"]["receipt_id"]
    data = detail(client, project, identifier).json()["data"]
    assert data["origin"]["kind"] == "PUBLIC_FORM"
    assert data["submitted_by_id"] is None and data["origin"]["import_batch"] is None
    assert token not in str(data["origin"]) and "private-submission-key" not in str(data)
    with client.app.state.session_factory() as session:
        item = session.get(Feedback, UUID(identifier))
        item.public_form_id = None  # Lost FK does not erase the retained submission marker.
        session.commit()
    assert detail(client, project, identifier).json()["data"]["origin"]["kind"] == "PUBLIC_FORM"


def test_edit_and_archive_keep_origin_and_do_not_create_history(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=1)
    identifier = batch["feedback_ids"][0]
    before = deepcopy(detail(client, project, identifier).json()["data"]["origin"])
    root = f"/api/v1/projects/{project}/feedback/{identifier}"
    updated = client.patch(root, json={"content": "Edited current feedback"})
    assert updated.status_code == 200 and updated.json()["data"]["origin"] == before
    archived = client.post(root + "/archive")
    assert archived.status_code == 200 and archived.json()["data"]["origin"] == before
    assert detail(client, project, identifier).json()["data"]["origin"] == before
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ReviewDecisionEvent)) == 0
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 1


def test_viewer_reads_origin_but_other_projects_and_nonmembers_cannot(client):
    project = create_project(client)["id"]
    other = create_project(client)["id"]
    batch = import_rows(client, project, count=1)
    identifier = batch["feedback_ids"][0]
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Origin Viewer",
            "email": "origin-viewer@example.test",
            "password": "test-origin-password",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + registered["access_token"]}
    assert detail(client, project, identifier, headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={
                "email": "origin-viewer@example.test",
                "role": "VIEWER",
            },
        ).status_code
        == 201
    )
    visible = detail(client, project, identifier, headers=headers).json()["data"]
    assert visible["origin"]["kind"] == "FILE_IMPORT"
    batch_id = visible["origin"]["import_batch"]["id"]
    assert batch_id == batch["import_batch_id"]
    linked = client.get(batch_path(project, batch_id), headers=headers)
    assert linked.status_code == 200
    assert linked.json()["data"]["feedback_ids"] == [identifier]
    assert linked.json()["data"]["filename"] == visible["origin"]["import_batch"]["filename"]
    root = f"/api/v1/projects/{project}/feedback/{identifier}"
    assert (
        client.patch(root, json={"content": "Forbidden edit"}, headers=headers).status_code == 403
    )
    assert client.post(root + "/archive", headers=headers).status_code == 403
    assert client.delete(root, headers=headers).status_code == 403
    assert client.post(batch_path(project, batch_id) + "/undo", headers=headers).status_code == 403
    assert detail(client, project, identifier, headers=headers).json()["data"] == visible
    assert detail(client, other, identifier).status_code == 404
    assert detail(client, other, identifier, headers=headers).status_code == 404
    assert (
        detail(client, project, identifier, headers={"Authorization": "Bearer invalid"}).status_code
        == 401
    )


def test_undone_feedback_cannot_return_origin_or_deleted_content(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=1)
    identifier = batch["feedback_ids"][0]
    assert client.post(batch_path(project, batch["import_batch_id"]) + "/undo").status_code == 200
    assert detail(client, project, identifier).status_code == 404
    history = client.get(batch_path(project, batch["import_batch_id"]) + "/feedback").json()["data"]
    assert history == [{"feedback_id": identifier, "feedback": None}]


def test_missing_manifest_membership_is_unknown_not_a_guessed_manual_origin(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=1)
    owner = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    with client.app.state.session_factory() as session:
        row = Feedback(
            project_id=UUID(project),
            content="Not in original import manifest",
            import_batch_id=UUID(batch["import_batch_id"]),
            submitted_by_id=owner,
        )
        session.add(row)
        session.commit()
        identifier = str(row.id)
    assert detail(client, project, identifier).json()["data"]["origin"] == {
        "kind": "UNKNOWN",
        "import_batch": None,
        "batch_position": None,
        "location": None,
        "extracted_content": None,
        "was_edited": None,
    }


@pytest.mark.parametrize("marker", ["", "   "])
def test_blank_legacy_submission_marker_does_not_prove_a_source(client, marker):
    project = create_project(client)["id"]
    with client.app.state.session_factory() as session:
        row = Feedback(
            project_id=UUID(project), content="Unknown legacy origin", public_submission_key=marker
        )
        session.add(row)
        session.commit()
        identifier = str(row.id)
    assert detail(client, project, identifier).json()["data"]["origin"]["kind"] == "UNKNOWN"
