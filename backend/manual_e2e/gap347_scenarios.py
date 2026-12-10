"""Synthetic GAP3/4/7 fixtures published only through normal authenticated APIs."""

import time
from uuid import uuid4

from app.ai.client import StubAIClient
from app.ai.schemas.requirement_validation import RequirementValidationOutput

PURPOSE = "reqforge-gap347-disposable-fixture"
HIGH_PREFIX = "GAP7-HIGH:"


class Gap347FixtureClient(StubAIClient):
    """Explicit TEST-only provider; never installed in production's client factory."""

    model_name = "gap347-deterministic-fixture-v1"

    async def validate_requirement(self, context):
        output = await super().validate_requirement(context)
        if not context["requirement"]["title"].startswith(HIGH_PREFIX):
            return output
        data = output.model_dump(mode="json")
        data.update(
            review_priority="HIGH",
            issues=[
                {
                    "type": "MISSING_INFORMATION",
                    "severity": "HIGH",
                    "problematic_text": context["requirement"]["description"],
                    "reason": "TEST FIXTURE: unresolved acceptance criterion for Gap7.",
                    "suggestion": "Acknowledge this deterministic TEST issue with a reason.",
                    "confidence": None,
                }
            ],
        )
        return RequirementValidationOutput.model_validate(data)


def data(response, expected=200):
    if response.status_code != expected:
        raise RuntimeError(f"Fixture API failed with HTTP {response.status_code}; data retained")
    return response.json()["data"]


def wait_run(client, project, accepted):
    run_id = data(accepted, 202)["analysis_run_id"]
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        run = data(client.get(f"/api/v1/projects/{project}/analysis-runs/{run_id}"))
        if run["status"] == "COMPLETED":
            return run
        if run["status"] == "FAILED":
            raise RuntimeError("Fixture job FAILED; inspect only this disposable environment")
        time.sleep(0.05)
    raise RuntimeError("Fixture job did not finish; no cleanup or automatic replay performed")


def seed_scenarios(client, instance):
    identity = client.get("/__gap347__/identity")
    if identity.status_code != 200:
        raise RuntimeError("Not the disposable Gap347 server; no business request sent")
    actual = identity.json()
    if not (
        actual.get("purpose") == PURPOSE
        and actual.get("instance") == instance
        and actual.get("provider_class") == "Gap347FixtureClient"
        and actual.get("database_kind") == "private-sqlite"
    ):
        raise RuntimeError("Fixture server identity mismatch; no business request sent")

    def project(name):
        return data(client.post("/api/v1/projects", json={"name": name}), 201)["id"]

    def requirement(project_id, title):
        return data(
            client.post(
                f"/api/v1/projects/{project_id}/requirements",
                json={
                    "title": title,
                    "description": (
                        "Hệ thống phải ghi nhận kết quả kiểm thử "
                        "trong dự án TEST riêng này."
                    ),
                    "type": "FUNCTIONAL",
                    "need_ids": [],
                    "source_type": "MANUAL",
                },
            ),
            201,
        )

    def validate(project_id, identifier):
        return wait_run(
            client,
            project_id,
            client.post(
                f"/api/v1/projects/{project_id}/analysis/requirements/{identifier}/validate",
                headers={"Idempotency-Key": str(uuid4())},
            ),
        )

    def feedback(project_id, code):
        return data(
            client.post(
                f"/api/v1/projects/{project_id}/feedback",
                json={
                    "content": "Cho phép xem kết quả kiểm thử theo dự án.",
                    "source": "Survey",
                    "source_metadata": {
                        "schema_version": 1,
                        "survey_name": "GAP4 TEST Survey",
                        "question_code": code,
                        "reference_code": "TEST-SOURCE",
                        "platform": "WEB",
                        "rating": 4,
                    },
                },
            ),
            201,
        )

    g3 = project("GAP3: Dismiss qua Consistency Check")
    req3 = requirement(g3, "GAP3: Requirement chưa có bằng chứng")
    run3 = wait_run(
        client,
        g3,
        client.post(
            f"/api/v1/projects/{g3}/analysis/consistency", headers={"Idempotency-Key": str(uuid4())}
        ),
    )
    findings = data(client.get(f"/api/v1/projects/{g3}/consistency-findings"))
    assert len(findings) == 1 and findings[0]["status"] == "OPEN"

    g4 = project("GAP4: Metadata NEW chưa sử dụng")
    new_feedback = feedback(g4, "Q-NEW")
    used_project = project("GAP4: Metadata NEW đã dùng trong Validation")
    used_feedback = feedback(used_project, "Q-USED")
    used_req = requirement(used_project, "GAP4: Validation tiêu thụ Feedback NEW")
    used_run = validate(used_project, used_req["id"])
    used_feedback = data(
        client.get(f"/api/v1/projects/{used_project}/feedback/{used_feedback['id']}")
    )
    assert used_feedback["status"] == "NEW" and used_feedback["source_metadata_editable"] is False

    g7 = project("GAP7: HIGH OPEN và Validation OUTDATED [TEST fixture]")
    high = requirement(g7, HIGH_PREFIX + " Current, cần acknowledge và lý do")
    high_run = validate(g7, high["id"])
    outdated = requirement(g7, HIGH_PREFIX + " Edit sau Validation")
    outdated_run = validate(g7, outdated["id"])
    current = data(client.get(f"/api/v1/projects/{g7}/requirements/{outdated['id']}"))
    data(
        client.patch(
            f"/api/v1/projects/{g7}/requirements/{outdated['id']}",
            headers={"If-Match": current["content_etag"]},
            json={"description": current["description"] + " Nội dung được sửa sau Validation."},
        )
    )
    not_validated = requirement(g7, "GAP7: Chưa Validation")
    return {
        "gap3": {
            "project_id": g3,
            "requirement_id": req3["id"],
            "finding_id": findings[0]["id"],
            "run_id": run3["id"],
        },
        "gap4_new": {"project_id": g4, "feedback_id": new_feedback["id"]},
        "gap4_used": {
            "project_id": used_project,
            "feedback_id": used_feedback["id"],
            "requirement_id": used_req["id"],
            "run_id": used_run["id"],
        },
        "gap7": {
            "project_id": g7,
            "high_requirement_id": high["id"],
            "high_run_id": high_run["id"],
            "outdated_requirement_id": outdated["id"],
            "outdated_run_id": outdated_run["id"],
            "not_validated_requirement_id": not_validated["id"],
        },
    }
