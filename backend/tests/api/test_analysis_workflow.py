from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

from app.ai.client import AIClient, StubAIClient
from app.ai.schemas.feedback_analysis import FeedbackAnalysisOutput
from app.ai.schemas.requirement_generation import RequirementGenerationOutput
from app.ai.schemas.requirement_validation import RequirementValidationOutput
from app.core.exceptions import AIProviderError
from tests.api.requirement_helpers import patch_requirement


class FailingRealAIClient(AIClient):
    model_name = "configured-production-model"

    async def analyze_feedback(self, context: dict[str, Any]):
        raise AIProviderError("Simulated provider failure")

    async def generate_requirements(self, context: dict[str, Any]):
        raise AssertionError("Unexpected generation call")

    async def validate_requirement(self, context: dict[str, Any]):
        raise AssertionError("Unexpected validation call")


class BatchRecordingAIClient(StubAIClient):
    def __init__(self, fail_on_call: int | None = None) -> None:
        self.batch_sizes: list[int] = []
        self.fail_on_call = fail_on_call

    async def analyze_feedback(self, context: dict[str, Any]):
        self.batch_sizes.append(len(context["feedback"]))
        if self.fail_on_call == len(self.batch_sizes):
            raise AIProviderError("Simulated batch failure")
        return await super().analyze_feedback(context)


class ConfidenceContractAI(StubAIClient):
    def __init__(self) -> None:
        self.match_need_id: str | None = None
        self.requirement_confidence: float | None = 0.8123
        self.validation_confidence: float | None = 0.4321

    async def analyze_feedback(self, context: dict[str, Any]) -> FeedbackAnalysisOutput:
        feedback = context["feedback"][0]
        return FeedbackAnalysisOutput.model_validate(
            {
                "feedback_results": [
                    {
                        "feedback_id": feedback["id"],
                        "category": "USABILITY",
                        "is_noise": False,
                        "similar_feedback_ids": [],
                    }
                ],
                "candidate_needs": [
                    {
                        "title": "Clearer feedback workflow",
                        "description": "Users need a clearer feedback workflow.",
                        "source_feedback_ids": [feedback["id"]],
                        "matched_existing_need_id": self.match_need_id,
                        "confidence": 0.6123,
                    }
                ],
            }
        )

    async def generate_requirements(self, context: dict[str, Any]) -> RequirementGenerationOutput:
        need = context["needs"][0]
        return RequirementGenerationOutput.model_validate(
            {
                "requirements": [
                    {
                        "title": "Clarify feedback flow",
                        "description": (
                            "The system shall guide users through feedback submission and "
                            "confirmation."
                        ),
                        "type": "FUNCTIONAL",
                        "source_need_ids": [need["id"]],
                        "confidence": self.requirement_confidence,
                    }
                ]
            }
        )

    async def validate_requirement(self, context: dict[str, Any]) -> RequirementValidationOutput:
        evidence_ids = {
            item["feedback_id"]
            for key in ("grouping_evidence", "validation_evidence_candidates")
            for item in context[key]
        }
        return RequirementValidationOutput.model_validate(
            {
                "intent_preservation": "GOOD",
                "evidence_strength": "MEDIUM",
                "review_priority": "MEDIUM",
                "issues": [
                    {
                        "type": "MISSING_INFORMATION",
                        "severity": "MEDIUM",
                        "problematic_text": "guide users",
                        "reason": "The expected guidance outcome is not fully specified.",
                        "suggestion": "Clarify the expected outcome.",
                        "confidence": self.validation_confidence,
                    }
                ],
                "evidence_assessments": [
                    {
                        "feedback_id": feedback_id,
                        "relation": "SUPPORTS",
                        "rationale": "The feedback describes the same workflow need.",
                    }
                    for feedback_id in evidence_ids
                ],
            }
        )


def create_project(client, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201
    return response.json()["data"]["id"]


def create_feedback(client, project_id: str, content: str) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/feedback",
        json={"content": content, "source": "INTERVIEW"},
    )
    assert response.status_code == 201
    return response.json()["data"]["id"]


def analysis_headers() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid4())}


def wait_run(client, project_id: str, run_id: str) -> dict[str, Any]:
    for _ in range(100):
        response = client.get(f"/api/v1/projects/{project_id}/analysis-runs/{run_id}")
        data = response.json()["data"]
        if data["status"] in {"COMPLETED", "FAILED"}:
            return data
        time.sleep(0.02)
    raise AssertionError("analysis run did not reach a terminal state")


def test_complete_human_in_the_loop_workflow(client):
    project_id = create_project(client, "Admissions Website")
    feedback_id = create_feedback(
        client, project_id, "The admissions page is difficult to read on mobile"
    )

    analysis = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [feedback_id]},
        headers=analysis_headers(),
    )
    assert analysis.status_code == 202
    run_id = analysis.json()["data"]["analysis_run_id"]
    run = wait_run(client, project_id, run_id)
    assert run["status"] == "COMPLETED"

    needs = client.get(f"/api/v1/projects/{project_id}/needs").json()["data"]
    assert len(needs) == 1
    need_id = needs[0]["id"]
    assert needs[0]["confidence"] == "0.7000"
    detail = client.get(f"/api/v1/projects/{project_id}/needs/{need_id}").json()["data"]
    assert detail["supporting_feedback"][0]["id"] == feedback_id
    assert client.post(f"/api/v1/projects/{project_id}/needs/{need_id}/confirm").status_code == 200

    generation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/generate",
        json={"need_ids": [need_id]},
        headers=analysis_headers(),
    )
    assert generation.status_code == 202
    wait_run(client, project_id, generation.json()["data"]["analysis_run_id"])
    requirements = client.get(f"/api/v1/projects/{project_id}/requirements").json()["data"]
    assert len(requirements) == 1
    requirement_id = requirements[0]["id"]
    assert requirements[0]["status"] == "NEEDS_REVIEW"
    assert requirements[0]["generated_by"] == "AI"
    assert requirements[0]["confidence"] == "0.7000"

    validation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/{requirement_id}/validate",
        headers=analysis_headers(),
    )
    assert validation.status_code == 202
    wait_run(client, project_id, validation.json()["data"]["analysis_run_id"])
    requirement = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}").json()[
        "data"
    ]
    assert requirement["validation_outdated"] is False
    evidence = client.get(
        f"/api/v1/projects/{project_id}/requirements/{requirement_id}/evidence"
    ).json()["data"]
    assert evidence["needs"][0]["id"] == need_id
    assert evidence["feedback"][0]["id"] == feedback_id

    edited = patch_requirement(
        client,
        f"/api/v1/projects/{project_id}/requirements/{requirement_id}",
        json={"description": "The system shall present readable admissions content on mobile."},
    )
    assert edited.status_code == 200
    requirement = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}").json()[
        "data"
    ]
    assert requirement["validation_outdated"] is True
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/requirements/{requirement_id}/approve",
            json={"acknowledge_outdated_validation": True},
        ).status_code
        == 409
    )
    validation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/{requirement_id}/validate",
        headers=analysis_headers(),
    )
    assert validation.status_code == 202
    wait_run(client, project_id, validation.json()["data"]["analysis_run_id"])
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/requirements/{requirement_id}/approve",
            json={},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/projects/{project_id}/requirements/{requirement_id}",
            json={"title": "Cannot edit approved"},
        ).status_code
        == 409
    )


def test_confidence_values_and_null_persist_without_overwriting_matched_need(client):
    project_id = create_project(client, "Confidence persistence")
    feedback_id = create_feedback(client, project_id, "Users need a clearer feedback workflow")
    ai_client = ConfidenceContractAI()
    client.app.state.ai_client = ai_client
    client.app.state.analysis_dispatcher.ai_client = ai_client

    analysis = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [feedback_id]},
        headers=analysis_headers(),
    )
    first_run = wait_run(client, project_id, analysis.json()["data"]["analysis_run_id"])
    assert first_run["status"] == "COMPLETED"
    assert first_run["input_snapshot"]["prompt_version"] == "feedback_analysis_v3"
    need = client.get(f"/api/v1/projects/{project_id}/needs").json()["data"][0]
    need_id = need["id"]
    assert need["confidence"] == "0.6123"
    assert first_run["output_json"]["candidate_needs"][0]["confidence"] == 0.6123

    # A later match may carry a different score, but must not replace the original need score.
    second_feedback_id = create_feedback(
        client, project_id, "Users need a clearer feedback workflow on mobile"
    )
    ai_client.match_need_id = need_id
    analysis = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [second_feedback_id]},
        headers=analysis_headers(),
    )
    matched_run = wait_run(client, project_id, analysis.json()["data"]["analysis_run_id"])
    assert matched_run["status"] == "COMPLETED"
    # UNKNOWN semantics are no longer auto-linked just because the LLM selected an ID.
    proposal = client.get(
        f"/api/v1/projects/{project_id}/matching-proposals",
        params={"analysis_run_id": matched_run["id"]},
    ).json()["data"][0]
    assert proposal["status"] == "PENDING_REVIEW"
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/matching-proposals/{proposal['id']}/resolve",
            json={
                "resolution": "LINK_EXISTING",
                "need_id": need_id,
                "review_note": "BA confirmed the same workflow intent.",
            },
        ).status_code
        == 200
    )
    need = client.get(f"/api/v1/projects/{project_id}/needs/{need_id}").json()["data"]
    assert need["confidence"] == "0.6123"
    assert len(need["supporting_feedback"]) == 2

    assert client.post(f"/api/v1/projects/{project_id}/needs/{need_id}/confirm").status_code == 200
    generation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/generate",
        json={"need_ids": [need_id]},
        headers=analysis_headers(),
    )
    generation_run = wait_run(client, project_id, generation.json()["data"]["analysis_run_id"])
    assert generation_run["status"] == "COMPLETED"
    assert generation_run["input_snapshot"]["prompt_version"] == "requirement_generation_v3"
    requirement = client.get(f"/api/v1/projects/{project_id}/requirements").json()["data"][0]
    requirement_id = requirement["id"]
    assert requirement["confidence"] == "0.8123"
    assert generation_run["output_json"]["requirements"][0]["confidence"] == 0.8123

    validation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/{requirement_id}/validate",
        headers=analysis_headers(),
    )
    validation_run = wait_run(client, project_id, validation.json()["data"]["analysis_run_id"])
    assert validation_run["status"] == "COMPLETED"
    assert validation_run["input_snapshot"]["prompt_version"] == "requirement_validation_v6"
    requirement = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}").json()[
        "data"
    ]
    assert requirement["issues"][0]["confidence"] == "0.4321"

    # Explicit null remains null in the current issue record on a later validation run.
    ai_client.validation_confidence = None
    validation = client.post(
        f"/api/v1/projects/{project_id}/analysis/requirements/{requirement_id}/validate",
        headers=analysis_headers(),
    )
    validation_run = wait_run(client, project_id, validation.json()["data"]["analysis_run_id"])
    assert validation_run["status"] == "COMPLETED"
    requirement = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}").json()[
        "data"
    ]
    assert requirement["issues"][0]["confidence"] is None
    assert requirement["issues"][0]["source_analysis_run_id"] == validation_run["id"]


def test_project_boundary_and_state_validation(client):
    project_a = create_project(client, "Project A")
    project_b = create_project(client, "Project B")
    feedback_id = create_feedback(client, project_a, "Users need a faster search experience")

    wrong_project = client.post(
        f"/api/v1/projects/{project_b}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [feedback_id]},
        headers=analysis_headers(),
    )
    assert wrong_project.status_code == 409
    assert wrong_project.json()["error"]["code"] == "CROSS_PROJECT_REFERENCE"

    analysis = client.post(
        f"/api/v1/projects/{project_a}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [feedback_id]},
        headers=analysis_headers(),
    )
    assert analysis.status_code == 202
    wait_run(client, project_a, analysis.json()["data"]["analysis_run_id"])
    need_id = client.get(f"/api/v1/projects/{project_a}/needs").json()["data"][0]["id"]
    not_confirmed = client.post(
        f"/api/v1/projects/{project_a}/analysis/requirements/generate",
        json={"need_ids": [need_id]},
        headers=analysis_headers(),
    )
    assert not_confirmed.status_code == 409


def test_provider_failure_marks_analysis_run_failed_without_partial_persistence(client):
    project_id = create_project(client, "Provider Failure")
    feedback_id = create_feedback(
        client, project_id, "Users cannot understand the mobile navigation"
    )
    failing_client = FailingRealAIClient()
    client.app.state.ai_client = failing_client
    client.app.state.analysis_dispatcher.ai_client = failing_client

    analysis = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": [feedback_id]},
        headers=analysis_headers(),
    )

    assert analysis.status_code == 202
    run_id = analysis.json()["data"]["analysis_run_id"]
    run = wait_run(client, project_id, run_id)
    assert run["status"] == "FAILED"
    assert run["model"] == "configured-production-model"
    assert "AIProviderError" in run["error_message"]
    feedback = client.get(f"/api/v1/projects/{project_id}/feedback/{feedback_id}").json()["data"]
    assert feedback["status"] == "NEW"
    needs = client.get(f"/api/v1/projects/{project_id}/needs").json()["data"]
    assert needs == []


def test_selected_feedback_is_processed_in_bounded_batches_without_record_loss(client):
    project_id = create_project(client, "Batch processing")
    feedback_ids = [
        create_feedback(client, project_id, f"Feedback item {number} needs a clearer workflow")
        for number in range(12)
    ]
    batch_client = BatchRecordingAIClient()
    client.app.state.ai_client = batch_client
    client.app.state.analysis_dispatcher.ai_client = batch_client

    response = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": feedback_ids},
        headers=analysis_headers(),
    )

    assert response.status_code == 422
    assert batch_client.batch_sizes == []
    feedback = client.get(f"/api/v1/projects/{project_id}/feedback").json()["data"]
    assert all(item["status"] == "NEW" for item in feedback)


def test_failed_feedback_batch_rolls_back_all_batch_changes(client):
    project_id = create_project(client, "Batch rollback")
    feedback_ids = [
        create_feedback(client, project_id, f"Feedback item {number} needs an improved experience")
        for number in range(11)
    ]
    batch_client = BatchRecordingAIClient(fail_on_call=2)
    client.app.state.ai_client = batch_client
    client.app.state.analysis_dispatcher.ai_client = batch_client

    response = client.post(
        f"/api/v1/projects/{project_id}/analysis/feedback",
        json={"mode": "SELECTED", "feedback_ids": feedback_ids},
        headers=analysis_headers(),
    )

    assert response.status_code == 422
    assert batch_client.batch_sizes == []
    feedback = client.get(f"/api/v1/projects/{project_id}/feedback").json()["data"]
    assert all(item["status"] == "NEW" for item in feedback)
    assert client.get(f"/api/v1/projects/{project_id}/needs").json()["data"] == []
