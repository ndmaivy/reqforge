"""CON-03 read-only management; no real AI or database unless explicitly guarded."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import (
    Feedback,
    FeedbackConflictReviewEvent,
    FeedbackExclusion,
    ReviewDecisionEvent,
)
from app.db.models.enums import FeedbackStatus
from tests.api.import_helpers import confirmed_import
from tests.api.test_conflict_review import apply, root, setup_pair
from tests.api.test_feedback_contradictions import record
from tests.api.test_projects_feedback import create_project


def path(project, feedback=None):
    return f"/api/v1/projects/{project}/feedback/exclusions" + (f"/{feedback}" if feedback else "")


@pytest.mark.parametrize("choice,index", [("KEEP_A_EXCLUDE_B", 1), ("KEEP_B_EXCLUDE_A", 0)])
def test_exclusion_list_and_detail_keep_real_decision_and_provenance(client, choice, index):
    project, rows = setup_pair(client)
    response = apply(client, project, rows, choice).json()["data"]
    original = deepcopy(response["latest_event"])
    listed = client.get(path(project)).json()
    assert listed["meta"] == {"page": 1, "page_size": 20, "total": 1}
    row = listed["data"][0]
    assert row["feedback_id"] == rows[index]["id"]
    assert row["kept_feedback"]["id"] == rows[1 - index]["id"]
    assert row["feedback_snapshot"]["content"] == rows[index]["content"]
    assert row["review_note"] == original["review_note"]
    assert row["event_id"] == original["id"] and row["case_id"] == response["case_id"]
    assert row["reviewer_id"] == original["reviewer_id"]
    assert row["reviewer_name"] == "Test User" and row["decided_at"]
    assert row["feedback"]["status"] == "NEW" and row["resolution"] == choice
    assert client.get(path(project, row["feedback_id"])).json()["data"] == row
    assert client.get(path(project, rows[1 - index]["id"])).status_code == 404
    assert client.get(root(project) + f"/{row['case_id']}").json()["data"][0] == original
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Feedback)) == 2
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 1
        assert session.scalar(select(func.count()).select_from(ReviewDecisionEvent)) == 0


def test_clarification_archive_and_normal_feedback_are_not_exclusions(client):
    project, rows = setup_pair(client)
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 200
    archived = record(client, project, "Tăng tốc báo cáo")
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{archived['id']}/archive").status_code
        == 200
    )
    assert client.get(path(project)).json()["data"] == []
    for row in [*rows, archived]:
        assert client.get(path(project, row["id"])).status_code == 404


def test_snapshot_content_and_import_origin_are_not_replaced_with_live_content(client):
    project = create_project(client)["id"]
    items = []
    for name, content in [
        ("A.csv", "Cho phép đăng nhập bằng Google."),
        ("B.csv", "Không cho phép đăng nhập bằng Google."),
    ]:
        response = confirmed_import(
            client,
            f"/api/v1/projects/{project}/feedback/import",
            files={"file": (name, f"content\n{content}\n".encode(), "text/csv")},
        )
        assert response.status_code == 201
        identifier = response.json()["data"]["feedback_ids"][0]
        items.append(client.get(f"/api/v1/projects/{project}/feedback/{identifier}").json()["data"])
    rows = sorted(items, key=lambda r: r["id"])
    event = apply(client, project, rows).json()["data"]["latest_event"]
    saved = client.get(path(project)).json()["data"][0]
    for snap in [saved["feedback_snapshot"], saved["kept_feedback_snapshot"]]:
        origin = snap["origin"]
        assert origin["kind"] == "FILE_IMPORT" and origin["batch_position"] == 1
        source = next(item for item in items if item["id"] == snap["id"])
        assert origin == source["origin"]
    kept = saved["kept_feedback"]["id"]
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{kept}",
            json={"content": "Nội dung hiện tại khác"},
        ).status_code
        == 200
    )
    current = client.get(path(project, saved["feedback_id"])).json()["data"]
    assert current["kept_feedback"]["content"] == "Nội dung hiện tại khác"
    assert current["kept_feedback_snapshot"] == saved["kept_feedback_snapshot"]
    history = client.get(root(project) + f"/{saved['case_id']}").json()["data"]
    assert history[0] == event
    assert (
        client.post(
            f"/api/v1/projects/{project}/feedback/import-batches/"
            f"{saved['feedback']['import_batch_id']}/undo",
        ).status_code
        == 409
    )


def test_project_scoping_viewer_and_no_mutation_endpoints(client):
    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    other = create_project(client)["id"]
    excluded = rows[1]["id"]
    assert client.get(path(other)).json()["data"] == []
    assert client.get(path(other, excluded)).status_code == 404
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": "excluded-viewer@example.test",
            "full_name": "Viewer",
            "password": "test-password-123",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + registered["access_token"]}
    assert client.get(path(project), headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={
                "email": "excluded-viewer@example.test",
                "role": "VIEWER",
            },
        ).status_code
        == 201
    )
    assert client.get(path(project), headers=headers).status_code == 200
    assert client.get(path(project, excluded), headers=headers).status_code == 200
    for method in [client.patch, client.delete, client.post]:
        assert method(path(project, excluded), headers=headers).status_code == 405
    assert client.get(path(project, str(uuid4())), headers=headers).status_code == 404


def test_pagination_reviewer_and_aware_day_filters_before_pagination(client):
    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    # A second independent pair in the same Project.
    second = sorted(
        [
            record(client, project, text)
            for text in (
                "Bật thông báo.",
                "Tắt thông báo.",
            )
        ],
        key=lambda r: r["id"],
    )
    assert apply(client, project, second).status_code == 200
    all_rows = client.get(path(project)).json()["data"]
    assert len(all_rows) == 2
    for page, expected in enumerate(all_rows, 1):
        result = client.get(path(project), params={"page": page, "page_size": 1}).json()
        assert result["meta"]["total"] == 2 and result["data"] == [expected]
    assert client.get(path(project), params={"reviewer_id": str(uuid4())}).json()["data"] == []
    first = all_rows[0]
    instant = datetime.fromisoformat(first["decided_at"])
    boundary = (instant + timedelta(microseconds=1)).astimezone(UTC).isoformat()
    assert client.get(path(project), params={"decided_from": boundary}).json()["data"] == []
    result = client.get(
        path(project),
        params={
            "decided_from": instant.isoformat(),
            "decided_before": boundary,
            "reviewer_id": first["reviewer_id"],
            "page_size": 1,
        },
    ).json()
    same_time = sum(row["decided_at"] == first["decided_at"] for row in all_rows)
    assert result["meta"]["total"] == same_time
    assert result["data"][0]["event_id"] == first["event_id"]
    offset = instant.astimezone(timezone(timedelta(hours=7))).isoformat()
    assert (
        client.get(path(project), params={"decided_from": offset}).json()["meta"]["total"]
        == same_time
    )
    assert (
        len(
            client.get(path(project), params={"decided_before": instant.isoformat()}).json()["data"]
        )
        == len(all_rows) - same_time
    )
    for params in [
        {"decided_from": "2026-01-01"},
        {"reviewer_id": "invalid"},
        {"decided_from": boundary, "decided_before": instant.isoformat()},
        {"page": 0},
        {"page_size": 101},
    ]:
        assert client.get(path(project), params=params).status_code == 422


def test_corrupt_snapshot_reports_conflict_without_repairing_history(client):
    if client.app.state.engine.dialect.name != "sqlite":
        pytest.skip("Corruption injection uses SQLite; PostgreSQL correctly forbids event UPDATE")
    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    with client.app.state.session_factory() as session:
        event = session.scalar(select(FeedbackConflictReviewEvent))
        event.snapshot = {"feedback": []}
        session.commit()
    assert client.get(path(project)).status_code == 409
    assert client.get(path(project, rows[1]["id"])).status_code == 409
    with client.app.state.session_factory() as session:
        assert session.scalar(select(FeedbackConflictReviewEvent)).snapshot == {"feedback": []}
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 1
        assert session.get(Feedback, UUID(rows[1]["id"])).status == FeedbackStatus.NEW


@pytest.mark.parametrize("choice,index", [("KEEP_A_EXCLUDE_B", 1), ("KEEP_B_EXCLUDE_A", 0)])
def test_clarification_then_keep_lists_active_exclusion_not_previous_decision(
    client, choice, index
):
    project, rows = setup_pair(client)
    clarification = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert clarification.status_code == 200
    previous = deepcopy(clarification.json()["data"]["latest_event"])
    kept = apply(client, project, rows, choice)
    assert kept.status_code == 200
    saved = deepcopy(kept.json()["data"]["latest_event"])
    assert saved["sequence"] == 2 and previous["sequence"] == 1
    result = client.get(path(project), params={"page": 1, "page_size": 1})
    assert result.status_code == 200
    assert result.json()["meta"]["total"] == 1
    exclusion = result.json()["data"][0]
    assert exclusion["feedback_id"] == rows[index]["id"]
    assert exclusion["event_id"] == saved["id"]
    history = client.get(root(project) + f"/{exclusion['case_id']}").json()["data"]
    assert history == [saved, previous]
    assert client.get(path(project, rows[index]["id"])).json()["data"] == exclusion


def test_keep_then_clarification_cannot_restore_or_hide_existing_exclusion(client):
    project, rows = setup_pair(client)
    decision = apply(client, project, rows)
    assert decision.status_code == 200
    event = deepcopy(decision.json()["data"]["latest_event"])
    before = client.get(path(project)).json()
    # Same resolved case remains terminal; this must not create a restoration decision.
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 409
    assert client.get(path(project)).json() == before
    # A later clarification on another pair containing that Feedback is permitted.
    opposite = record(client, project, rows[0]["content"])
    other_pair = sorted([rows[1], opposite], key=lambda row: row["id"])
    clarification = apply(client, project, other_pair, "NEEDS_CLARIFICATION", note=None)
    assert clarification.status_code == 200
    assert clarification.json()["data"]["latest_event"]["excluded_feedback_id"] is None
    assert client.get(path(project)).json() == before
    excluded = before["data"][0]
    assert excluded["event_id"] == event["id"]
    assert excluded["review_note"] == event["review_note"]
    assert client.get(path(project, rows[1]["id"])).json()["data"] == excluded
    history = client.get(root(project) + f"/{excluded['case_id']}").json()["data"]
    assert history == [event]
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 1
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 2
