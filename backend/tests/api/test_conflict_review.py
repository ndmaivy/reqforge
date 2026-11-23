from copy import deepcopy
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import (
    AnalysisRun,
    Feedback,
    FeedbackExclusion,
    FeedbackNeedLink,
    ReviewDecisionEvent,
    UserNeed,
)
from app.db.models.enums import AnalysisStatus, AnalysisType, FeedbackStatus, UserNeedStatus
from tests.api.import_helpers import confirmed_import
from tests.api.test_feedback_contradictions import endpoint, record
from tests.api.test_projects_feedback import create_project


def root(project):
    return f"/api/v1/projects/{project}/feedback/contradiction-reviews"


def setup_pair(client):
    project = create_project(client)["id"]
    rows = [
        record(client, project, text)
        for text in (
            "Cho phép đăng nhập bằng Google.",
            "Không cho phép đăng nhập bằng Google.",
        )
    ]
    return project, sorted(rows, key=lambda row: row["id"])


def preview(client, project, rows, **kwargs):
    response = client.get(
        root(project) + "/preview",
        params={
            "feedback_a_id": rows[0]["id"],
            "feedback_b_id": rows[1]["id"],
        },
        **kwargs,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def apply(
    client,
    project,
    rows,
    choice="KEEP_A_EXCLUDE_B",
    note="  Trái chính sách BA đã xác minh  ",
    token=None,
    **kwargs,
):
    state = preview(client, project, rows, **kwargs) if token is None else {"token": token}
    return client.post(
        root(project) + "/resolve",
        json={
            "feedback_a_id": rows[0]["id"],
            "feedback_b_id": rows[1]["id"],
            "resolution": choice,
            "review_note": note,
            "expected_token": state["token"],
        },
        **kwargs,
    )


@pytest.mark.parametrize("choice,index", [("KEEP_A_EXCLUDE_B", 1), ("KEEP_B_EXCLUDE_A", 0)])
def test_keep_exclude_preserves_original_and_creates_separate_history(client, choice, index):
    project, rows = setup_pair(client)
    before = preview(client, project, rows)
    result = apply(client, project, rows, choice, token=before["token"])
    assert result.status_code == 200, result.text
    state = result.json()["data"]
    assert state["revision"] == 1 and state["status"] == "RESOLVED"
    assert state["latest_event"]["review_note"] == "Trái chính sách BA đã xác minh"
    assert state["latest_event"]["snapshot"]["feedback"] == before["feedback"]
    assert state["feedback"][index]["excluded"] is True
    for item in rows:
        live = client.get(f"/api/v1/projects/{project}/feedback/{item['id']}").json()["data"]
        assert live["content"] == item["content"] and live["status"] == "NEW"
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Feedback)) == 2
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 1
        assert session.scalar(select(func.count()).select_from(ReviewDecisionEvent)) == 0
    assert apply(client, project, rows, token=before["token"]).status_code == 409
    assert apply(client, project, rows).status_code == 409
    warning = client.get(endpoint(project)).json()["data"][0]
    assert warning["review"]["status"] == "RESOLVED"
    assert (
        client.delete(f"/api/v1/projects/{project}/feedback/{rows[index]['id']}").status_code == 409
    )
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{rows[index]['id']}", json={"content": "Edit"}
        ).status_code
        == 409
    )


def test_clarification_then_exclusion_keeps_both_decisions_and_snapshot(client):
    project, rows = setup_pair(client)
    response = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert response.status_code == 200
    first = deepcopy(response.json()["data"]["latest_event"])
    assert response.json()["data"]["status"] == "CLARIFICATION_REQUIRED"
    assert not any(item["excluded"] for item in response.json()["data"]["feedback"])
    assert apply(client, project, rows).status_code == 200
    case = client.get(root(project)).json()["data"][0]
    history = client.get(root(project) + f"/{case['case_id']}").json()
    assert [row["sequence"] for row in history["data"]] == [2, 1]
    assert history["data"][1] == first
    assert client.get(
        root(project) + f"/{case['case_id']}", params={"page_size": 1, "page": 2}
    ).json()["data"] == [first]


@pytest.mark.parametrize("note", [None, "", " \t\n\u00a0 "])
def test_exclusion_requires_real_note(client, note):
    project, rows = setup_pair(client)
    assert apply(client, project, rows, note=note).status_code == 422
    assert client.get(root(project)).json()["meta"]["total"] == 0


@pytest.mark.parametrize(
    "dependency",
    ["analysis", "validation", "unknown_history", "invalid_manifest", "need", "analyzed"],
)
def test_new_status_alone_is_not_proof_of_unused_feedback(client, dependency):
    project, rows = setup_pair(client)
    with client.app.state.session_factory() as session:
        feedback = session.get(Feedback, UUID(rows[1]["id"]))
        if dependency in {"analysis", "validation", "unknown_history", "invalid_manifest"}:
            session.add(
                AnalysisRun(
                    project_id=UUID(project),
                    analysis_type=AnalysisType.REQUIREMENT_VALIDATION
                    if dependency == "validation"
                    else AnalysisType.FEEDBACK_ANALYSIS,
                    status=AnalysisStatus.FAILED,
                    model="stub",
                    idempotency_key="dependency",
                    input_snapshot={"context": {"feedback": [{"id": str(feedback.id)}]}}
                    if dependency == "validation"
                    else {"feedback_ids": [str(feedback.id)]}
                    if dependency == "analysis"
                    else {"feedback_ids": [{}]}
                    if dependency == "invalid_manifest"
                    else {},
                )
            )
        elif dependency == "need":
            need = UserNeed(
                project_id=UUID(project),
                title="Need",
                description="Source",
                status=UserNeedStatus.CANDIDATE,
            )
            session.add(need)
            session.flush()
            session.add(FeedbackNeedLink(feedback_id=feedback.id, need_id=need.id))
        else:
            feedback.status = FeedbackStatus.ANALYZED
        session.commit()
    rejected = apply(client, project, rows)
    assert rejected.status_code == 409, rejected.text
    assert rejected.json()["error"]["details"]["reason"] in {
        "analysis_history",
        "unverifiable_history",
        "dependent_data",
        "not_new",
    }
    assert apply(client, project, rows, "NEEDS_CLARIFICATION").status_code == 200
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0


def test_stale_feedback_and_viewer_project_authorization(client):
    project, rows = setup_pair(client)
    token = preview(client, project, rows)["token"]
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{rows[0]['id']}", json={"context": "Changed"}
        ).status_code
        == 200
    )
    response = apply(client, project, rows, token=token)
    assert (
        response.status_code == 409
        and response.json()["error"]["details"]["current"]["token"] != token
    )
    user = client.post(
        "/api/v1/auth/register",
        json={
            "email": "con02-viewer@example.test",
            "full_name": "Viewer",
            "password": "test-viewer-password",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + user["access_token"]}
    assert client.get(root(project), headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "con02-viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    state = preview(client, project, rows, headers=headers)
    assert apply(client, project, rows, token=state["token"], headers=headers).status_code == 403
    other = create_project(client)["id"]
    assert (
        client.get(
            root(other) + "/preview",
            params={"feedback_a_id": rows[0]["id"], "feedback_b_id": rows[1]["id"]},
        ).status_code
        == 404
    )


def test_excluded_feedback_is_not_a_new_analysis_or_validation_candidate(client):
    from app.db.models import Requirement
    from app.modules.analysis.validation_evidence import retrieve_validation_evidence
    from app.modules.needs.service import UserNeedService

    project, rows = setup_pair(client)
    assert apply(client, project, rows).status_code == 200
    active = client.get(f"/api/v1/projects/{project}/feedback", params={"tab": "ACTIVE"}).json()
    assert [row["id"] for row in active["data"]] == [rows[0]["id"]]
    with client.app.state.session_factory() as session:
        requirement = Requirement(title="Google", description="Đăng nhập Google")
        candidates = retrieve_validation_evidence(session, UUID(project), requirement, [], 10)
        assert [str(row.feedback.id) for row in candidates] == [rows[0]["id"]]
        with pytest.raises(Exception, match="Excluded feedback"):
            UserNeedService(session).create_candidate(
                UUID(project), "Need", "Description", [UUID(rows[1]["id"])], None
            )
        session.rollback()


def test_real_validation_history_blocks_exclusion_and_is_not_rewritten(client):
    from tests.api.test_validation_evidence import _create_requirement, _start_validation

    project, rows = setup_pair(client)
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    assert run["status"] == "COMPLETED"
    before = deepcopy(run)
    rejected = apply(client, project, rows)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "analysis_history"
    assert apply(client, project, rows, "NEEDS_CLARIFICATION").status_code == 200
    after = client.get(f"/api/v1/projects/{project}/analysis-runs/{run['id']}").json()["data"]
    assert after == before
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0


def test_new_only_and_selected_analysis_do_not_accept_excluded_feedback(client):
    from uuid import uuid4

    from tests.api.test_analysis_duplicates import dispatch, start, stop_worker

    project, rows = setup_pair(client)
    stop_worker(client)
    assert apply(client, project, rows).status_code == 200
    assert start(client, project, "feedback", rows[1]["id"]).status_code == 409
    response = client.post(
        f"/api/v1/projects/{project}/analysis/feedback",
        json={"mode": "NEW_ONLY"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["data"]["analysis_run_id"]
    with client.app.state.session_factory() as session:
        run = session.get(AnalysisRun, UUID(run_id))
        assert run.input_snapshot["feedback_ids"] == [rows[0]["id"]]
    dispatch(client, run_id)
    excluded = client.get(f"/api/v1/projects/{project}/feedback/{rows[1]['id']}").json()["data"]
    assert excluded["status"] == "NEW" and excluded["exclusion"] is not None
    with client.app.state.session_factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(FeedbackNeedLink)
                .where(FeedbackNeedLink.feedback_id == UUID(rows[1]["id"]))
            )
            == 0
        )


def test_review_preserves_import_origin_and_prevents_history_destruction_by_undo(client):
    project = create_project(client)["id"]
    path = f"/api/v1/projects/{project}/feedback"
    imported = confirmed_import(
        client,
        path + "/import",
        files={
            "file": (
                "contradictions.csv",
                "content\nCho phép đăng nhập Google\nKhông cho phép đăng nhập Google\n",
                "text/csv",
            )
        },
    ).json()["data"]
    rows = sorted(
        [
            client.get(path + f"/{identifier}").json()["data"]
            for identifier in imported["feedback_ids"]
        ],
        key=lambda row: row["id"],
    )
    assert apply(client, project, rows).status_code == 200
    response = client.post(path + f"/import-batches/{imported['import_batch_id']}/undo")
    assert response.status_code == 409
    for row in rows:
        current = client.get(path + f"/{row['id']}").json()["data"]
        assert current["content"] == row["content"] and current["origin"] == row["origin"]
    state = preview(client, project, rows)
    original = deepcopy(state["latest_event"])
    client.patch(path + f"/{rows[0]['id']}", json={"context": "Later context"})
    history = client.get(root(project) + f"/{state['case_id']}").json()["data"]
    assert history == [original]
    other = create_project(client)["id"]
    assert client.get(root(other) + f"/{state['case_id']}").status_code == 404


def test_dependency_conflict_identifies_the_actual_feedback_without_changing_policy(client):
    project, rows = setup_pair(client)
    with client.app.state.session_factory() as session:
        session.get(Feedback, UUID(rows[1]["id"])).status = FeedbackStatus.ANALYZED
        session.commit()
    response = apply(client, project, rows)
    assert response.status_code == 409
    detail = response.json()["error"]["details"]
    assert detail["reason"] == "not_new"
    assert detail["feedback_id"] == rows[1]["id"]
    assert detail["feedback_status"] == "ANALYZED"
    assert detail["current"]["feedback"][1]["id"] == rows[1]["id"]
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 200
