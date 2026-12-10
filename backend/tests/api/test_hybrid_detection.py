from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import (
    Feedback,
    FeedbackConflictReviewEvent,
    FeedbackDetectionRun,
    FeedbackExclusion,
)
from app.db.models.enums import FeedbackStatus
from tests.api.test_conflict_review import apply, preview
from tests.api.test_feedback_contradictions import endpoint, record
from tests.api.test_projects_feedback import create_project
from tests.unit.test_hybrid_contradictions import Fake


def setup(client):
    client.app.state.settings.contradiction_llm_enabled = True
    client.app.state.ai_client = Fake()
    project = create_project(client)["id"]
    rows = sorted(
        [
            record(client, project, t)
            for t in ("Bắt buộc OTP khi đăng nhập.", "Đăng nhập không cần OTP.")
        ],
        key=lambda r: r["id"],
    )
    return project, rows


def detect(client, project, key="one", **extra):
    return client.post(
        f"/api/v1/projects/{project}/feedback/contradiction-detections",
        json={"idempotency_key": key, **extra},
    )


def test_explicit_detection_no_get_calls_no_feedback_changes_or_automatic_exclusion(client):
    project, rows = setup(client)
    before = deepcopy(rows)
    for _ in range(2):
        assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    assert not client.app.state.ai_client.calls
    result = detect(client, project)
    assert result.status_code == 200, result.text
    run = result.json()["data"]
    assert run["status"] == "COMPLETED" and len(run["results"]) == 1
    assert detect(client, project).json()["data"]["id"] == run["id"]
    assert len(client.app.state.ai_client.calls) == 1
    listing = client.get(endpoint(project)).json()
    assert listing["meta"]["total"] == listing["pending_pair_count"] == 1
    assert listing["data"][0]["detection_source"] == "LLM"
    assert listing["data"][0]["assessment"] == "LLM_SUGGESTION_NEEDS_BA_REVIEW"
    assert (
        client.get(
            f"/api/v1/projects/{project}/feedback/contradiction-detections/{run['id']}"
        ).status_code
        == 200
    )
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 0
        assert [
            (
                session.get(Feedback, UUID(r["id"])).content,
                session.get(Feedback, UUID(r["id"])).status.value,
            )
            for r in rows
        ] == [(r["content"], r["status"]) for r in before]
    client.app.state.settings.contradiction_llm_enabled = False
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    assert detect(client, project, "disabled").status_code == 409


def test_llm_pair_uses_existing_ba_policy_and_retains_original_history(client):
    project, rows = setup(client)
    assert detect(client, project).status_code == 200
    original = preview(client, project, rows)
    assert original["pair_available"]
    first = apply(client, project, rows, "NEEDS_CLARIFICATION", note="Xác minh phạm vi")
    assert first.status_code == 200, first.text
    historical = first.json()["data"]["latest_event"]
    assert historical["snapshot"]["pair"]["llm_result"]["prompt_version"]
    assert apply(client, project, rows, token=original["token"]).status_code == 409
    second = apply(client, project, rows)
    assert second.status_code == 200, second.text
    assert second.json()["data"]["feedback"][1]["excluded"]
    assert client.get(endpoint(project)).json()["data"][0]["review"]["status"] == "RESOLVED"
    with client.app.state.session_factory() as session:
        assert (
            session.get(FeedbackConflictReviewEvent, UUID(historical["id"])).snapshot
            == historical["snapshot"]
        )
        assert session.scalar(select(func.count()).select_from(FeedbackConflictReviewEvent)) == 2
    assert apply(client, project, rows).status_code == 409


@pytest.mark.parametrize("mutation", ["edit", "archive", "analyzed"])
def test_source_changes_invalidate_detection_and_used_feedback_cannot_be_excluded(client, mutation):
    project, rows = setup(client)
    assert detect(client, project).status_code == 200
    old = preview(client, project, rows)
    if mutation == "edit":
        assert (
            client.patch(
                f"/api/v1/projects/{project}/feedback/{rows[1]['id']}",
                json={"context": "Scope changed"},
            ).status_code
            == 200
        )
    else:
        with client.app.state.session_factory() as session:
            session.get(Feedback, UUID(rows[1]["id"])).status = (
                FeedbackStatus.ARCHIVED if mutation == "archive" else FeedbackStatus.ANALYZED
            )
            session.commit()
    response = apply(client, project, rows, token=old["token"])
    assert response.status_code == 409
    if mutation != "analyzed":
        assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    else:
        assert apply(client, project, rows).status_code == 409
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0


def test_rules_merged_without_duplicate_and_paging_pending_before_resolved(client):
    project, rows = setup(client)
    for text in [
        "Cho phép thông báo",
        "Không cho phép thông báo",
        "Cho phép đăng nhập Google",
        "Không cho phép đăng nhập Google",
    ]:
        record(client, project, text)
    detect(client, project)
    # Fake deliberately classifies unrelated candidates as positive: orchestration must
    # not pretend its semantic accuracy is real. All outputs still need BA review.
    first = client.get(endpoint(project), params={"page_size": 100}).json()
    pairs = first["data"]
    assert len({(p["feedback_a"]["id"], p["feedback_b"]["id"]) for p in pairs}) == len(pairs)
    assert sum(p["detection_source"] == "RULE" for p in pairs) == 2
    apply(client, project, rows)
    all_rows = client.get(endpoint(project), params={"page_size": 100}).json()["data"]
    assert all_rows[-1]["review"]["status"] == "RESOLVED"
    paged = []
    for page in range(1, len(all_rows) + 2):
        paged += client.get(endpoint(project), params={"page_size": 1, "page": page}).json()["data"]
    assert paged == all_rows
    assert client.get(endpoint(project), params={"page": 10**12}).json()["data"] == []


@pytest.mark.parametrize("relation", ["NO_CONFLICT", "UNCERTAIN"])
def test_nonpositive_detections_never_authorize_ba_exclusion(client, relation):
    project, rows = setup(client)
    client.app.state.ai_client = Fake(relation)
    assert detect(client, project).status_code == 200
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    assert not preview(client, project, rows)["pair_available"]
    assert apply(client, project, rows).status_code == 409


def test_external_processing_requires_both_optins_and_never_calls_without_them(client):
    project, _ = setup(client)
    client.app.state.settings.llm_provider = "openai_compatible"
    assert detect(client, project).status_code == 409
    assert detect(client, project, allow_external_processing=True).status_code == 409
    client.app.state.settings.contradiction_allow_external = True
    assert detect(client, project).status_code == 409
    assert not client.app.state.ai_client.calls
    assert detect(client, project, allow_external_processing=True).status_code == 200


def test_viewer_nonmember_and_cross_project_run_permissions(client):
    project, _ = setup(client)
    run = detect(client, project).json()["data"]["id"]
    other = create_project(client)["id"]
    assert (
        client.get(f"/api/v1/projects/{other}/feedback/contradiction-detections/{run}").status_code
        == 404
    )
    account = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Viewer",
            "email": "hybrid-viewer@example.test",
            "password": "test-password-123",
        },
    ).json()["data"]
    owner = client.headers["Authorization"]
    client.headers["Authorization"] = "Bearer " + account["access_token"]
    assert detect(client, project, "other").status_code == 404
    client.headers["Authorization"] = owner
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "hybrid-viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    client.headers["Authorization"] = "Bearer " + account["access_token"]
    assert detect(client, project, "viewer").status_code == 403
    assert client.get(endpoint(project)).status_code == 200
    assert (
        client.get(
            f"/api/v1/projects/{project}/feedback/contradiction-detections/{run}"
        ).status_code
        == 200
    )


def test_bounded_pool_text_size_inflight_and_abandoned_run(client):
    project, _ = setup(client)
    client.app.state.settings.contradiction_max_feedback = 2
    record(client, project, "Another feedback")
    assert detect(client, project).status_code == 409
    client.app.state.settings.contradiction_max_feedback = 200
    with client.app.state.session_factory() as session:
        item = session.scalar(select(Feedback).where(Feedback.project_id == UUID(project)))
        item.content = "x" * 3001
        session.commit()
    assert detect(client, project).status_code == 409
    with client.app.state.session_factory() as session:
        item = session.scalar(select(Feedback).where(Feedback.project_id == UUID(project)))
        item.content = "Restored test input"
        session.commit()
    assert detect(client, project).status_code == 200
    with client.app.state.session_factory() as session:
        run = session.scalar(select(FeedbackDetectionRun))
        run.status = "RUNNING"
        run.snapshot = {
            **run.snapshot,
            "deadline": (datetime.now(UTC) + timedelta(minutes=1)).isoformat(),
        }
        session.commit()
    assert detect(client, project, "busy").status_code == 409
    # The same key is a read, not a repeated provider call.
    calls = len(client.app.state.ai_client.calls)
    client.app.state.rate_limiter._windows.clear()
    assert detect(client, project).json()["data"]["status"] == "RUNNING"
    assert len(client.app.state.ai_client.calls) == calls
    with client.app.state.session_factory() as session:
        run = session.scalar(select(FeedbackDetectionRun))
        run.snapshot = {
            **run.snapshot,
            "deadline": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        }
        session.commit()
    assert detect(client, project, "recovery").status_code == 200
    with client.app.state.session_factory() as session:
        assert session.get(FeedbackDetectionRun, run.id).status == "FAILED"


def test_replaying_expired_run_marks_failed_without_repeating_paid_work(client):
    project, _ = setup(client)
    assert detect(client, project).status_code == 200
    calls = len(client.app.state.ai_client.calls)
    with client.app.state.session_factory() as session:
        run = session.scalar(select(FeedbackDetectionRun))
        run.status = "RUNNING"
        run.snapshot = {
            **run.snapshot,
            "deadline": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
        }
        session.commit()
    assert detect(client, project).json()["data"]["status"] == "FAILED"
    assert len(client.app.state.ai_client.calls) == calls


def test_failed_provider_run_does_not_erase_previous_source_valid_warning(client):
    from app.core.exceptions import AIProviderError

    project, rows = setup(client)
    assert detect(client, project).status_code == 200
    client.app.state.ai_client = Fake(failure=AIProviderError("private provider detail"))
    result = detect(client, project, "failure").json()["data"]
    assert result["results"][0]["error_code"] == "PROVIDER_FAILURE"
    assert "private provider detail" not in str(result)
    assert client.get(endpoint(project)).json()["meta"]["total"] == 1
    assert preview(client, project, rows)["pair_available"]
    client.app.state.ai_client = Fake("NO_CONFLICT")
    assert detect(client, project, "valid-negative").status_code == 200
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0


def test_indirect_llm_pair_still_obeys_consumed_new_feedback_guard(client):
    from app.db.models import AnalysisRun
    from app.db.models.enums import AnalysisStatus, AnalysisType

    project, rows = setup(client)
    assert detect(client, project).status_code == 200
    with client.app.state.session_factory() as session:
        session.add(
            AnalysisRun(
                project_id=UUID(project),
                analysis_type=AnalysisType.FEEDBACK_ANALYSIS,
                status=AnalysisStatus.FAILED,
                idempotency_key="historical-consumption",
                model="stub",
                input_snapshot={"feedback_ids": [rows[1]["id"]]},
            )
        )
        session.commit()
    response = apply(client, project, rows)
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "analysis_history"
    assert apply(client, project, rows, "NEEDS_CLARIFICATION").status_code == 200


def test_empty_pool_and_stale_observation_versions_never_trigger_calls_or_fake_warnings(client):
    client.app.state.settings.contradiction_llm_enabled = True
    client.app.state.ai_client = Fake()
    project = create_project(client)["id"]
    assert detect(client, project).json()["data"]["results"] == []
    assert not client.app.state.ai_client.calls
    project, _ = setup(client)
    assert detect(client, project).status_code == 200
    with client.app.state.session_factory() as session:
        run = session.scalar(
            select(FeedbackDetectionRun).where(FeedbackDetectionRun.project_id == UUID(project))
        )
        run.results = [
            {**result, "prompt_version": "incompatible-prompt"} for result in run.results
        ]
        session.commit()
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0


def test_edit_during_provider_call_keeps_observation_historical_not_current(client):
    project, rows = setup(client)

    class Editing(Fake):
        async def classify_contradiction(self, context):
            with client.app.state.session_factory() as session:
                session.get(Feedback, UUID(rows[0]["id"])).context = "Changed during network I/O"
                session.commit()
            return await super().classify_contradiction(context)

    client.app.state.ai_client = Editing()
    assert detect(client, project).status_code == 200
    assert client.get(endpoint(project)).json()["meta"]["total"] == 0
    assert not preview(client, project, rows)["pair_available"]
