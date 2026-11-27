"""Gaps 3/4/7: explicit human decisions and source metadata, never real AI."""

import asyncio
from copy import deepcopy
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import (
    AnalysisRun,
    ConsistencyFinding,
    Feedback,
    FeedbackNeedLink,
    RequirementIssue,
    User,
    UserNeed,
)
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    IssueSeverity,
    IssueStatus,
    RequirementIssueType,
    UserNeedStatus,
)
from app.modules.analysis.dispatcher import AnalysisDispatcher
from app.modules.analysis.service import AnalysisService
from tests.api.requirement_helpers import patch_requirement
from tests.api.test_backend_completion import register
from tests.api.test_validation_correctness import _detail, _history
from tests.api.test_validation_evidence import (
    _create_project,
    _create_requirement,
    _start_validation,
)


def consistency(client, project):
    """Run the deterministic rule under the same transaction used by the dispatcher."""
    with client.app.state.session_factory() as session:
        run = AnalysisRun(
            project_id=UUID(project),
            analysis_type=AnalysisType.CONSISTENCY_CHECK,
            idempotency_key=str(uuid4()),
            status=AnalysisStatus.COMPLETED,
            input_snapshot={},
        )
        session.add(run)
        session.flush()
        asyncio.run(AnalysisDispatcher._check_consistency(session, run))
        session.commit()
    response = client.get(f"/api/v1/projects/{project}/consistency-findings")
    assert response.status_code == 200
    return response.json()["data"]


def finding_setup(client):
    project = _create_project(client)
    feedback = client.post(
        f"/api/v1/projects/{project}/feedback", json={"content": "Login Google"}
    ).json()["data"]
    with client.app.state.session_factory() as session:
        need = UserNeed(
            project_id=UUID(project),
            title="Google login",
            description="Login with Google",
            status=UserNeedStatus.CONFIRMED,
        )
        session.add(need)
        session.flush()
        session.add(FeedbackNeedLink(feedback_id=UUID(feedback["id"]), need_id=need.id))
        session.commit()
    return project, feedback["id"], consistency(client, project)[0]


def finding_path(project, finding):
    return f"/api/v1/projects/{project}/consistency-findings/{finding['id']}"


@pytest.mark.parametrize(
    "payload",
    [None, {}, {"reason": None}, {"reason": ""}, {"reason": " \t\n "}, {"reason": "x" * 2001}],
)
def test_dismiss_requires_real_bounded_reason(client, payload):
    project, _, finding = finding_setup(client)
    assert client.post(finding_path(project, finding) + "/dismiss", json=payload).status_code == 422
    unchanged = client.get(finding_path(project, finding)).json()["data"]
    assert unchanged["status"] == "OPEN" and unchanged["resolved_by_id"] is None


def test_dismiss_history_is_retained_on_equivalent_rerun_and_never_hides_new_finding(client):
    project, _, original = finding_setup(client)
    path = finding_path(project, original)
    result = client.post(path + "/dismiss", json={"reason": "  Accepted as external backlog  "})
    assert result.status_code == 200
    dismissed = result.json()["data"]
    assert dismissed["resolution_note"] == "Accepted as external backlog"
    assert dismissed["resolved_at"] and dismissed["resolved_by_id"]
    assert dismissed["evaluation_snapshot"]["feedback"][0]["content"] == "Login Google"
    assert client.post(path + "/dismiss", json={"reason": "overwrite"}).status_code == 409
    latest = consistency(client, project)[0]
    assert latest["id"] != original["id"] and latest["status"] == "OPEN"
    assert latest["evaluation_fingerprint"] == dismissed["evaluation_fingerprint"]
    assert latest["related_dismissals"][0]["id"] == original["id"]
    assert client.get(path).json()["data"] == dismissed


@pytest.mark.parametrize("change", ["feedback", "need", "requirement"])
def test_changed_content_or_evidence_does_not_reuse_dismissal(client, change):
    project, feedback, original = finding_setup(client)
    if change == "requirement":
        requirement = _create_requirement(client, project)
        original = next(
            row for row in consistency(client, project) if row["requirement_id"] == requirement
        )
    assert (
        client.post(
            finding_path(project, original) + "/dismiss", json={"reason": "Reviewed"}
        ).status_code
        == 200
    )
    if change == "feedback":
        assert (
            client.patch(
                f"/api/v1/projects/{project}/feedback/{feedback}",
                json={"content": "Different evidence"},
            ).status_code
            == 200
        )
    elif change == "need":
        with client.app.state.session_factory() as session:
            session.get(UserNeed, UUID(original["need_id"])).description = "Changed need"
            session.commit()
    else:
        assert (
            patch_requirement(
                client,
                f"/api/v1/projects/{project}/requirements/{requirement}",
                json={"description": "Changed requirement"},
            ).status_code
            == 200
        )
    latest = next(
        row
        for row in consistency(client, project)
        if (row["need_id"], row["requirement_id"])
        == (original["need_id"], original["requirement_id"])
    )
    assert latest["status"] == "OPEN" and latest["related_dismissals"] == []
    assert latest["evaluation_fingerprint"] != original["evaluation_fingerprint"]


def test_finding_permissions_isolation_and_legacy_unknown_history(client):
    project, _, finding = finding_setup(client)
    other = _create_project(client)
    assert client.get(finding_path(other, finding)).status_code == 404
    assert (
        client.post(finding_path(other, finding) + "/dismiss", json={"reason": "no"}).status_code
        == 404
    )
    viewer_id, token = register(client, "gap-viewer@example.test")
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "gap-viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(finding_path(project, finding), headers=headers).status_code == 200
    assert (
        client.post(
            finding_path(project, finding) + "/dismiss", json={"reason": "no"}, headers=headers
        ).status_code
        == 403
    )
    with client.app.state.session_factory() as session:
        row = session.get(ConsistencyFinding, UUID(finding["id"]))
        row.evaluation_snapshot = row.evaluation_fingerprint = None
        row.status = (
            IssueStatus.DISMISSED
        )  # Synthetic pre-migration legacy row, no guessed reason/time.
        session.commit()
    latest = consistency(client, project)[0]
    assert latest["related_dismissals"] == []
    legacy = client.get(finding_path(project, finding)).json()["data"]
    assert legacy["resolution_note"] is legacy["resolved_at"] is None


def test_finding_transition_rollback_does_not_record_decision(client):
    project, _, finding = finding_setup(client)
    with client.app.state.session_factory() as session:
        actor = session.scalar(select(User.id).where(User.email == "test@example.com"))
        with patch.object(session, "commit", side_effect=RuntimeError("injected")):
            with pytest.raises(RuntimeError):
                AnalysisService(session, client.app.state.ai_client).transition_finding(
                    UUID(project), UUID(finding["id"]), IssueStatus.DISMISSED, actor, "Reason"
                )
        session.rollback()
    assert client.get(finding_path(project, finding)).json()["data"]["status"] == "OPEN"


@pytest.mark.parametrize(
    "metadata",
    [
        [],
        "string",
        {"password": "not-allowed"},
        {"rating": True},
        {"rating": "4"},
        {"rating": 0},
        {"rating": 6},
        {"platform": "ANY"},
        {"reference_code": {"nested": "no"}},
        {"survey_name": "x" * 161},
        {"reference_code": "person@example.test"},
        {
            "survey_name": "😀" * 160,
            "product_version": "😀" * 80,
            "reference_code": "𐐀" * 120,
            "question_code": "𐐀" * 80,
            "session_code": "𐐀" * 80,
        },
    ],
)
def test_source_metadata_rejects_untyped_sensitive_keys_and_unbounded_payload(client, metadata):
    project = _create_project(client)
    assert (
        client.post(
            f"/api/v1/projects/{project}/feedback",
            json={"content": "Feedback", "source_metadata": metadata},
        ).status_code
        == 422
    )
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Feedback)) == 0


def test_source_metadata_roundtrip_edit_permissions_and_origin_independence(client):
    project = _create_project(client)
    endpoint = f"/api/v1/projects/{project}/feedback"
    metadata = {
        "schema_version": 1,
        "survey_name": "Khảo sát thử",
        "question_code": "Q-1",
        "reference_code": "REF-21",
        "rating": 4,
    }
    created = client.post(
        endpoint, json={"content": "Feedback", "source": "Survey", "source_metadata": metadata}
    ).json()["data"]
    identifier = created["id"]
    assert created["source_metadata"]["survey_name"] == metadata["survey_name"]
    assert created["origin"]["kind"] == "MANUAL" and created["import_batch_id"] is None
    assert (
        client.patch(endpoint + f"/{identifier}", json={"content": "Changed"}).json()["data"][
            "source_metadata"
        ]
        == created["source_metadata"]
    )
    other = _create_project(client)
    assert client.get(f"/api/v1/projects/{other}/feedback/{identifier}").status_code == 404
    _, token = register(client, "metadata-viewer@example.test")
    client.post(
        f"/api/v1/projects/{project}/members",
        json={"email": "metadata-viewer@example.test", "role": "VIEWER"},
    )
    headers = {"Authorization": f"Bearer {token}"}
    assert (
        client.get(endpoint + f"/{identifier}", headers=headers).json()["data"]["source_metadata"]
        == created["source_metadata"]
    )
    assert (
        client.patch(
            endpoint + f"/{identifier}", json={"source_metadata": None}, headers=headers
        ).status_code
        == 403
    )
    assert (
        client.patch(endpoint + f"/{identifier}", json={"source_metadata": None}).json()["data"][
            "source_metadata"
        ]
        is None
    )
    legacy = client.post(endpoint, json={"content": "No invented metadata"}).json()["data"]
    assert legacy["source_metadata"] is None


def validated_high(client):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    assert run["status"] == "COMPLETED"
    with client.app.state.session_factory() as session:
        issue = RequirementIssue(
            requirement_id=UUID(requirement),
            issue_type=RequirementIssueType.MISSING_INFORMATION,
            severity=IssueSeverity.HIGH,
            description="Known high risk",
            source_analysis_run_id=UUID(run["id"]),
        )
        session.add(issue)
        session.commit()
        identifier = str(issue.id)
    return project, requirement, identifier


@pytest.mark.parametrize(
    "payload,status,code",
    [
        ({}, 409, "INVALID_STATE_TRANSITION"),
        ({"acknowledge_open_high_issues": True}, 422, "APPROVAL_REASON_REQUIRED"),
        (
            {"acknowledge_open_high_issues": True, "review_note": " \n "},
            422,
            "APPROVAL_REASON_REQUIRED",
        ),
    ],
)
def test_high_approval_requires_ack_and_real_reason_atomically(client, payload, status, code):
    project, requirement, _ = validated_high(client)
    before = deepcopy(_detail(client, project, requirement))
    result = client.post(
        f"/api/v1/projects/{project}/requirements/{requirement}/approve", json=payload
    )
    assert result.status_code == status and result.json()["error"]["code"] == code
    assert _detail(client, project, requirement)["status"] == before["status"]
    assert _history(client, project, requirement) == []


def test_high_approval_records_reason_ack_issue_ids_version_and_validation_provenance(client):
    project, requirement, issue = validated_high(client)
    endpoint = f"/api/v1/projects/{project}/requirements/{requirement}"
    detail = _detail(client, project, requirement)
    accepted = client.post(
        endpoint + "/approve",
        headers={"If-Match": detail["content_etag"]},
        json={
            "acknowledge_open_high_issues": True,
            "review_note": "  Accepted known risk for MVP  ",
        },
    )
    assert accepted.status_code == 200
    current = _detail(client, project, requirement)
    assert current["review_note"] == "Accepted known risk for MVP"
    assert current["acknowledged_open_high_issues"] and not current["validation_outdated"]
    assert current["current_version_number"] == detail["current_version_number"]
    event = _history(client, project, requirement)[0]
    assert event["review_note"] == current["review_note"] and event["reviewer_id"]
    assert event["validation_status_snapshot"] == "CURRENT"
    assert event["proposal_snapshot"]["approval_context"]["open_high_issue_ids"] == [issue]
    snapshot = deepcopy(event)
    assert (
        client.post(
            endpoint + "/approve",
            json={"acknowledge_open_high_issues": True, "review_note": "Again"},
        ).status_code
        == 409
    )
    assert _history(client, project, requirement) == [snapshot]


def test_outdated_override_is_deprecated_and_blocked_even_with_reason_and_ack(client):
    project, requirement, _ = validated_high(client)
    endpoint = f"/api/v1/projects/{project}/requirements/{requirement}"
    token = _detail(client, project, requirement)["content_etag"]
    assert (
        patch_requirement(
            client, endpoint, json={"description": "Changed after validation"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            endpoint + "/approve",
            headers={"If-Match": token},
            json={"acknowledge_open_high_issues": True, "review_note": "Reason"},
        ).status_code
        == 412
    )
    response = client.post(
        endpoint + "/approve",
        json={
            "acknowledge_outdated_validation": True,
            "acknowledge_open_high_issues": True,
            "review_note": "Still cannot override",
        },
    )
    assert response.status_code == 409 and "revalidated" in response.json()["error"]["message"]
    assert _history(client, project, requirement) == []
    schema = client.app.openapi()["components"]["schemas"]["RequirementApprovalRequest"]
    assert schema["properties"]["acknowledge_outdated_validation"]["deprecated"]


def test_high_approval_is_editor_only_and_cannot_cross_project(client):
    project, requirement, _ = validated_high(client)
    other = _create_project(client)
    payload = {"acknowledge_open_high_issues": True, "review_note": "Known risk"}
    assert (
        client.post(
            f"/api/v1/projects/{other}/requirements/{requirement}/approve", json=payload
        ).status_code
        == 404
    )
    _, token = register(client, "approval-viewer@example.test")
    client.post(
        f"/api/v1/projects/{project}/members",
        json={"email": "approval-viewer@example.test", "role": "VIEWER"},
    )
    assert (
        client.post(
            f"/api/v1/projects/{project}/requirements/{requirement}/approve",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        ).status_code
        == 403
    )
    assert _history(client, project, requirement) == []


def test_source_metadata_snapshot_is_explicit_and_legacy_feedback_shape_stays_compatible(client):
    from app.modules.analysis.need_matching.policy import feedback_snapshot

    project = _create_project(client)
    created = client.post(
        f"/api/v1/projects/{project}/feedback",
        json={"content": "Google login", "source_metadata": {"question_code": "Q1"}},
    ).json()["data"]
    with client.app.state.session_factory() as session:
        row = session.get(Feedback, UUID(created["id"]))
        captured = deepcopy(feedback_snapshot(row))
        assert captured["source_metadata"]["question_code"] == "Q1"
        row.source_metadata = None
        assert "source_metadata" not in feedback_snapshot(row)
        assert captured["source_metadata"]["question_code"] == "Q1"
