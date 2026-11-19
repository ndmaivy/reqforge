from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.exceptions import RequirementVersionConflict
from app.db.models import Requirement, RequirementVersion, User
from app.db.models.enums import GeneratedByType, RequirementStatus, RequirementType
from app.modules.requirements import versions
from app.modules.requirements.schemas import RequirementUpdate
from app.modules.requirements.service import RequirementService
from tests.api.test_analysis_duplicates import dispatch, run_data, setup_input, start
from tests.api.test_review_decision_history import _manual_requirement, _project
from tests.api.test_validation_correctness import _detail
from tests.api.test_validation_evidence import _start_validation


def setup(client):
    project = _project(client)
    identifier = _manual_requirement(client, project)
    path = f"/api/v1/projects/{project}/requirements/{identifier}"
    return project, identifier, path


def history(client, path):
    result = client.get(path + "/versions")
    assert result.status_code == 200
    return result.json()["data"]


def save(client, path, changes, token=None):
    token = token or client.get(path).json()["data"]["content_etag"]
    return client.patch(path, json=changes, headers={"If-Match": token})


def test_initial_version_and_no_mutation_routes(client):
    _, identifier, path = setup(client)
    detail = client.get(path)
    data = detail.json()["data"]
    row = history(client, path)[0]
    assert data["current_version_number"] == row["version_number"] == 1
    assert detail.headers["etag"] == data["content_etag"]
    assert row["change_kind"] == "MANUAL_CREATE" and row["actor_type"] == "HUMAN"
    assert row["actor_user_id"] and row["change_analysis_run_id"] is None
    assert row["content_snapshot"]["confidence"] is None
    assert row["requirement_id"] == identifier
    assert not {"status", "reviewed_by_id", "updated_at"}.intersection(row["content_snapshot"])
    assert client.patch(path + "/versions/1", json={}).status_code == 405
    assert client.delete(path + "/versions/1").status_code == 405
    assert client.get(path + "/review-decisions").json()["data"] == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "Tên mới"),
        ("description", "Nội dung mới\nTiếng Việt"),
        ("type", "USABILITY"),
        ("source_type", "POLICY"),
        ("source_reference", "Quy định 1"),
        ("additional_context", "Ngữ cảnh mới"),
    ],
)
def test_each_tracked_field_and_roundtrip_preserve_all_snapshots(client, field, value):
    _, _, path = setup(client)
    before = deepcopy(history(client, path)[0])
    assert save(client, path, {field: value}).status_code == 200
    rows = history(client, path)
    assert [row["version_number"] for row in rows] == [2, 1]
    assert rows[1] == before
    assert rows[0]["content_snapshot"][field] == value
    assert rows[0]["changed_fields"] == [field]
    assert rows[0]["actor_type"] == "HUMAN"
    assert rows[0]["change_analysis_run_id"] is None
    original = before["content_snapshot"][field]
    assert save(client, path, {field: original}).status_code == 200
    assert history(client, path)[0]["version_number"] == 3
    assert history(client, path)[0]["content_hash"] == before["content_hash"]


def test_missing_stale_and_noop_preconditions(client):
    _, _, path = setup(client)
    before = client.get(path).json()["data"]
    assert client.patch(path, json={"title": "Unsafe write"}).status_code == 428
    assert save(client, path, {"title": before["title"]}).status_code == 200
    assert len(history(client, path)) == 1
    assert save(client, path, {"title": "New title"}, before["content_etag"]).status_code == 200
    failed = save(client, path, {"description": "Stale draft"}, before["content_etag"])
    assert failed.status_code == 412
    assert failed.json()["error"]["code"] == "REQUIREMENT_VERSION_CONFLICT"
    assert len(history(client, path)) == 2
    assert client.get(path).json()["data"]["description"] == before["description"]


@pytest.mark.parametrize("field", ["title", "description", "type", "source_type"])
def test_invalid_null_content_never_creates_version(client, field):
    _, _, path = setup(client)
    assert save(client, path, {field: None}).status_code == 422
    assert len(history(client, path)) == 1


def legacy(client, project):
    with client.app.state.session_factory() as session:
        row = Requirement(
            project_id=UUID(project),
            title="Legacy observed title",
            description="The old system shall preserve the observed requirement.",
            type=RequirementType.FUNCTIONAL,
            status=RequirementStatus.NEEDS_REVIEW,
            generated_by=GeneratedByType.HUMAN,
        )
        session.add(row)
        session.commit()
        return str(row.id)


def test_legacy_read_and_first_edit_are_honest_and_atomic(client):
    project = _project(client)
    identifier = legacy(client, project)
    path = f"/api/v1/projects/{project}/requirements/{identifier}"
    before = client.get(path).json()["data"]
    assert before["current_version_number"] is None
    assert before["recorded_edit_count"] is None
    assert before["version_history_status"] == "NOT_RECORDED"
    assert history(client, path) == []
    assert save(client, path, {"title": before["title"]}).status_code == 200
    assert history(client, path) == []
    assert save(client, path, {"title": "First recorded human edit"}).status_code == 200
    rows = history(client, path)
    assert [row["change_kind"] for row in rows] == ["HUMAN_EDIT", "LEGACY_CAPTURE"]
    assert rows[1]["content_snapshot"]["title"] == before["title"]
    assert client.get(path).json()["data"]["recorded_edit_count"] == 1
    assert rows[1]["actor_user_id"] is None and rows[1]["actor_type"] == "SYSTEM"
    assert rows[1]["change_analysis_run_id"] is None
    assert datetime.fromisoformat(rows[1]["recorded_at"]).year == datetime.now(UTC).year


@pytest.mark.parametrize("legacy_object", [False, True])
def test_rollback_does_not_leave_content_or_version(client, legacy_object):
    project, identifier, path = setup(client)
    if legacy_object:
        identifier = legacy(client, project)
        path = f"/api/v1/projects/{project}/requirements/{identifier}"
    original = deepcopy(client.get(path).json()["data"])
    original_history = deepcopy(history(client, path))
    with client.app.state.session_factory() as session:
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))
        with patch.object(session, "commit", side_effect=RuntimeError("rollback requested")):
            with pytest.raises(RuntimeError):
                RequirementService(session).update(
                    UUID(project),
                    UUID(identifier),
                    RequirementUpdate(title="Should roll back"),
                    user,
                    original["content_etag"],
                )
        session.rollback()
    assert client.get(path).json()["data"] == original
    assert history(client, path) == original_history


def test_validate_review_reopen_and_baseline_bind_version_without_content_increment(client):
    project, identifier, path = setup(client)
    run = _start_validation(client, project, identifier)
    first = deepcopy(history(client, path)[0])
    assert run["status"] == "COMPLETED"
    binding = run["input_snapshot"]["requirement_version"]
    assert binding["id"] == first["id"]
    assert client.post(path + "/approve", json={}).status_code == 200
    assert not _detail(client, project, identifier)["validation_outdated"]
    approval = deepcopy(client.get(path + "/review-decisions").json()["data"][0])
    assert approval["proposal_snapshot"]["requirement_version"] == binding
    baseline = client.post(
        f"/api/v1/projects/{project}/baselines", json={"name": "Version baseline"}
    ).json()["data"]
    stored = deepcopy(baseline["snapshot"])
    item = stored["approved_requirement_set"][0]
    assert item["requirement_version_id"] == first["id"]
    assert client.post(path + "/reopen").status_code == 200
    assert history(client, path) == [first]
    assert _detail(client, project, identifier)["validation_outdated"]
    assert client.post(path + "/approve", json={}).status_code == 409
    assert (
        save(
            client, path, {"description": "The user shall see all upcoming medication reminders."}
        ).status_code
        == 200
    )
    second = _start_validation(client, project, identifier)
    assert second["input_snapshot"]["requirement_version"]["version_number"] == 2
    assert client.post(path + "/approve", json={}).status_code == 200
    assert (
        client.get(f"/api/v1/projects/{project}/baselines/{baseline['id']}").json()["data"][
            "snapshot"
        ]
        == stored
    )
    events = client.get(path + "/review-decisions").json()["data"]
    assert events[-1] == approval
    assert events[0]["validation_analysis_run_id"] == second["id"]
    assert events[1]["validation_analysis_run_id"] == run["id"]
    assert len(history(client, path)) == 2


def test_metadata_change_and_restore_keep_content_currency_policy(client):
    project, identifier, path = setup(client)
    run = _start_validation(client, project, identifier)
    original = client.get(path).json()["data"]
    assert save(client, path, {"additional_context": "New editorial context"}).status_code == 200
    assert not _detail(client, project, identifier)["validation_outdated"]
    assert save(client, path, {"title": "Different content"}).status_code == 200
    assert _detail(client, project, identifier)["validation_outdated"]
    assert save(client, path, {"title": original["title"]}).status_code == 200
    assert not _detail(client, project, identifier)["validation_outdated"]
    stored = client.get(f"/api/v1/projects/{project}/analysis-runs/{run['id']}").json()["data"]
    assert stored["input_snapshot"] == run["input_snapshot"]
    assert stored["input_snapshot"]["requirement_version"]["version_number"] == 1


def test_legacy_review_creates_only_capture_not_fake_original_or_review(client):
    project = _project(client)
    identifier = legacy(client, project)
    path = f"/api/v1/projects/{project}/requirements/{identifier}"
    run = _start_validation(client, project, identifier)
    assert run["input_snapshot"]["requirement_version"] == versions.binding(None)
    assert history(client, path) == []
    assert client.post(path + "/reject").status_code == 200
    assert len(history(client, path)) == 1
    assert history(client, path)[0]["change_kind"] == "LEGACY_CAPTURE"
    assert len(client.get(path + "/review-decisions").json()["data"]) == 1


def test_generation_initial_version_is_fenced_and_retry_safe(client):
    project, need = setup_input(client, "generation")
    client.app.state.settings.analysis_max_attempts = 2
    accepted = start(client, project, "generation", need).json()["data"]["analysis_run_id"]
    dispatcher = client.app.state.analysis_dispatcher
    with patch.object(dispatcher.leases, "owned_update", return_value=False):
        dispatch(client, accepted)
    assert client.get(f"/api/v1/projects/{project}/requirements").json()["data"] == []
    with client.app.state.session_factory() as session:
        from app.db.models import AnalysisRun

        assert list(session.scalars(select(RequirementVersion))) == []
        run = session.get(AnalysisRun, UUID(accepted))
        run.heartbeat_at = None
        session.commit()
    dispatcher.leases.recover()
    dispatch(client, accepted)
    assert run_data(client, project, accepted)["status"] == "COMPLETED"
    detail = client.get(f"/api/v1/projects/{project}/requirements").json()["data"][0]
    path = f"/api/v1/projects/{project}/requirements/{detail['id']}"
    first = history(client, path)[0]
    assert first["actor_type"] == "AI" and first["actor_user_id"] is None
    assert first["initiated_by_user_id"]
    assert first["change_analysis_run_id"] == first["proposal_source_analysis_run_id"] == accepted
    dispatch(client, accepted)
    assert history(client, path) == [first]


def test_history_paging_compare_authorization_and_immutable_orm(client):
    project, identifier, path = setup(client)
    for value in ("Second", "Third"):
        assert save(client, path, {"title": value}).status_code == 200
    page = client.get(path + "/versions", params={"page": 2, "page_size": 2}).json()
    assert page["meta"] == {"page": 2, "page_size": 2, "total": 3}
    assert [r["version_number"] for r in page["data"]] == [1]
    compare = client.get(path + "/versions/compare", params={"from_version": 1, "to_version": 3})
    assert compare.status_code == 200
    diff = compare.json()["data"]["differences"]
    assert diff == [{"field": "title", "before": "Medication reminders", "after": "Third"}]
    assert (
        client.get(
            path + "/versions/compare", params={"from_version": 1, "to_version": 999}
        ).status_code
        == 404
    )
    assert client.get(path + "/versions/999").status_code == 404
    assert client.get(path + "/versions", params={"page_size": 101}).status_code == 422
    other = _project(client)
    wrong = f"/api/v1/projects/{other}/requirements/{identifier}/versions/1"
    assert client.get(wrong).status_code == 404
    token = client.post(
        "/api/v1/auth/register",
        json={
            "email": "outsider@example.test",
            "full_name": "Other",
            "password": "test-only-password",
        },
    ).json()["data"]["access_token"]
    assert (
        client.get(path + "/versions", headers={"Authorization": f"Bearer {token}"}).status_code
        == 404
    )
    with client.app.state.session_factory() as session:
        row = session.scalar(
            select(RequirementVersion).where(RequirementVersion.requirement_id == UUID(identifier))
        )
        row.change_kind = "LEGACY_CAPTURE"
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()
        session.delete(row)
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()


def test_stale_orm_editor_cannot_replace_a_new_version(client):
    project, identifier, path = setup(client)
    original = client.get(path).json()["data"]
    with client.app.state.session_factory() as session:
        old = session.get(Requirement, UUID(identifier))
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))
        assert save(client, path, {"title": "Concurrent edit"}).status_code == 200
        with pytest.raises(RequirementVersionConflict):
            RequirementService(session).update(
                UUID(project),
                old.id,
                RequirementUpdate(description="Old editor draft"),
                user,
                original["content_etag"],
            )
        session.rollback()
    assert len(history(client, path)) == 2


def test_viewer_history_read_and_review_stale_precondition(client):
    project, identifier, path = setup(client)
    token = client.get(path).json()["data"]["content_etag"]
    assert save(client, path, {"title": "Another content version"}).status_code == 200
    assert client.post(path + "/reject", headers={"If-Match": token}).status_code == 412
    assert client.get(path + "/review-decisions").json()["data"] == []
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": "version.viewer@example.test",
            "full_name": "Version Viewer",
            "password": "test-viewer-password",
        },
    )
    viewer = registered.json()["data"]["access_token"]
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "version.viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    headers = {"Authorization": f"Bearer {viewer}"}
    assert client.get(path + "/versions", headers=headers).status_code == 200
    assert client.get(path + "/versions/1", headers=headers).status_code == 200
    assert (
        client.patch(
            path, json={"title": "Forbidden"}, headers={**headers, "If-Match": token}
        ).status_code
        == 403
    )
    assert len(history(client, path)) == 2


@pytest.mark.parametrize("bad_binding", ["malformed", "unknown_id", "cross_project", "wrong_hash"])
def test_corrupt_version_binding_is_never_current(client, bad_binding):
    from app.db.models import AnalysisRun

    project, identifier, path = setup(client)
    run = _start_validation(client, project, identifier)
    data = deepcopy(run["input_snapshot"])
    if bad_binding == "malformed":
        data["requirement_version"] = []
    elif bad_binding == "unknown_id":
        data["requirement_version"]["id"] = str(uuid4())
    elif bad_binding == "wrong_hash":
        data["requirement_version"]["content_hash"] = "0" * 64
    else:
        _, _, other_path = setup(client)
        other = history(client, other_path)[0]
        data["requirement_version"] = {
            "id": other["id"],
            "version_number": 1,
            "content_hash": other["content_hash"],
            "binding": "EXACT_SNAPSHOT",
        }
    with client.app.state.session_factory() as session:
        session.get(AnalysisRun, UUID(run["id"])).input_snapshot = data
        session.commit()
    assert _detail(client, project, identifier)["validation_outdated"]
    assert client.post(path + "/approve", json={}).status_code == 409


def test_raw_live_drift_is_reported_without_rewriting_history(client):
    project, identifier, path = setup(client)
    original = deepcopy(history(client, path))
    with client.app.state.session_factory() as session:
        row = session.get(Requirement, UUID(identifier))
        row.description = "External unversioned change"
        session.commit()
    assert client.get(path).json()["data"]["version_history_status"] == "INCONSISTENT"
    result = save(client, path, {"title": "Should not hide drift"})
    assert result.status_code == 409
    assert history(client, path) == original


def test_content_versions_do_not_become_additional_ai_proposals_in_gap5_statistics(client):
    project, need = setup_input(client, "generation")
    generation = start(client, project, "generation", need).json()["data"]["analysis_run_id"]
    dispatch(client, generation)
    identifier = client.get(f"/api/v1/projects/{project}/requirements").json()["data"][0]["id"]
    path = f"/api/v1/projects/{project}/requirements/{identifier}"
    statistics = f"/api/v1/projects/{project}/review-decisions/statistics"
    before = client.get(statistics).json()["data"]
    assert save(client, path, {"title": "Human saved revised title"}).status_code == 200
    assert (
        save(
            client, path, {"description": "The system shall show the next reminders to users."}
        ).status_code
        == 200
    )
    assert len(history(client, path)) == 3
    after = client.get(statistics).json()["data"]
    assert (
        after["proposal_level"]["total_ai_proposals"]
        == before["proposal_level"]["total_ai_proposals"]
    )
    assert after["event_level"] == before["event_level"]
    accepted = client.post(
        f"/api/v1/projects/{project}/analysis/requirements/{identifier}/validate",
        headers={"Idempotency-Key": str(uuid4())},
    ).json()["data"]["analysis_run_id"]
    dispatch(client, accepted)
    assert client.post(path + "/approve", json={}).status_code == 200
    assert client.post(path + "/reopen").status_code == 200
    final = client.get(statistics).json()["data"]
    assert (
        final["proposal_level"]["total_ai_proposals"]
        == before["proposal_level"]["total_ai_proposals"]
    )
    assert final["event_level"]["reopened_events"] == before["event_level"]["reopened_events"] + 1
    assert len(history(client, path)) == 3
