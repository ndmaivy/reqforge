"""Phase2 reads immutable run input/output; never reconstructs from mutable Issue rows."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.ai.client import StubAIClient
from app.ai.schemas.requirement_validation import RequirementValidationOutput
from app.db.models import AnalysisRun
from app.db.models.enums import AnalysisStatus, AnalysisType
from manual_e2e.phase2_validation import GUIDANCE_INPUT, PROPOSED, fixture_client
from tests.api.requirement_helpers import patch_requirement
from tests.api.test_projects_feedback import create_project
from tests.api.test_validation_evidence import (
    _create_feedback,
    _create_requirement,
    _start_validation,
)


class HistoryAI(StubAIClient):
    async def validate_requirement(self, context):
        revised = "UPDATED" in context["requirement"]["description"]
        return RequirementValidationOutput(
            intent_preservation="TEST_ONLY",
            evidence_strength="TEST_ONLY",
            review_priority="HIGH",
            issues=[]
            if revised
            else [
                {
                    "type": "MISSING_INFORMATION",
                    "severity": "HIGH",
                    "problematic_text": context["requirement"]["description"],
                    "reason": "TEST: actor is not specified",
                    "suggestion": "TEST: clarify actor",
                    "suggested_change": "TEST: verify the actor with BA",
                    "suggested_requirement": "TEST suggestion, not automatically accepted",
                    "confidence": None,
                }
            ],
        )


def query(client, project, requirement, **params):
    return client.get(
        f"/api/v1/projects/{project}/analysis-runs",
        params={
            "analysis_type": "REQUIREMENT_VALIDATION",
            "requirement_id": requirement,
            **params,
        },
    )


def test_history_keeps_first_snapshot_after_edit_revalidate_and_approval(client):
    project = create_project(client)["id"]
    requirement = _create_requirement(client, project)
    client.app.state.analysis_dispatcher.ai_client = HistoryAI()
    path = f"/api/v1/projects/{project}/requirements/{requirement}"
    first = _start_validation(client, project, requirement)
    assert first["status"] == "COMPLETED"
    frozen = deepcopy(first)
    assert first["output_json"]["issues"][0]["suggestion"] == "TEST: clarify actor"
    assert first["input_snapshot"]["requirement_version"]["version_number"] == 1
    assert client.post(path + "/approve", json={}).status_code == 409
    assert (
        client.post(path + "/approve", json={"acknowledge_open_high_issues": True}).status_code
        == 422
    )
    edited = patch_requirement(
        client, path, json={"description": "UPDATED: BA clarified the actor."}
    )
    assert edited.status_code == 200
    current = client.get(path).json()["data"]
    assert current["validation_outdated"] and current["current_version_number"] == 2
    assert (
        client.post(
            path + "/approve",
            json={
                "acknowledge_outdated_validation": True,
                "acknowledge_open_high_issues": True,
                "review_note": "No override",
            },
        ).status_code
        == 409
    )
    second = _start_validation(client, project, requirement)
    assert second["status"] == "COMPLETED" and second["output_json"]["issues"] == []
    assert second["input_snapshot"]["requirement_version"]["version_number"] == 2
    response = query(client, project, requirement)
    assert response.status_code == 200
    assert response.json()["meta"]["total"] == 2
    expected = sorted([first, second], key=lambda run: (run["created_at"], run["id"]), reverse=True)
    assert [run["id"] for run in response.json()["data"]] == [run["id"] for run in expected]
    old = client.get(f"/api/v1/projects/{project}/analysis-runs/{first['id']}").json()["data"]
    assert old == frozen
    assert client.post(path + "/approve", json={}).status_code == 200
    after = client.get(path).json()["data"]
    assert not after["validation_outdated"] and after["current_version_number"] == 2
    history = client.get(path + "/review-decisions").json()["data"]
    assert history[0]["validation_analysis_run_id"] == second["id"]
    assert (
        client.get(f"/api/v1/projects/{project}/analysis-runs/{first['id']}").json()["data"]
        == frozen
    )


def test_history_filter_is_before_pagination_and_legacy_fallback_is_conservative(client):
    project = create_project(client)["id"]
    requirement, other = _create_requirement(client, project), _create_requirement(client, project)
    actor = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    stamp = datetime(2026, 12, 9, tzinfo=UTC)
    ids = [uuid4(), uuid4(), uuid4()]
    with client.app.state.session_factory() as session:
        for identifier in ids:
            session.add(
                AnalysisRun(
                    id=identifier,
                    project_id=UUID(project),
                    created_by_id=actor,
                    idempotency_key=str(uuid4()),
                    analysis_type=AnalysisType.REQUIREMENT_VALIDATION,
                    status=AnalysisStatus.COMPLETED,
                    subject_requirement_id=None,
                    input_snapshot={"requirement_id": requirement},
                    output_json=None,
                    created_at=stamp,
                )
            )
        # A nonnull other-subject FK must not be overridden by contradictory JSON.
        session.add(
            AnalysisRun(
                project_id=UUID(project),
                created_by_id=actor,
                idempotency_key=str(uuid4()),
                analysis_type=AnalysisType.REQUIREMENT_VALIDATION,
                status=AnalysisStatus.COMPLETED,
                subject_requirement_id=UUID(other),
                input_snapshot={"requirement_id": requirement},
            )
        )
        session.add(
            AnalysisRun(
                project_id=UUID(project),
                created_by_id=actor,
                idempotency_key=str(uuid4()),
                analysis_type=AnalysisType.REQUIREMENT_GENERATION,
                status=AnalysisStatus.COMPLETED,
                input_snapshot={"requirement_id": requirement},
            )
        )
        session.commit()
    expected = [str(i) for i in sorted(ids, reverse=True)]
    for page in range(1, 4):
        response = query(client, project, requirement, page=page, page_size=1)
        assert response.status_code == 200, response.text
        assert response.json()["meta"]["total"] == 3
        assert response.json()["data"][0]["id"] == expected[page - 1]
        assert response.json()["data"][0]["output_json"] is None  # Never borrowed live Issues.
    assert query(client, project, requirement, analysis_type="FEEDBACK_ANALYSIS").status_code == 422


def test_history_project_isolation_viewer_permission_missing_and_empty(client):
    project, other = create_project(client)["id"], create_project(client)["id"]
    requirement = _create_requirement(client, project)
    assert query(client, project, requirement).json()["meta"]["total"] == 0
    assert query(client, other, requirement).status_code == 404
    assert query(client, project, str(uuid4())).status_code == 404
    assert query(client, project, "not-a-uuid").status_code == 422
    account = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "History Viewer",
            "email": "history-viewer@example.test",
            "password": "test-password-123",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + account["access_token"]}
    url = f"/api/v1/projects/{project}/analysis-runs?requirement_id={requirement}"
    assert (
        client.get(url, headers=headers).status_code == 404
    )  # Project membership is intentionally concealed.
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "history-viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    assert client.get(url, headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/projects/{project}/analysis/requirements/{requirement}/validate",
            headers={**headers, "Idempotency-Key": str(uuid4())},
        ).status_code
        == 403
    )


def test_sending_fixture_save_is_only_content_edit_and_preserves_validation_snapshot(client):
    project = create_project(client)["id"]
    client.app.state.ai_client = fixture_client()
    client.app.state.analysis_dispatcher.ai_client = client.app.state.ai_client
    created = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "[PHASE2:GUIDANCE] Thông báo",
            "description": GUIDANCE_INPUT,
            "type": "FUNCTIONAL",
            "need_ids": [],
        },
    )
    assert created.status_code == 201
    requirement = created.json()["data"]["id"]
    path = f"/api/v1/projects/{project}/requirements/{requirement}"
    first = _start_validation(client, project, requirement)
    assert first["status"] == "COMPLETED"
    assert first["model"] == "phase2-validation-controlled-fixture-v2"
    frozen = deepcopy(first)
    assert first["output_json"]["issues"][0]["problematic_text"] == "nhanh chóng"
    assert first["output_json"]["issues"][0]["suggested_requirement"] == PROPOSED
    before = client.get(path).json()["data"]
    assert patch_requirement(client, path, json={"description": PROPOSED}).status_code == 200
    after = client.get(path).json()["data"]
    assert after["description"] == PROPOSED
    assert after["status"] == before["status"]
    assert after["current_version_number"] == before["current_version_number"] + 1
    assert after["validation_outdated"]
    assert after["latest_validation_run_id"] == first["id"]
    assert query(client, project, requirement).json()["meta"]["total"] == 1
    assert client.get(path + "/review-decisions").json()["data"] == []
    assert all(issue["status"] == "OPEN" for issue in client.get(path + "/issues").json()["data"])
    assert client.post(path + "/approve", json={}).status_code == 409
    second = _start_validation(client, project, requirement)
    assert second["status"] == "COMPLETED"
    assert second["output_json"]["issues"]  # Unfilled placeholders are not a completed fix.
    assert (
        client.get(f"/api/v1/projects/{project}/analysis-runs/{first['id']}").json()["data"]
        == frozen
    )


def test_phase2_fixture_classifies_retrieved_evidence_without_claiming_semantic_support(client):
    project = create_project(client)["id"]
    feedback = _create_feedback(client, project, GUIDANCE_INPUT)
    client.app.state.ai_client = fixture_client()
    client.app.state.analysis_dispatcher.ai_client = client.app.state.ai_client
    created = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "[PHASE2:GUIDANCE] Thông báo có nguồn",
            "description": GUIDANCE_INPUT,
            "type": "FUNCTIONAL",
            "need_ids": [],
        },
    )
    assert created.status_code == 201
    requirement = created.json()["data"]["id"]
    run = _start_validation(client, project, requirement)
    assert run["status"] == "COMPLETED", run.get("error_message")
    assert run["output_json"]["issues"][0]["problematic_text"] == "nhanh chóng"
    assessments = run["output_json"]["evidence_assessments"]
    assert [item["feedback_id"] for item in assessments] == [feedback]
    assert assessments[0]["relation"] == "IRRELEVANT"
    assert "does not assess semantic evidence" in assessments[0]["rationale"]
    assert "TEST FIXTURE" in run["output_json"]["intent_preservation"]
    assert run["output_json"]["issues"][0]["confidence"] is None
    path = f"/api/v1/projects/{project}/requirements/{requirement}"
    assert client.get(path).json()["data"]["validation_evidence"][0]["feedback_id"] == feedback
    assert client.get(path + "/review-decisions").json()["data"] == []
