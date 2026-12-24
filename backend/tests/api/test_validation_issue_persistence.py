"""Validation findings must be persisted and shown exactly as the model reported them.

The adapters here are deterministic fakes: they prove the backend stores, lists and
reconciles Issues, and that zero Issues is a valid, non-forced outcome. They say nothing
about how well a real model detects problems.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from app.ai.client import OpenAICompatibleClient, StubAIClient
from app.ai.prompts.requirement_validation import PROMPT_VERSION, SYSTEM_PROMPT
from app.ai.schemas.requirement_validation import RequirementValidationOutput
from tests.api.test_validation_evidence import (
    _create_project,
    _create_requirement,
    _start_validation,
)
from tests.unit.test_ai_client import real_settings

ISSUES = [
    {
        "type": "AMBIGUITY",
        "severity": "LOW",
        "problematic_text": "show upcoming medication reminders",
        "reason": "'upcoming' has no defined time window.",
        "suggestion": "Define the window.",
        "suggested_change": "State how far ahead reminders are shown.",
        "suggested_requirement": None,
        "confidence": 0.7,
    },
    {
        "type": "MISSING_INFORMATION",
        "severity": "MEDIUM",
        "problematic_text": None,
        "reason": "No acceptance criterion says what the user sees for each reminder.",
        "suggestion": "Add the displayed fields.",
        "suggested_change": "Ask the BA which fields are required.",
        "suggested_requirement": None,
        "confidence": 0.8,
    },
    {
        "type": "UNSUPPORTED_ASSUMPTION",
        "severity": "HIGH",
        "problematic_text": "before schedule changes",
        "reason": "No feedback or need requires showing reminders before a change.",
        "suggestion": "Confirm with the BA.",
        "suggested_change": "Remove or justify the timing.",
        "suggested_requirement": None,
        "confidence": 0.6,
    },
]


class ScriptedValidationAI(StubAIClient):
    """Returns whatever Issues the test sets; never invents any."""

    model_name = "scripted-validation"

    def __init__(self) -> None:
        self.issues: list[dict[str, Any]] = []

    async def validate_requirement(self, context: dict[str, Any]) -> RequirementValidationOutput:
        feedback_ids = list(
            dict.fromkeys(
                item["feedback_id"]
                for item in context.get("grouping_evidence", [])
                + context.get("validation_evidence_candidates", [])
            )
        )
        return RequirementValidationOutput.model_validate(
            {
                "intent_preservation": "GOOD",
                "evidence_strength": "MEDIUM",
                "review_priority": "HIGH" if self.issues else "LOW",
                "issues": self.issues,
                "evidence_assessments": [
                    {"feedback_id": item, "relation": "IRRELEVANT", "rationale": "Scripted."}
                    for item in feedback_ids
                ],
            }
        )


def _use(client, ai: ScriptedValidationAI) -> None:
    client.app.state.ai_client = ai
    client.app.state.analysis_dispatcher.ai_client = ai


def _issues(client, project: str, requirement: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project}/requirements/{requirement}/issues")
    assert response.status_code == 200
    return response.json()["data"]


def _detail(client, project: str, requirement: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project}/requirements/{requirement}")
    assert response.status_code == 200
    return response.json()["data"]


def test_reported_issues_are_stored_listed_and_visible_in_requirement_detail(client):
    ai = ScriptedValidationAI()
    ai.issues = ISSUES
    _use(client, ai)
    project = _create_project(client)
    requirement = _create_requirement(client, project)

    run = _start_validation(client, project, requirement)

    assert run["status"] == "COMPLETED"
    assert run["input_snapshot"]["prompt_version"] == PROMPT_VERSION
    assert [item["type"] for item in run["output_json"]["issues"]] == [
        "AMBIGUITY",
        "MISSING_INFORMATION",
        "UNSUPPORTED_ASSUMPTION",
    ]
    listed = {item["issue_type"]: item for item in _issues(client, project, requirement)}
    assert set(listed) == {"AMBIGUITY", "MISSING_INFORMATION", "UNSUPPORTED_ASSUMPTION"}
    assert all(item["status"] == "OPEN" for item in listed.values())
    assert listed["AMBIGUITY"]["severity"] == "LOW"
    assert listed["UNSUPPORTED_ASSUMPTION"]["severity"] == "HIGH"
    assert listed["AMBIGUITY"]["evidence"] == "show upcoming medication reminders"
    assert listed["MISSING_INFORMATION"]["evidence"] is None
    assert listed["MISSING_INFORMATION"]["suggested_change"] == (
        "Ask the BA which fields are required."
    )
    assert listed["MISSING_INFORMATION"]["confidence"] == "0.8000"
    assert all(item["source_analysis_run_id"] == run["id"] for item in listed.values())
    detail = _detail(client, project, requirement)
    assert len(detail["issues"]) == 3
    assert detail["validation_outdated"] is False
    assert detail["latest_validation_run_id"] == run["id"]


def test_zero_issues_is_a_valid_result_and_is_not_forced(client):
    ai = ScriptedValidationAI()
    _use(client, ai)
    project = _create_project(client)
    requirement = _create_requirement(client, project)

    run = _start_validation(client, project, requirement)

    assert run["status"] == "COMPLETED"
    assert run["output_json"]["issues"] == []
    assert _issues(client, project, requirement) == []
    detail = _detail(client, project, requirement)
    assert detail["issues"] == []
    assert detail["validation_outdated"] is False


def test_revalidation_with_no_findings_resolves_open_issues_without_deleting_history(client):
    ai = ScriptedValidationAI()
    ai.issues = ISSUES
    _use(client, ai)
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    first = _start_validation(client, project, requirement)
    first_ids = {item["id"] for item in _issues(client, project, requirement)}
    assert len(first_ids) == 3

    ai.issues = []
    second = _start_validation(client, project, requirement)

    assert second["id"] != first["id"]
    after = _issues(client, project, requirement)
    assert {item["id"] for item in after} == first_ids
    assert {item["status"] for item in after} == {"RESOLVED"}
    runs = client.get(f"/api/v1/projects/{project}/analysis-runs").json()["data"]
    assert {first["id"], second["id"]} <= {item["id"] for item in runs}


def test_validation_prompt_asks_for_each_quality_check_but_never_requires_findings():
    prompt = " ".join(SYSTEM_PROMPT.split())
    for check in ("MISSING_INFORMATION", "AMBIGUITY", "UNSUPPORTED_ASSUMPTION", "CONFLICT"):
        assert check in prompt
    assert "acceptance criterion" in prompt
    assert "exact verbatim substring" in prompt
    assert "HIGH when" in prompt and "MEDIUM when" in prompt
    # Zero findings must stay an explicit, allowed answer.
    assert "return an empty `issues` list" in prompt
    assert "not invent findings" in prompt


def test_provider_issues_survive_adapter_parsing_unchanged():
    requests: list[dict[str, Any]] = []
    output = {
        "intent_preservation": "GOOD",
        "evidence_strength": "LOW",
        "review_priority": "HIGH",
        "issues": ISSUES,
        "evidence_assessments": [],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(output)}}]}
        )

    client = OpenAICompatibleClient(real_settings(), httpx.MockTransport(handler))

    async def run():
        try:
            return await client.validate_requirement(
                {"requirement": {"description": "Show upcoming reminders."}}
            )
        finally:
            await client.close()

    result = asyncio.run(run())

    assert [item.type.value for item in result.issues] == [
        "AMBIGUITY",
        "MISSING_INFORMATION",
        "UNSUPPORTED_ASSUMPTION",
    ]
    assert result.issues[1].problematic_text is None
    system = requests[0]["messages"][0]["content"]
    assert system == SYSTEM_PROMPT and requests[0]["temperature"] == 0
