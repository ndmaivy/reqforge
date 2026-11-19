"""IMP-02 read APIs. SQLite/mock fixtures only unless a guarded disposable PG is explicit."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.models import Feedback, FeedbackImportBatch
from tests.api.test_feedback_import_undo import batch_path, import_rows
from tests.api.test_projects_feedback import create_project


def members_path(project, batch):
    return batch_path(project, batch) + "/feedback"


def test_details_keep_each_upload_independent_even_when_filenames_match(client):
    project = create_project(client)["id"]
    first = import_rows(client, project, "survey.csv", 3)
    second = import_rows(client, project, "survey.csv", 2)
    owner = client.get("/api/v1/auth/me").json()["data"]["id"]
    assert first["import_batch_id"] != second["import_batch_id"]
    batches = client.get(f"/api/v1/projects/{project}/feedback/import-batches").json()["data"]
    assert [item["id"] for item in batches] == [second["import_batch_id"], first["import_batch_id"]]
    for item, batch in ((batches[0], second), (batches[1], first)):
        assert item["filename"] == "survey.csv" and item["imported_by_id"] == owner
        assert item["created_at"] and item["imported_count"] == len(batch["feedback_ids"])
        detail = client.get(batch_path(project, batch["import_batch_id"])).json()["data"]
        assert detail["feedback_ids"] == batch["feedback_ids"]
        page = client.get(members_path(project, batch["import_batch_id"])).json()
        assert [row["feedback_id"] for row in page["data"]] == batch["feedback_ids"]
        for row in page["data"]:
            assert row["feedback"]["content"] == "Google login requested"
            assert row["feedback"]["status"] == "NEW"
            assert row["feedback"]["import_batch_id"] == batch["import_batch_id"]
            assert row["feedback"]["project_id"] == project


def test_undo_retains_original_member_ids_and_other_batch_history(client):
    project = create_project(client)["id"]
    first = import_rows(client, project, "first.csv", 3)
    second = import_rows(client, project, "second.csv", 2)
    untouched = client.get(batch_path(project, first["import_batch_id"])).json()
    original = client.get(batch_path(project, second["import_batch_id"])).json()["data"]
    assert client.post(batch_path(project, second["import_batch_id"]) + "/undo").status_code == 200
    detail = client.get(batch_path(project, second["import_batch_id"])).json()["data"]
    assert detail["status"] == "UNDONE" and detail["undone_at"] and detail["undone_by_id"]
    for field in ("filename", "imported_count", "imported_by_id", "created_at", "feedback_ids"):
        assert detail[field] == original[field]
    page = client.get(members_path(project, second["import_batch_id"])).json()
    assert page["meta"]["total"] == 2
    assert page["data"] == [
        {"feedback_id": identifier, "feedback": None} for identifier in second["feedback_ids"]
    ]
    assert client.get(batch_path(project, first["import_batch_id"])).json() == untouched
    assert all(
        row["feedback"] is not None
        for row in client.get(members_path(project, first["import_batch_id"])).json()["data"]
    )


def test_members_are_live_and_missing_rows_do_not_disappear_from_original_membership(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=2)
    first, second = batch["feedback_ids"]
    root = f"/api/v1/projects/{project}/feedback"
    assert (
        client.patch(root + "/" + first, json={"content": "Edited current content"}).status_code
        == 200
    )
    assert client.post(root + "/" + first + "/archive").status_code == 200
    assert client.delete(root + "/" + second).status_code == 204
    page = client.get(members_path(project, batch["import_batch_id"])).json()
    assert page["meta"]["total"] == 2
    assert page["data"][0]["feedback"]["content"] == "Edited current content"
    assert page["data"][0]["feedback"]["status"] == "ARCHIVED"
    assert page["data"][1] == {"feedback_id": second, "feedback": None}


def test_member_pagination_uses_file_order_and_history_uses_stable_newest_order(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=3)
    path = members_path(project, batch["import_batch_id"])
    for page, identifier in enumerate(batch["feedback_ids"], 1):
        response = client.get(path, params={"page": page, "page_size": 1}).json()
        assert response["meta"] == {"page": page, "page_size": 1, "total": 3}
        assert [item["feedback_id"] for item in response["data"]] == [identifier]
    assert client.get(path, params={"page": 4, "page_size": 1}).json()["data"] == []
    assert client.get(path, params={"page": 0}).status_code == 422
    assert client.get(path, params={"page_size": 101}).status_code == 422
    owner = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    # Valid independent batch records sharing an exact timestamp exercise the UUID tie-break.
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    batch_ids = sorted([uuid4(), uuid4()])
    with client.app.state.session_factory() as session:
        for batch_id in batch_ids:
            feedback_id = uuid4()
            session.add(
                FeedbackImportBatch(
                    id=batch_id,
                    project_id=UUID(project),
                    filename="same-time.csv",
                    imported_by_id=owner,
                    imported_count=1,
                    feedback_ids=[str(feedback_id)],
                    created_at=timestamp,
                )
            )
            session.flush()
            session.add(
                Feedback(
                    id=feedback_id,
                    project_id=UUID(project),
                    import_batch_id=batch_id,
                    content="Tie row",
                )
            )
        session.commit()
    result = client.get(f"/api/v1/projects/{project}/feedback/import-batches").json()["data"]
    assert [row["id"] for row in result][-2:] == [str(item) for item in reversed(batch_ids)]


def test_viewer_can_read_details_and_members_but_cross_project_and_nonmember_are_denied(client):
    project = create_project(client)["id"]
    other = create_project(client)["id"]
    batch = import_rows(client, project)
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "History Viewer",
            "email": "history-viewer@example.test",
            "password": "test-history-password",
        },
    ).json()["data"]
    client.post(
        f"/api/v1/projects/{project}/members",
        json={
            "email": "history-viewer@example.test",
            "role": "VIEWER",
        },
    )
    headers = {"Authorization": "Bearer " + registration["access_token"]}
    for path in (
        batch_path(project, batch["import_batch_id"]),
        members_path(project, batch["import_batch_id"]),
    ):
        assert client.get(path, headers=headers).status_code == 200
    assert client.get(members_path(other, batch["import_batch_id"])).status_code == 404
    assert (
        client.get(members_path(other, batch["import_batch_id"]), headers=headers).status_code
        == 404
    )
    assert client.get(members_path(project, uuid4())).status_code == 404
    assert (
        client.get(
            members_path(project, batch["import_batch_id"]),
            headers={"Authorization": "Bearer invalid"},
        ).status_code
        == 401
    )


def test_batch_manifest_cannot_expose_another_project_or_another_batch_feedback(client):
    project = create_project(client)["id"]
    other = create_project(client)["id"]
    first = import_rows(client, project, "first.csv", 1)
    foreign = import_rows(client, other, "foreign.csv", 1)
    owner = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    with client.app.state.session_factory() as session:
        # Simulate inconsistent metadata at insertion, without changing immutable existing batches.
        invalid = FeedbackImportBatch(
            project_id=UUID(project),
            filename="inconsistent.csv",
            imported_by_id=owner,
            imported_count=2,
            feedback_ids=first["feedback_ids"] + foreign["feedback_ids"],
        )
        session.add(invalid)
        session.commit()
        identifier = str(invalid.id)
    response = client.get(members_path(project, identifier)).json()["data"]
    assert len(response) == 2 and all(item["feedback"] is None for item in response)


def test_manual_and_legacy_feedback_have_no_guessed_import_origin(client):
    project = create_project(client)["id"]
    client.post(f"/api/v1/projects/{project}/feedback", json={"content": "Manual feedback"})
    with client.app.state.session_factory() as session:
        session.add(Feedback(project_id=UUID(project), content="Legacy feedback"))
        session.commit()
        assert all(item.import_batch_id is None for item in session.scalars(select(Feedback)))
    history = client.get(f"/api/v1/projects/{project}/feedback/import-batches").json()
    assert history["data"] == [] and history["meta"]["total"] == 0
