"""Public business workflows on per-test SQLite; no inserted Finding/High Issue rows."""

from copy import deepcopy
from uuid import uuid4

import pytest

from manual_e2e.gap347_scenarios import (
    PURPOSE,
    Gap347FixtureClient,
    data,
    seed_scenarios,
    wait_run,
)


def scenarios(client):
    fixture = Gap347FixtureClient()
    client.app.state.ai_client = fixture
    client.app.state.analysis_dispatcher.ai_client = fixture
    instance = str(uuid4())
    client.app.add_api_route(
        "/__gap347__/identity",
        lambda: {
            "purpose": PURPOSE,
            "instance": instance,
            "database_kind": "private-sqlite",
            "provider_class": type(fixture).__name__,
        },
    )
    return seed_scenarios(client, instance)


def test_finding_created_by_real_job_dismiss_requires_reason_and_rerun_keeps_history(client):
    actor = data(client.get("/api/v1/auth/me"))["id"]
    s = scenarios(client)["gap3"]
    root = f"/api/v1/projects/{s['project_id']}"
    path = root + f"/consistency-findings/{s['finding_id']}"
    original = data(client.get(path))
    assert original["status"] == "OPEN"
    assert original["finding_type"] == "REQUIREMENT_WITHOUT_EVIDENCE"
    assert original["analysis_run_id"] == s["run_id"]
    for reason in (None, "", " \n "):
        assert client.post(path + "/dismiss", json={"reason": reason}).status_code == 422
    dismissed = data(client.post(path + "/dismiss", json={"reason": "  BA accepts TEST backlog  "}))
    assert dismissed["resolution_note"] == "BA accepts TEST backlog"
    assert dismissed["resolved_at"] and dismissed["resolved_by_id"]
    assert dismissed["resolved_by_id"] == actor
    assert client.post(path + "/dismiss", json={"reason": "overwrite"}).status_code == 409
    wait_run(
        client,
        s["project_id"],
        client.post(root + "/analysis/consistency", headers={"Idempotency-Key": str(uuid4())}),
    )
    findings = data(client.get(root + "/consistency-findings"))
    new = next(row for row in findings if row["status"] == "OPEN")
    assert new["id"] != s["finding_id"]
    assert new["evaluation_fingerprint"] == dismissed["evaluation_fingerprint"]
    assert new["related_dismissals"][0]["id"] == s["finding_id"]
    assert data(client.get(path)) == dismissed


def test_metadata_roundtrip_and_new_feedback_consumed_by_validation_is_read_only(client):
    s = scenarios(client)
    new = s["gap4_new"]
    path = f"/api/v1/projects/{new['project_id']}/feedback/{new['feedback_id']}"
    original = data(client.get(path))
    assert original["source_metadata_editable"] is True
    metadata = {**original["source_metadata"], "question_code": "Q-EDIT", "rating": 5}
    saved = data(client.patch(path, json={"source_metadata": metadata}))
    assert saved["source_metadata"]["question_code"] == "Q-EDIT"
    assert data(client.get(path))["source_metadata"]["rating"] == 5
    assert saved["origin"] == original["origin"] and saved["notes"] == original["notes"]
    assert data(client.patch(path, json={"source_metadata": None}))["source_metadata"] is None

    used = s["gap4_used"]
    used_path = f"/api/v1/projects/{used['project_id']}/feedback/{used['feedback_id']}"
    run_path = f"/api/v1/projects/{used['project_id']}/analysis-runs/{used['run_id']}"
    before = data(client.get(used_path))
    historical = deepcopy(data(client.get(run_path)))
    assert before["status"] == "NEW" and before["source_metadata_editable"] is False
    for value in (None, {"question_code": "cannot-change"}):
        rejected = client.patch(
            used_path, json={"content": "Must not partially save", "source_metadata": value}
        )
        assert rejected.status_code == 409
        assert rejected.json()["error"]["details"]["reason"] == "analysis_history"
    assert data(client.get(used_path))["source_metadata"] == before["source_metadata"]
    assert data(client.get(used_path))["content"] == before["content"]
    assert data(client.get(run_path)) == historical
    # Existing Gap1 live-content edit behavior is intentionally retained.
    assert client.patch(used_path, json={"content": "Edited live content only"}).status_code == 200
    assert data(client.get(run_path)) == historical


def test_high_and_outdated_are_created_through_validation_pipeline_not_sql(client):
    actor = data(client.get("/api/v1/auth/me"))["id"]
    s = scenarios(client)["gap7"]
    root = f"/api/v1/projects/{s['project_id']}/requirements"
    path = root + f"/{s['high_requirement_id']}"
    before = data(client.get(path))
    assert not before["validation_outdated"]
    high = [i for i in before["issues"] if i["severity"] == "HIGH" and i["status"] == "OPEN"]
    assert len(high) == 1 and high[0]["source_analysis_run_id"] == s["high_run_id"]
    assert client.post(path + "/approve", json={}).status_code == 409
    for note in (None, "", " \n "):
        rejected = client.post(
            path + "/approve", json={"acknowledge_open_high_issues": True, "review_note": note}
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "APPROVAL_REASON_REQUIRED"
    approved = data(
        client.post(
            path + "/approve",
            headers={"If-Match": before["content_etag"]},
            json={"acknowledge_open_high_issues": True, "review_note": "  Accept TEST risk  "},
        )
    )
    assert approved["status"] == "APPROVED" and approved["review_note"] == "Accept TEST risk"
    assert approved["current_version_number"] == before["current_version_number"]
    history = data(client.get(path + "/review-decisions"))
    assert history[0]["validation_status_snapshot"] == "CURRENT"
    assert history[0]["reviewer_id"] == actor
    assert history[0]["proposal_snapshot"]["approval_context"]["open_high_issue_ids"] == [
        high[0]["id"]
    ]

    outdated = root + f"/{s['outdated_requirement_id']}"
    assert data(client.get(outdated))["validation_outdated"]
    assert (
        client.post(
            outdated + "/approve",
            json={
                "acknowledge_open_high_issues": True,
                "acknowledge_outdated_validation": True,
                "review_note": "Cannot override",
            },
        ).status_code
        == 409
    )
    not_validated = root + f"/{s['not_validated_requirement_id']}"
    assert client.post(not_validated + "/approve", json={}).status_code == 409


def test_seed_guard_refuses_ordinary_or_old_manual_app_before_business_writes(client):
    with pytest.raises(RuntimeError, match="Not the disposable"):
        seed_scenarios(client, "unknown")
