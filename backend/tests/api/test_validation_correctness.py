from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.ai.client import StubAIClient
from app.core.exceptions import InvalidStateTransition
from app.db.models import (
    AnalysisRun,
    FeedbackNeedLink,
    Requirement,
    ReviewDecisionEvent,
    User,
    UserNeed,
)
from app.db.models.enums import UserNeedStatus
from app.modules.requirements.repository import RequirementRepository
from app.modules.requirements.schemas import RequirementApprovalRequest, RequirementUpdate
from app.modules.requirements.service import RequirementService
from tests.api.requirement_helpers import patch_requirement
from tests.api.test_validation_evidence import (
    _create_feedback,
    _create_project,
    _create_requirement,
    _start_validation,
    _wait_run,
)


def _detail(client, project_id, requirement_id):
    response = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}")
    assert response.status_code == 200
    return response.json()["data"]


def _history(client, project_id, requirement_id):
    return client.get(
        f"/api/v1/projects/{project_id}/requirements/{requirement_id}/review-decisions"
    ).json()["data"]


def test_approve_metadata_keeps_validation_current_in_detail_and_live_report(client):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    assert run["status"] == "COMPLETED"
    assert run["input_snapshot"]["requirement_content_fingerprint"]["sha256"]
    assert not _detail(client, project, requirement)["validation_outdated"]
    path = f"/api/v1/projects/{project}/requirements/{requirement}"
    assert client.post(f"{path}/approve", json={}).status_code == 200
    # Mimic PostgreSQL metadata update time, avoiding SQLite's second precision masking the bug.
    with client.app.state.session_factory() as session:
        row = session.get(Requirement, UUID(requirement))
        row.updated_at = datetime.now(UTC) + timedelta(seconds=5)
        session.commit()
    detail = _detail(client, project, requirement)
    assert detail["status"] == "APPROVED"
    assert not detail["validation_outdated"]
    assert detail["latest_validation_run_id"] == run["id"]
    report = client.get(f"/api/v1/projects/{project}/report").json()["data"]
    assert report["approved_requirement_set"][0]["validation_outdated"] is False
    assert _history(client, project, requirement)[0]["validation_analysis_run_id"] == run["id"]


def test_edit_revalidate_reopen_preserves_all_review_snapshots(client):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    path = f"/api/v1/projects/{project}/requirements/{requirement}"
    first_run = _start_validation(client, project, requirement)
    assert (
        patch_requirement(
            client, path, json={"description": "The system shall preview the next reminders."}
        ).status_code
        == 200
    )
    assert _detail(client, project, requirement)["validation_outdated"]
    assert client.post(f"{path}/approve", json={}).status_code == 409
    second_run = _start_validation(client, project, requirement)
    assert client.post(f"{path}/approve", json={}).status_code == 200
    first_event = deepcopy(_history(client, project, requirement)[0])
    assert client.post(f"{path}/reopen").status_code == 200
    assert _detail(client, project, requirement)["validation_outdated"]
    assert client.post(f"{path}/approve", json={}).status_code == 409
    reopened_event = deepcopy(_history(client, project, requirement)[0])
    third_run = _start_validation(client, project, requirement)
    assert client.post(f"{path}/approve", json={}).status_code == 200
    history = _history(client, project, requirement)
    assert [event["decision"] for event in history] == ["APPROVED", "REOPENED", "APPROVED"]
    assert [event["validation_analysis_run_id"] for event in history] == [
        third_run["id"],
        second_run["id"],
        second_run["id"],
    ]
    assert history[1] == reopened_event
    assert history[2] == first_event
    assert first_run["id"] != second_run["id"]


class PausedValidationAI(StubAIClient):
    def __init__(self):
        self.started = Event()
        self.release = Event()

    async def validate_requirement(self, context):
        self.started.set()
        for _ in range(500):
            if self.release.is_set():
                return await super().validate_requirement(context)
            await asyncio.sleep(0.01)
        raise AssertionError("test must release validation")


def test_edit_while_validation_is_running_never_accepts_old_content(client):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    provider = PausedValidationAI()
    client.app.state.analysis_dispatcher.ai_client = provider
    started = client.post(
        f"/api/v1/projects/{project}/analysis/requirements/{requirement}/validate",
        headers={"Idempotency-Key": str(uuid4())},
    ).json()["data"]["analysis_run_id"]
    try:
        assert provider.started.wait(timeout=3)
        path = f"/api/v1/projects/{project}/requirements/{requirement}"
        assert (
            patch_requirement(
                client, path, json={"title": "Edited during AI validation"}
            ).status_code
            == 200
        )
    finally:
        provider.release.set()
    run = _wait_run(client, project, started)
    assert run["status"] == "COMPLETED"
    assert run["input_snapshot"]["context"]["requirement"]["title"] != "Edited during AI validation"
    assert _detail(client, project, requirement)["validation_outdated"]
    assert client.post(f"{path}/approve", json={}).status_code == 409
    assert _history(client, project, requirement) == []


def test_new_feedback_edit_keeps_historical_content_and_status(client):
    project = _create_project(client)
    feedback = _create_feedback(client, project, "Original evidence for previewing reminders.")
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    snapshot = deepcopy(run["input_snapshot"])
    feedback_path = f"/api/v1/projects/{project}/feedback/{feedback}"
    assert (
        client.patch(
            feedback_path, json={"content": "Completely different live feedback."}
        ).status_code
        == 200
    )
    assert client.post(f"{feedback_path}/archive").status_code == 200
    evidence = _detail(client, project, requirement)["validation_evidence"][0]
    assert evidence["feedback_content"] == "Original evidence for previewing reminders."
    assert evidence["feedback_status"] == "NEW"
    assert evidence["snapshot_available"] is True
    persisted = client.get(f"/api/v1/projects/{project}/analysis-runs/{run['id']}").json()["data"]
    assert persisted["input_snapshot"] == snapshot
    assert (
        client.get(feedback_path).json()["data"]["content"] == "Completely different live feedback."
    )


def test_missing_evidence_snapshot_is_explicit_and_never_filled_with_live_data(client):
    project = _create_project(client)
    _create_feedback(client, project, "Only the live content exists in this legacy fixture.")
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    # Simulate an old/incomplete test run; no production history is rewritten.
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, UUID(run["id"]))
        row.input_snapshot = {"requirement_id": requirement}
        session.commit()
    detail = _detail(client, project, requirement)
    assert detail["validation_outdated"]
    assert detail["latest_validation_run_id"] == run["id"]
    assert detail["validation_evidence"][0]["feedback_content"] is None
    assert detail["validation_evidence"][0]["feedback_status"] is None
    assert detail["validation_evidence"][0]["snapshot_available"] is False
    assert (
        client.post(
            f"/api/v1/projects/{project}/requirements/{requirement}/approve", json={}
        ).status_code
        == 409
    )


def test_both_origins_use_one_selected_run_even_when_a_newer_run_exists(client):
    project = _create_project(client)
    feedback = _create_feedback(client, project, "First snapshot of medication reminders.")
    with client.app.state.session_factory() as session:
        need = UserNeed(
            project_id=UUID(project),
            title="Reminder preview",
            description="Preview reminders.",
            status=UserNeedStatus.CONFIRMED,
        )
        session.add(need)
        session.flush()
        session.add(FeedbackNeedLink(feedback_id=UUID(feedback), need_id=need.id))
        session.commit()
        need_id = str(need.id)
    requirement = _create_requirement(client, project, [need_id])
    first = _start_validation(client, project, requirement)
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{feedback}",
            json={"content": "Second snapshot: updated source evidence."},
        ).status_code
        == 200
    )
    second = _start_validation(client, project, requirement)
    assert second["id"] != first["id"]
    latest = _detail(client, project, requirement)
    assert latest["latest_validation_run_id"] == second["id"]
    assert {row["feedback_content"] for row in latest["validation_evidence"]} == {
        "Second snapshot: updated source evidence."
    }
    with client.app.state.session_factory() as session:
        old_run = session.get(AnalysisRun, UUID(first["id"]))
        assert old_run.input_snapshot == first["input_snapshot"]
        # Model a newer completion between currency lookup and evidence retrieval.
        with patch.object(
            RequirementRepository, "latest_validation_run", return_value=old_run
        ) as lookup:
            detail = _detail(client, project, requirement)
        lookup.assert_called_once()
    assert detail["latest_validation_run_id"] == first["id"]
    assert {row["evidence_origin"] for row in detail["validation_evidence"]} == {
        "GROUPING_EVIDENCE",
        "VALIDATION_EVIDENCE",
    }
    assert {row["feedback_content"] for row in detail["validation_evidence"]} == {
        "First snapshot of medication reminders."
    }


def test_legacy_context_without_status_or_fingerprint_remains_readable(client):
    project = _create_project(client)
    _create_feedback(client, project, "Medication reminders must show the next dose clearly.")
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, UUID(run["id"]))
        snapshot = deepcopy(row.input_snapshot)
        snapshot.pop("requirement_content_fingerprint")
        snapshot.pop("validation_context_captured_at")
        for candidate in snapshot["context"]["validation_evidence_candidates"]:
            candidate.pop("status")
        row.input_snapshot = snapshot
        session.commit()
    detail = _detail(client, project, requirement)
    assert detail["validation_outdated"] is False
    evidence = detail["validation_evidence"][0]
    assert evidence["snapshot_available"] is True
    assert evidence["feedback_status"] is None
    assert evidence["feedback_content"] == "Medication reminders must show the next dose clearly."


@pytest.mark.parametrize("approve_first", [True, False])
def test_stale_sessions_reload_content_and_lifecycle_before_edit_or_approve(client, approve_first):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    _start_validation(client, project, requirement)
    with client.app.state.session_factory() as stale:
        # Hold the old ORM instance while another transaction completes.
        old = stale.get(Requirement, UUID(requirement))
        user_id = stale.scalar(select(User.id).where(User.email == "test@example.com"))
        path = f"/api/v1/projects/{project}/requirements/{requirement}"
        if approve_first:
            assert client.post(f"{path}/approve", json={}).status_code == 200

            def action():
                return RequirementService(stale).update(
                    UUID(project),
                    old.id,
                    RequirementUpdate(description="Unvalidated stale edit"),
                    user_id,
                )
        else:
            assert (
                patch_requirement(
                    client, path, json={"description": "New content committed before approval."}
                ).status_code
                == 200
            )

            def action():
                return RequirementService(stale).approve(
                    UUID(project), old.id, RequirementApprovalRequest(), user_id
                )

        with pytest.raises(InvalidStateTransition):
            action()
        stale.rollback()
    history = _history(client, project, requirement)
    assert len(history) == (1 if approve_first else 0)


def test_failed_approval_commit_rolls_back_status_and_validation_provenance(client):
    project = _create_project(client)
    requirement = _create_requirement(client, project)
    run = _start_validation(client, project, requirement)
    with client.app.state.session_factory() as session:
        user_id = session.scalar(select(User.id).where(User.email == "test@example.com"))
        with patch.object(session, "commit", side_effect=RuntimeError("forced failure")):
            with pytest.raises(RuntimeError):
                RequirementService(session).approve(
                    UUID(project), UUID(requirement), RequirementApprovalRequest(), user_id
                )
        session.rollback()
        assert (
            session.scalar(
                select(ReviewDecisionEvent).where(
                    ReviewDecisionEvent.subject_id == UUID(requirement)
                )
            )
            is None
        )
    detail = _detail(client, project, requirement)
    assert detail["status"] == "NEEDS_REVIEW"
    assert detail["latest_validation_run_id"] == run["id"]
    assert detail["validation_outdated"] is False
