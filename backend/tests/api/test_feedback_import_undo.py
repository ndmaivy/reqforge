from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.db.models import (
    AnalysisRun,
    Feedback,
    FeedbackImportBatch,
    FeedbackNeedLink,
    FeedbackSimilarityLink,
    RequirementBaseline,
    UserNeed,
)
from app.db.models.enums import AnalysisStatus, AnalysisType
from app.modules.feedback.import_batches import ImportBatchService
from app.modules.feedback.service import FeedbackService
from tests.api.import_helpers import confirmed_import
from tests.api.test_analysis_duplicates import dispatch, start, stop_worker
from tests.api.test_projects_feedback import create_project
from tests.api.test_validation_evidence import _create_requirement, _start_validation


def import_rows(client, project, name="survey.csv", count=2):
    content = "content,source\n" + "Google login requested,SURVEY\n" * count
    result = confirmed_import(
        client,
        f"/api/v1/projects/{project}/feedback/import",
        files={"file": (name, content.encode(), "text/csv")},
    )
    assert result.status_code == 201
    return result.json()["data"]


def batch_path(project, batch):
    return f"/api/v1/projects/{project}/feedback/import-batches/{batch}"


def test_undo_only_second_import_keeps_first_manual_feedback_and_audit(client):
    project = create_project(client)["id"]
    first = import_rows(client, project, "survey_A.csv", 20)
    second = import_rows(client, project, "survey_B.csv", 15)
    manual = client.post(f"/api/v1/projects/{project}/feedback", json={"content": "Manual"}).json()[
        "data"
    ]
    assert manual["import_batch_id"] is None
    path = batch_path(project, second["import_batch_id"])
    before = client.get(path).json()["data"]
    owner = client.get("/api/v1/auth/me").json()["data"]["id"]
    assert before["filename"] == "survey_B.csv" and before["imported_by_id"] == owner
    assert before["imported_count"] == 15 and set(before["feedback_ids"]) == set(
        second["feedback_ids"]
    )
    assert before["created_at"] and before["status"] == "ACTIVE"
    result = client.post(path + "/undo")
    assert result.status_code == 200
    after = result.json()["data"]
    assert after["status"] == "UNDONE" and after["undone_by_id"] == owner and after["undone_at"]
    for field in ("filename", "created_at", "imported_by_id", "feedback_ids", "imported_count"):
        assert after[field] == before[field]
    assert client.post(path + "/undo").status_code == 409
    rows = client.get(f"/api/v1/projects/{project}/feedback", params={"page_size": 100}).json()[
        "data"
    ]
    assert {row["id"] for row in rows} == set(first["feedback_ids"]) | {manual["id"]}
    batches = client.get(f"/api/v1/projects/{project}/feedback/import-batches").json()["data"]
    assert [row["filename"] for row in batches] == ["survey_B.csv", "survey_A.csv"]
    assert (
        client.get(batch_path(project, first["import_batch_id"])).json()["data"]["status"]
        == "ACTIVE"
    )


@pytest.mark.parametrize("state", ["pending", "failed", "completed", "archived"])
def test_analysis_or_archived_batch_is_never_deleted(client, state):
    stop_worker(client)
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    identifier = batch["feedback_ids"][0]
    if state == "archived":
        assert (
            client.post(f"/api/v1/projects/{project}/feedback/{identifier}/archive").status_code
            == 200
        )
    else:
        run_id = start(client, project, "feedback", identifier).json()["data"]["analysis_run_id"]
        if state == "failed":
            with client.app.state.session_factory() as session:
                session.get(AnalysisRun, UUID(run_id)).status = AnalysisStatus.FAILED
                session.commit()
        elif state == "completed":
            dispatch(client, run_id)
    path = batch_path(project, batch["import_batch_id"])
    before = client.get(path).json()["data"]
    response = client.post(path + "/undo")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IMPORT_UNDO_BLOCKED"
    assert client.get(path).json()["data"] == before
    assert all(
        client.get(f"/api/v1/projects/{project}/feedback/{item}").status_code == 200
        for item in batch["feedback_ids"]
    )


def test_new_feedback_with_direct_need_dependency_is_protected(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    with client.app.state.session_factory() as session:
        need = UserNeed(project_id=UUID(project), title="Need", description="Need")
        session.add(need)
        session.flush()
        session.add(FeedbackNeedLink(need_id=need.id, feedback_id=UUID(batch["feedback_ids"][0])))
        session.commit()
    response = client.post(batch_path(project, batch["import_batch_id"]) + "/undo")
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "dependent_data"


def test_independent_validation_of_new_feedback_blocks_undo_even_when_irrelevant(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project, count=1)
    requirement = _create_requirement(client, project)
    accepted = _start_validation(client, project, requirement)
    assert accepted["status"] == "COMPLETED"
    feedback = client.get(f"/api/v1/projects/{project}/feedback/{batch['feedback_ids'][0]}").json()[
        "data"
    ]
    assert feedback["status"] == "NEW"
    detail = client.get(f"/api/v1/projects/{project}/requirements/{requirement}").json()["data"]
    evidence = deepcopy(detail["validation_evidence"])
    assert evidence
    response = client.post(batch_path(project, batch["import_batch_id"]) + "/undo")
    assert response.status_code == 409
    assert (
        client.get(f"/api/v1/projects/{project}/requirements/{requirement}").json()["data"][
            "validation_evidence"
        ]
        == evidence
    )


@pytest.mark.parametrize("snapshot", [{"requirement_id": str(uuid4())}, {"context": {}}])
def test_unknown_legacy_history_fails_closed(client, snapshot):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    with client.app.state.session_factory() as session:
        run = AnalysisRun(
            project_id=UUID(project),
            analysis_type=AnalysisType.REQUIREMENT_VALIDATION,
            idempotency_key=str(uuid4()),
            status=AnalysisStatus.FAILED,
            input_snapshot=snapshot,
        )
        session.add(run)
        session.commit()
    response = client.post(batch_path(project, batch["import_batch_id"]) + "/undo")
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "unverifiable_history"


def test_import_invalid_row_and_database_failure_leave_no_ghost_batch(client):
    project = create_project(client)["id"]
    path = f"/api/v1/projects/{project}/feedback/import"
    invalid = confirmed_import(
        client,
        path,
        files={"file": ("bad.csv", b"content,source\nvalid,SURVEY\n ,SUPPORT\n", "text/csv")},
    )
    assert invalid.status_code == 422
    with client.app.state.session_factory() as session:
        user_id = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])

        def fail():
            session.flush()
            raise RuntimeError("controlled failure after inserting rows")

        with patch.object(session, "commit", side_effect=fail), pytest.raises(RuntimeError):
            FeedbackService(session).import_file(
                UUID(project), "failed.csv", b"content\nrow one\nrow two\n", user_id
            )
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 0
        assert session.scalar(select(func.count()).select_from(Feedback)) == 0


def test_undo_rollback_restores_records_and_active_batch(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    path = batch_path(project, batch["import_batch_id"])
    before = client.get(path).json()["data"]
    with client.app.state.session_factory() as session:

        def fail():
            session.flush()
            raise RuntimeError("failure after deleting feedback and changing batch")

        with patch.object(session, "commit", side_effect=fail), pytest.raises(RuntimeError):
            ImportBatchService(session).undo(
                UUID(project), UUID(batch["import_batch_id"]), UUID(before["imported_by_id"])
            )
    assert client.get(path).json()["data"] == before
    assert all(
        client.get(f"/api/v1/projects/{project}/feedback/{identifier}").status_code == 200
        for identifier in batch["feedback_ids"]
    )


def test_batch_authorization_scope_and_legacy_cannot_acquire_batch(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    other = create_project(client)["id"]
    assert client.get(batch_path(other, batch["import_batch_id"])).status_code == 404
    assert client.post(batch_path(other, batch["import_batch_id"]) + "/undo").status_code == 404
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Viewer",
            "email": "undo-viewer@example.test",
            "password": "viewer-test-password",
        },
    ).json()["data"]
    client.post(
        f"/api/v1/projects/{project}/members",
        json={"email": "undo-viewer@example.test", "role": "VIEWER"},
    )
    headers = {"Authorization": "Bearer " + registered["access_token"]}
    assert (
        client.get(batch_path(project, batch["import_batch_id"]), headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            batch_path(project, batch["import_batch_id"]) + "/undo", headers=headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            batch_path(project, batch["import_batch_id"]) + "/undo",
            headers={"Authorization": "Bearer invalid"},
        ).status_code
        == 401
    )
    legacy = client.post(
        f"/api/v1/projects/{project}/feedback", json={"content": "Legacy/manual"}
    ).json()["data"]
    assert legacy["import_batch_id"] is None
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{legacy['id']}",
            json={"import_batch_id": batch["import_batch_id"]},
        ).status_code
        == 422
    )


def test_missing_or_reassigned_membership_refuses_whole_undo(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    identifier = batch["feedback_ids"][0]
    assert client.delete(f"/api/v1/projects/{project}/feedback/{identifier}").status_code == 204
    response = client.post(batch_path(project, batch["import_batch_id"]) + "/undo")
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "membership_changed"


def test_batch_metadata_cannot_be_edited_or_deleted(client):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    with client.app.state.session_factory() as session:
        row = session.get(FeedbackImportBatch, UUID(batch["import_batch_id"]))
        row.filename = "changed.csv"
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()
        session.delete(row)
        with pytest.raises(ValueError, match="cannot be deleted"):
            session.commit()
        session.rollback()


def test_xlsx_batch_filename_membership_and_paginated_history(client):
    project = create_project(client)["id"]
    workbook = Workbook()
    workbook.active.append(["content", "source"])
    workbook.active.append(["Excel feedback", "SURVEY"])
    output = BytesIO()
    workbook.save(output)
    response = confirmed_import(
        client,
        f"/api/v1/projects/{project}/feedback/import",
        files={"file": ("folder\\survey.xlsx", output.getvalue(), "application/octet-stream")},
    )
    assert response.status_code == 201
    first = response.json()["data"]
    second = import_rows(client, project, "second.csv")
    path = f"/api/v1/projects/{project}/feedback/import-batches"
    page = client.get(path, params={"page": 2, "page_size": 1}).json()
    assert page["meta"] == {"page": 2, "page_size": 1, "total": 2}
    assert page["data"][0]["filename"] == "survey.xlsx"
    assert page["data"][0]["id"] == first["import_batch_id"]
    assert client.get(path, params={"page": 0}).status_code == 422
    assert client.get(batch_path(project, uuid4())).status_code == 404
    assert client.post(batch_path(project, second["import_batch_id"]) + "/undo").status_code == 200


@pytest.mark.parametrize("history", ["snapshot", "similarity", "failed_output"])
def test_indirect_history_and_cascade_dependencies_are_not_deleted(client, history):
    project = create_project(client)["id"]
    batch = import_rows(client, project)
    identifiers = batch["feedback_ids"]
    with client.app.state.session_factory() as session:
        if history == "snapshot":
            session.add(
                RequirementBaseline(
                    project_id=UUID(project),
                    version=1,
                    name="Saved report",
                    snapshot={"evidence": [{"feedback_id": identifiers[0]}]},
                )
            )
        elif history == "similarity":
            low, high = sorted(UUID(item) for item in identifiers)
            session.add(FeedbackSimilarityLink(feedback_low_id=low, feedback_high_id=high, score=1))
        else:
            session.add(
                AnalysisRun(
                    project_id=UUID(project),
                    analysis_type=AnalysisType.FEEDBACK_ANALYSIS,
                    status=AnalysisStatus.FAILED,
                    idempotency_key=str(uuid4()),
                    input_snapshot={"feedback_ids": []},
                    output_json={"feedback_id": identifiers[0]},
                )
            )
        session.commit()
    response = client.post(batch_path(project, batch["import_batch_id"]) + "/undo")
    assert response.status_code == 409
    assert (
        response.json()["error"]["details"]["reason"]
        == {
            "snapshot": "historical_reference",
            "similarity": "dependent_data",
            "failed_output": "analysis_history",
        }[history]
    )
    for identifier in identifiers:
        assert client.get(f"/api/v1/projects/{project}/feedback/{identifier}").status_code == 200
