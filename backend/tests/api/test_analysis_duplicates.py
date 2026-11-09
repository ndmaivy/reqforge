from copy import deepcopy
from uuid import UUID, uuid4

import pytest

from app.ai.client import StubAIClient
from app.core.exceptions import AIProviderError
from app.db.models import AnalysisRun
from tests.api.test_validation_evidence import _create_feedback, _create_project


def stop_worker(client):
    client.portal.call(client.app.state.analysis_worker.stop)


def dispatch(client, run_id):
    client.portal.call(client.app.state.analysis_dispatcher.dispatch, UUID(run_id))


def start(client, project, operation, identifier, key=None):
    route = "feedback" if operation == "feedback" else "requirements/generate"
    payload = (
        {"mode": "SELECTED", "feedback_ids": [identifier]}
        if operation == "feedback"
        else {"need_ids": [identifier]}
    )
    return client.post(
        f"/api/v1/projects/{project}/analysis/{route}",
        json=payload,
        headers={"Idempotency-Key": key or str(uuid4())},
    )


def run_data(client, project, run_id):
    return client.get(f"/api/v1/projects/{project}/analysis-runs/{run_id}").json()["data"]


def setup_input(client, operation):
    stop_worker(client)
    project = _create_project(client)
    feedback = _create_feedback(client, project, "Users need a preview of medication reminders.")
    if operation == "feedback":
        return project, feedback
    run = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    dispatch(client, run)
    need = client.get(f"/api/v1/projects/{project}/needs").json()["data"][0]["id"]
    assert client.post(f"/api/v1/projects/{project}/needs/{need}/confirm").status_code == 200
    return project, need


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_different_keys_cannot_reserve_same_input_or_repeat_completed_work(client, operation):
    project, identifier = setup_input(client, operation)
    key = str(uuid4())
    first = start(client, project, operation, identifier, key)
    assert first.status_code == 202
    run_id = first.json()["data"]["analysis_run_id"]
    replay = start(client, project, operation, identifier, key)
    assert replay.status_code == 202 and replay.json()["data"]["analysis_run_id"] == run_id
    assert start(client, project, operation, identifier).status_code == 409
    dispatch(client, run_id)
    before = deepcopy(run_data(client, project, run_id))
    assert before["status"] == "COMPLETED"
    assert start(client, project, operation, identifier).status_code == 409
    dispatch(client, run_id)
    assert run_data(client, project, run_id) == before
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 1


class FailingAI(StubAIClient):
    async def analyze_feedback(self, context):
        raise AIProviderError("Simulated provider failure")

    async def generate_requirements(self, context):
        raise AIProviderError("Simulated provider failure")


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_failed_run_allows_new_key_retry_without_rewriting_old_run(client, operation):
    project, identifier = setup_input(client, operation)
    client.app.state.analysis_dispatcher.ai_client = FailingAI()
    key = str(uuid4())
    run_id = start(client, project, operation, identifier, key).json()["data"]["analysis_run_id"]
    dispatch(client, run_id)
    failed = deepcopy(run_data(client, project, run_id))
    assert failed["status"] == "FAILED"
    replay = start(client, project, operation, identifier, key)
    assert replay.json()["data"]["analysis_run_id"] == run_id
    client.app.state.analysis_dispatcher.ai_client = StubAIClient()
    retry = start(client, project, operation, identifier)
    assert retry.status_code == 202
    retry_id = retry.json()["data"]["analysis_run_id"]
    assert retry_id != run_id
    dispatch(client, retry_id)
    assert run_data(client, project, retry_id)["status"] == "COMPLETED"
    assert run_data(client, project, run_id) == failed


def test_archive_pending_feedback_fails_before_provider_and_preserves_archive(client):
    project, identifier = setup_input(client, "feedback")
    run_id = start(client, project, "feedback", identifier).json()["data"]["analysis_run_id"]
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{identifier}/archive").status_code == 200
    )
    # This provider would produce a distinguishable failure if called.
    client.app.state.analysis_dispatcher.ai_client = FailingAI()
    dispatch(client, run_id)
    failed = run_data(client, project, run_id)
    assert failed["status"] == "FAILED"
    assert failed["error_code"] == "INVALIDSTATETRANSITION"
    assert (
        client.get(f"/api/v1/projects/{project}/feedback/{identifier}").json()["data"]["status"]
        == "ARCHIVED"
    )
    assert client.get(f"/api/v1/projects/{project}/needs").json()["meta"]["total"] == 0


def test_pending_generation_rechecks_requirement_links_before_provider(client):
    project, need = setup_input(client, "generation")
    run_id = start(client, project, "generation", need).json()["data"]["analysis_run_id"]
    manual = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "Manual requirement",
            "description": "Users shall preview reminders.",
            "type": "FUNCTIONAL",
            "need_ids": [need],
        },
    )
    assert manual.status_code == 201
    before = client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json()
    client.app.state.analysis_dispatcher.ai_client = FailingAI()
    dispatch(client, run_id)
    assert run_data(client, project, run_id)["error_code"] == "INVALIDSTATETRANSITION"
    assert client.get(f"/api/v1/projects/{project}/requirements").json()["meta"]["total"] == 1
    assert client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json() == before


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_automatic_retry_keeps_input_reserved_until_terminal_state(client, operation):
    project, identifier = setup_input(client, operation)
    client.app.state.settings.analysis_max_attempts = 2
    client.app.state.analysis_dispatcher.ai_client = FailingAI()
    run_id = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    dispatch(client, run_id)
    assert run_data(client, project, run_id)["status"] == "PENDING"
    assert start(client, project, operation, identifier).status_code == 409
    with client.app.state.session_factory() as session:
        session.get(AnalysisRun, UUID(run_id)).next_attempt_at = None
        session.commit()
    client.app.state.analysis_dispatcher.ai_client = StubAIClient()
    dispatch(client, run_id)
    result = run_data(client, project, run_id)
    assert result["status"] == "COMPLETED" and result["attempt_count"] == 2


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_legacy_duplicate_pending_runs_cannot_publish_duplicate_artifacts(client, operation):
    project, identifier = setup_input(client, operation)
    first = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    with client.app.state.session_factory() as session:
        original = session.get(AnalysisRun, UUID(first))
        legacy = AnalysisRun(
            project_id=original.project_id,
            analysis_type=original.analysis_type,
            model=original.model,
            created_by_id=original.created_by_id,
            idempotency_key=str(uuid4()),
            input_snapshot=deepcopy(original.input_snapshot),
            max_attempts=1,
        )
        session.add(legacy)
        session.commit()
        second = str(legacy.id)
    dispatch(client, first)
    completed = deepcopy(run_data(client, project, first))
    dispatch(client, second)
    assert run_data(client, project, second)["status"] == "FAILED"
    assert run_data(client, project, first) == completed
    entity = "needs" if operation == "feedback" else "requirements"
    assert client.get(f"/api/v1/projects/{project}/{entity}").json()["meta"]["total"] == 1


def test_new_only_skips_reserved_feedback_and_partial_overlap_is_atomic(client):
    project, first = setup_input(client, "feedback")
    second = _create_feedback(client, project, "Users need a monthly history export.")
    start(client, project, "feedback", first)
    route = f"/api/v1/projects/{project}/analysis/feedback"
    assert (
        client.post(
            route,
            headers={"Idempotency-Key": str(uuid4())},
            json={
                "mode": "SELECTED",
                "feedback_ids": [first, second],
            },
        ).status_code
        == 409
    )
    accepted = client.post(
        route,
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "mode": "NEW_ONLY",
        },
    )
    assert accepted.status_code == 202
    queued = run_data(client, project, accepted.json()["data"]["analysis_run_id"])
    assert queued["input_snapshot"]["feedback_ids"] == [second]


@pytest.mark.parametrize("operation", ["feedback", "generation"])
def test_archived_project_invalidates_pending_inputs_before_provider(client, operation):
    project, identifier = setup_input(client, operation)
    run_id = start(client, project, operation, identifier).json()["data"]["analysis_run_id"]
    assert client.post(f"/api/v1/projects/{project}/archive").status_code == 200
    client.app.state.analysis_dispatcher.ai_client = FailingAI()
    dispatch(client, run_id)
    result = run_data(client, project, run_id)
    assert result["status"] == "FAILED" and result["error_code"] == "INVALIDSTATETRANSITION"
