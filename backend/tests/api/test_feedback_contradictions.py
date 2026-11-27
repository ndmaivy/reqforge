from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import AnalysisRun, Feedback, FeedbackNeedLink, ReviewDecisionEvent
from app.db.models.enums import FeedbackStatus
from tests.api.import_helpers import confirmed_import
from tests.api.test_feedback_import_undo import batch_path
from tests.api.test_projects_feedback import create_project


def endpoint(project):
    return f"/api/v1/projects/{project}/feedback/potential-contradictions"


def record(client, project, content):
    response = client.post(f"/api/v1/projects/{project}/feedback", json={"content": content})
    assert response.status_code == 201
    return response.json()["data"]


@pytest.mark.parametrize(
    "left,right,expected,reason",
    [
        (
            "Cho phép đăng nhập bằng Google.",
            "Không cho phép đăng nhập bằng Google.",
            1,
            "OPPOSITE_REQUEST",
        ),
        (
            "Cho phép đăng nhập bằng Google.",
            "Tôi muốn đăng nhập bằng tài khoản Google.",
            0,
            None,
        ),
        (
            "Cho phép đăng nhập bằng Google.",
            "Không cho phép đăng nhập bằng Facebook.",
            0,
            None,
        ),
        (
            "Cho phép đăng nhập bằng Google.",
            "Không cho phép xóa liên kết Google.",
            0,
            None,
        ),
        ("Bật thông báo.", "Tắt thông báo.", 1, "ENABLE_DISABLE"),
        ("Cho phép thông báo", "Không cho phép thông báo", 1, "OPPOSITE_REQUEST"),
        ("Cho phép bật thông báo", "Không cho phép bật thông báo", 1, "ENABLE_DISABLE"),
    ],
)
def test_opposition_examples_through_authorized_database_api(client, left, right, expected, reason):
    project = create_project(client)["id"]
    first = record(client, project, left)
    second = record(client, project, right)
    response = client.get(endpoint(project))
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["total"] == len(body["data"]) == expected
    if expected:
        pair = body["data"][0]
        assert (pair["feedback_a"]["id"], pair["feedback_b"]["id"]) == tuple(
            sorted([first["id"], second["id"]])
        )
        assert {pair["feedback_a"]["content"], pair["feedback_b"]["content"]} == {left, right}
        assert pair["reason_code"] == reason
        assert pair["assessment"] == "HEURISTIC_NEEDS_BA_REVIEW"


def test_project_scoped_read_only_including_new_and_analyzed_not_archived(client):
    project, other = create_project(client)["id"], create_project(client)["id"]
    positive = record(client, project, "Cho phép đăng nhập Google")
    negative = record(client, project, "Không cho phép đăng nhập Google")
    archived = record(client, project, "Không cho phép đăng nhập Google")
    record(client, other, "Không cho phép đăng nhập Google")
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{archived['id']}/archive").status_code
        == 200
    )
    with client.app.state.session_factory() as session:
        session.get(Feedback, UUID(negative["id"])).status = FeedbackStatus.ANALYZED
        session.commit()
        before = [
            (f.id, f.content, f.status, f.updated_at) for f in session.scalars(select(Feedback))
        ]
        history = {
            model: session.scalar(select(func.count()).select_from(model))
            for model in (AnalysisRun, FeedbackNeedLink, ReviewDecisionEvent)
        }
    result = client.get(endpoint(project))
    assert result.status_code == 200
    body = result.json()
    assert body["meta"]["total"] == 1
    assert body["scanned_feedback_count"] == body["recognized_feedback_count"] == 2
    assert body["scope"] == "NON_ARCHIVED_PROJECT_FEEDBACK"
    pair = body["data"][0]
    assert {pair["feedback_a"]["id"], pair["feedback_b"]["id"]} == {positive["id"], negative["id"]}
    assert {pair["feedback_a"]["status"], pair["feedback_b"]["status"]} == {"NEW", "ANALYZED"}
    assert "submitted_by_id" not in str(pair) and "public_submission_key" not in str(pair)
    assert client.get(endpoint(project)).json() == body
    with client.app.state.session_factory() as session:
        assert [
            (f.id, f.content, f.status, f.updated_at) for f in session.scalars(select(Feedback))
        ] == before
        assert all(
            session.scalar(select(func.count()).select_from(model)) == count
            for model, count in history.items()
        )


@pytest.mark.parametrize("role", ["VIEWER", "EDITOR"])
def test_members_read_nonmembers_cannot_and_no_resolution_endpoint(client, role):
    project, other = create_project(client)["id"], create_project(client)["id"]
    record(client, project, "Bật thông báo")
    record(client, project, "Tắt thông báo")
    account = client.post(
        "/api/v1/auth/register",
        json={
            "email": "conflict-reader@example.test",
            "full_name": "Reader",
            "password": "test-reader-password",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + account["access_token"]}
    assert client.get(endpoint(project), headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={
                "email": "conflict-reader@example.test",
                "role": role,
            },
        ).status_code
        == 201
    )
    assert client.get(endpoint(project), headers=headers).json()["meta"]["total"] == 1
    assert client.get(endpoint(other), headers=headers).status_code == 404
    assert client.post(endpoint(project), headers=headers).status_code == 405
    if role == "VIEWER":
        assert (
            client.post(
                f"/api/v1/projects/{project}/feedback",
                json={
                    "content": "Forbidden edit",
                },
                headers=headers,
            ).status_code
            == 403
        )
    token = client.headers.pop("Authorization")
    try:
        assert client.get(endpoint(project)).status_code == 401
    finally:
        client.headers["Authorization"] = token


def test_pagination_stable_complete_and_input_validation(client):
    project = create_project(client)["id"]
    for i in range(6):
        record(client, project, "Bật thông báo" if i % 2 else "Tắt thông báo")
    full = client.get(endpoint(project), params={"page_size": 100}).json()
    assert full["meta"]["total"] == 9
    pages = [
        client.get(endpoint(project), params={"page": page, "page_size": 2}).json()
        for page in range(1, 6)
    ]
    assert [pair for page in pages for pair in page["data"]] == full["data"]
    for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
        assert client.get(endpoint(project), params=params).status_code == 422
    assert client.get(endpoint(project), params={"page": 50}).json()["data"] == []
    assert client.get(endpoint(project), params={"page": 10**30}).json()["data"] == []
    assert client.get(endpoint("invalid")).status_code == 422


def test_live_edit_archive_and_import_undo_recompute_without_persisting_warnings(client):
    project = create_project(client)["id"]
    root = f"/api/v1/projects/{project}/feedback"
    positive = record(client, project, "Cho phép đăng nhập Google")
    imported = confirmed_import(
        client,
        root + "/import",
        files={
            "file": (
                "opposite.csv",
                "content\nKhông cho phép đăng nhập Google\n",
                "text/csv",
            )
        },
    ).json()["data"]
    assert client.get(endpoint(project)).json()["meta"]["total"] == 1
    assert (
        client.patch(
            root + f"/{positive['id']}", json={"content": "Cho phép đăng nhập Facebook"}
        ).status_code
        == 200
    )
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    client.patch(root + f"/{positive['id']}", json={"content": "Cho phép đăng nhập Google"})
    assert client.get(endpoint(project)).json()["meta"]["total"] == 1
    assert (
        client.post(batch_path(project, imported["import_batch_id"]) + "/undo").status_code == 200
    )
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    assert client.get(root + f"/{imported['feedback_ids'][0]}").status_code == 404


def test_empty_project_has_no_claim_of_confirmed_consistency(client):
    project = create_project(client)["id"]
    body = client.get(endpoint(project)).json()
    assert body["data"] == [] and body["meta"]["total"] == 0
    assert body["recognized_feedback_count"] == body["scanned_feedback_count"] == 0


def test_review_priority_and_pending_count_apply_before_server_pagination(client):
    from tests.api.test_conflict_review import apply

    project = create_project(client)["id"]
    pairs = []
    for index in range(3):
        rows = [
            client.post(
                f"/api/v1/projects/{project}/feedback",
                json={
                    "content": text,
                    "context": f"independent-{index}",
                },
            ).json()["data"]
            for text in (
                "Cho phép đăng nhập bằng Google.",
                "Không cho phép đăng nhập bằng Google.",
            )
        ]
        pairs.append(sorted(rows, key=lambda row: row["id"]))
    assert apply(client, project, pairs[0]).status_code == 200
    assert apply(client, project, pairs[1], "NEEDS_CLARIFICATION", note=None).status_code == 200
    all_data = client.get(endpoint(project)).json()
    assert all_data["pending_pair_count"] == 2 and all_data["meta"]["total"] == 3
    assert all_data["ordering"] == "PENDING_THEN_RESOLVED_UUID"
    assert all_data["data"][-1]["review"]["status"] == "RESOLVED"
    assert {
        pair.get("review", {}).get("status") if pair.get("review") else "UNREVIEWED"
        for pair in all_data["data"][:2]
    } == {"UNREVIEWED", "CLARIFICATION_REQUIRED"}
    paged = [
        client.get(endpoint(project), params={"page": n, "page_size": 1}).json()["data"][0]
        for n in range(1, 4)
    ]
    assert paged == all_data["data"]
    assert client.get(endpoint(project)).json() == all_data
    other = create_project(client)["id"]
    assert client.get(endpoint(other)).json()["pending_pair_count"] == 0


def test_notification_warning_is_read_only_and_does_not_merge_with_google_or_other_projects(client):
    from app.db.models import FeedbackConflictReviewEvent, FeedbackExclusion

    project = create_project(client)["id"]
    other = create_project(client)["id"]
    rows = [
        record(client, project, content)
        for content in (
            "Cho phép thông báo",
            "Không cho phép thông báo",
            "Cho phép đăng nhập bằng Google",
            "Không cho phép đăng nhập bằng Google",
        )
    ]
    record(client, other, "Không cho phép thông báo")
    with client.app.state.session_factory() as session:
        before = {
            row.id: (row.content, row.status, row.updated_at)
            for row in session.scalars(select(Feedback))
        }
    first = client.get(endpoint(project))
    assert first.status_code == 200
    body = first.json()
    assert body["meta"]["total"] == body["pending_pair_count"] == 2
    pairs = {
        frozenset([pair["feedback_a"]["id"], pair["feedback_b"]["id"]]) for pair in body["data"]
    }
    assert pairs == {
        frozenset(row["id"] for row in rows[:2]),
        frozenset(row["id"] for row in rows[2:]),
    }
    assert client.get(endpoint(project)).json() == body
    assert client.get(endpoint(other)).json()["meta"]["total"] == 0
    with client.app.state.session_factory() as session:
        assert {
            row.id: (row.content, row.status, row.updated_at)
            for row in session.scalars(select(Feedback))
        } == before
        for model in (FeedbackConflictReviewEvent, FeedbackExclusion, AnalysisRun):
            assert session.scalar(select(func.count()).select_from(model)) == 0
