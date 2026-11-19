"""CON-04 policy evidence using isolated fixtures; no runtime or schema changes."""

from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import AnalysisRun, FeedbackConflictReviewEvent, FeedbackExclusion
from app.db.models.enums import AnalysisStatus, AnalysisType
from tests.api.import_helpers import confirmed_import
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_conflict_review import apply, preview, root, setup_pair
from tests.api.test_feedback_contradictions import endpoint, record
from tests.api.test_projects_feedback import create_project


def canonical(*items):
    return sorted(items, key=lambda item: item["id"])


def exclude_choice(rows, excluded_id):
    return "KEEP_A_EXCLUDE_B" if rows[1]["id"] == excluded_id else "KEEP_B_EXCLUDE_A"


def counts(client):
    with client.app.state.session_factory() as session:
        return tuple(
            session.scalar(select(func.count()).select_from(model))
            for model in (FeedbackConflictReviewEvent, FeedbackExclusion)
        )


def test_repeated_clarification_then_exclusion_retains_all_events_and_stales_old_token(client):
    project, rows = setup_pair(client)
    original = preview(client, project, rows)
    first = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert first.status_code == 200
    saved_first = deepcopy(first.json()["data"]["latest_event"])
    second = apply(client, project, rows, "NEEDS_CLARIFICATION", note="Đang chờ làm rõ")
    assert second.status_code == 200 and counts(client) == (2, 0)
    assert apply(client, project, rows, token=original["token"]).status_code == 409
    final = apply(client, project, rows)
    assert final.status_code == 200 and counts(client) == (3, 1)
    case = final.json()["data"]["case_id"]
    history = client.get(root(project) + f"/{case}").json()["data"]
    assert [event["sequence"] for event in history] == [3, 2, 1]
    assert history[-1] == saved_first
    assert apply(client, project, rows, "NEEDS_CLARIFICATION").status_code == 409
    assert counts(client) == (3, 1)


@pytest.mark.parametrize("exclude_old", [True, False])
def test_excluded_feedback_cannot_be_kept_or_excluded_again_in_another_pair(client, exclude_old):
    project = create_project(client)["id"]
    positive = record(client, project, "Cho phép đăng nhập bằng Google.")
    negative = record(client, project, "Không cho phép đăng nhập bằng Google.")
    other = record(client, project, "Cho phép đăng nhập bằng Google.")
    first_pair = canonical(positive, negative)
    assert (
        apply(client, project, first_pair, exclude_choice(first_pair, negative["id"])).status_code
        == 200
    )
    first = deepcopy(preview(client, project, first_pair)["latest_event"])
    second_pair = canonical(negative, other)
    excluded = negative["id"] if exclude_old else other["id"]
    response = apply(client, project, second_pair, exclude_choice(second_pair, excluded))
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "already_excluded"
    assert counts(client) == (1, 1)
    # A read-only warning may still exist; a failed KEEP does not create a case/event.
    assert client.get(root(project)).json()["meta"]["total"] == 1
    assert preview(client, project, first_pair)["latest_event"] == first
    warnings = client.get(endpoint(project)).json()["data"]
    assert len(warnings) == 2
    assert all(
        any(row[side]["excluded"] for side in ("feedback_a", "feedback_b")) for row in warnings
    )


def test_clarification_on_another_pair_with_excluded_feedback_does_not_restore_it(client):
    project, first_pair = setup_pair(client)
    assert apply(client, project, first_pair).status_code == 200
    excluded = first_pair[1]
    opposite = record(client, project, first_pair[0]["content"])
    second_pair = canonical(excluded, opposite)
    response = apply(client, project, second_pair, "NEEDS_CLARIFICATION", note=None)
    assert response.status_code == 200 and counts(client) == (2, 1)
    event = response.json()["data"]["latest_event"]
    assert event["excluded_feedback_id"] is None
    live = client.get(f"/api/v1/projects/{project}/feedback/{excluded['id']}").json()["data"]
    assert live["exclusion"] is not None and live["status"] == "NEW"


def test_previously_retained_feedback_may_be_excluded_in_another_pair_without_rewriting_history(
    client,
):
    project = create_project(client)["id"]
    positive = record(client, project, "Cho phép đăng nhập bằng Google.")
    negative = record(client, project, "Không cho phép đăng nhập bằng Google.")
    other = record(client, project, "Không cho phép đăng nhập bằng Google.")
    first_pair = canonical(positive, negative)
    first = apply(client, project, first_pair, exclude_choice(first_pair, negative["id"]))
    assert first.status_code == 200
    saved = deepcopy(first.json()["data"]["latest_event"])
    second_pair = canonical(positive, other)
    second = apply(client, project, second_pair, exclude_choice(second_pair, positive["id"]))
    assert second.status_code == 200 and counts(client) == (2, 2)
    assert preview(client, project, first_pair)["latest_event"] == saved
    exclusions = client.get(f"/api/v1/projects/{project}/feedback/exclusions").json()["data"]
    original = next(row for row in exclusions if row["event_id"] == saved["id"])
    assert original["kept_feedback"]["id"] == positive["id"]
    assert original["kept_feedback"]["exclusion"] is not None
    assert original["kept_feedback_snapshot"]["content"] == positive["content"]


@pytest.mark.parametrize("status", [AnalysisStatus.PENDING, AnalysisStatus.RUNNING])
def test_unrelated_project_ai_job_blocks_exclusion_but_not_clarification(client, status):
    stop_worker(client)
    project, rows = setup_pair(client)
    unrelated = record(client, project, "Bật thông báo.")
    with client.app.state.session_factory() as session:
        session.add(
            AnalysisRun(
                project_id=UUID(project),
                analysis_type=AnalysisType.FEEDBACK_ANALYSIS,
                status=status,
                model="stub-policy-fixture",
                idempotency_key=str(uuid4()),
                input_snapshot={"feedback_ids": [unrelated["id"]]},
            )
        )
        session.commit()
    rejected = apply(client, project, rows)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "active_analysis"
    assert counts(client) == (0, 0)
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 200
    assert counts(client) == (1, 0)


@pytest.mark.parametrize("status", [AnalysisStatus.FAILED, AnalysisStatus.COMPLETED])
def test_generation_manifest_is_history_even_when_feedback_remains_new(client, status):
    stop_worker(client)
    project, rows = setup_pair(client)
    # Synthetic legacy/run manifest: NEW alone must not override recorded consumption.
    with client.app.state.session_factory() as session:
        run = AnalysisRun(
            project_id=UUID(project),
            analysis_type=AnalysisType.REQUIREMENT_GENERATION,
            status=status,
            model="stub-policy-fixture",
            idempotency_key=str(uuid4()),
            input_snapshot={"context": {"needs": [{"feedback": [{"id": rows[1]["id"]}]}]}},
        )
        session.add(run)
        session.commit()
        run_id = run.id
    before = deepcopy(client.get(f"/api/v1/projects/{project}/analysis-runs/{run_id}").json())
    rejected = apply(client, project, rows)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "analysis_history"
    assert counts(client) == (0, 0)
    assert client.get(f"/api/v1/projects/{project}/analysis-runs/{run_id}").json() == before


def test_archived_pair_cannot_receive_new_review_but_old_history_is_preserved(client):
    project, rows = setup_pair(client)
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 200
    original = deepcopy(preview(client, project, rows)["latest_event"])
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{rows[0]['id']}/archive").status_code
        == 200
    )
    response = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "not_current"
    assert preview(client, project, rows)["latest_event"] == original
    assert counts(client) == (1, 0)


def test_archiving_excluded_feedback_does_not_replace_or_remove_exclusion(client):
    project, rows = setup_pair(client)
    state = apply(client, project, rows).json()["data"]
    original = deepcopy(state["latest_event"])
    identifier = rows[1]["id"]
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{identifier}/archive").status_code == 200
    )
    response = client.get(f"/api/v1/projects/{project}/feedback/exclusions/{identifier}")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["feedback"]["status"] == "ARCHIVED" and data["event_id"] == original["id"]
    assert client.get(root(project) + f"/{state['case_id']}").json()["data"] == [original]
    assert client.get(endpoint(project)).json()["data"] == []
    assert counts(client) == (1, 1)


def test_archived_project_remains_read_only_for_conflict_review(client):
    project, rows = setup_pair(client)
    assert apply(client, project, rows, "NEEDS_CLARIFICATION", note=None).status_code == 200
    assert client.post(f"/api/v1/projects/{project}/archive").status_code == 200
    assert preview(client, project, rows)["status"] == "CLARIFICATION_REQUIRED"
    assert apply(client, project, rows).status_code == 409
    assert counts(client) == (1, 0)


def test_clarification_does_not_suspend_new_feedback_analysis(client):
    stop_worker(client)
    project, rows = setup_pair(client)
    decision = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert decision.status_code == 200
    before = deepcopy(decision.json()["data"]["latest_event"])
    queued = client.post(
        f"/api/v1/projects/{project}/analysis/feedback",
        json={"mode": "NEW_ONLY"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert queued.status_code == 202
    run_id = queued.json()["data"]["analysis_run_id"]
    run = client.get(f"/api/v1/projects/{project}/analysis-runs/{run_id}").json()["data"]
    assert set(run["input_snapshot"]["feedback_ids"]) == {row["id"] for row in rows}
    assert counts(client) == (1, 0)
    assert preview(client, project, rows)["latest_event"] == before


def test_clarification_history_blocks_import_undo_even_without_exclusion(client):
    project = create_project(client)["id"]
    base = f"/api/v1/projects/{project}/feedback"
    imported = confirmed_import(
        client,
        base + "/import",
        files={
            "file": (
                "review-only.csv",
                "content\nCho phép đăng nhập Google.\nKhông cho phép đăng nhập Google.\n",
                "text/csv",
            )
        },
    )
    assert imported.status_code == 201
    batch = imported.json()["data"]
    rows = canonical(
        *[
            client.get(base + f"/{identifier}").json()["data"]
            for identifier in batch["feedback_ids"]
        ]
    )
    decision = apply(client, project, rows, "NEEDS_CLARIFICATION", note=None)
    assert decision.status_code == 200
    before = deepcopy(decision.json()["data"]["latest_event"])
    rejected = client.post(base + f"/import-batches/{batch['import_batch_id']}/undo")
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "dependent_data"
    assert counts(client) == (1, 0)
    assert preview(client, project, rows)["latest_event"] == before
    assert (
        client.get(base + f"/import-batches/{batch['import_batch_id']}").json()["data"]["status"]
        == "ACTIVE"
    )
