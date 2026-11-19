from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.ai.client import StubAIClient
from app.ai.schemas.feedback_analysis import FeedbackAnalysisOutput
from app.db.models import AnalysisRun, FeedbackMatchingProposal, FeedbackNeedLink, UserNeed
from app.db.models.enums import AnalysisStatus, UserNeedStatus
from tests.api.test_analysis_duplicates import dispatch, run_data, start, stop_worker
from tests.api.test_validation_evidence import _create_feedback, _create_project


class MatchingAI(StubAIClient):
    def __init__(self, need_id=None, *, no_need=False, noise=False):
        self.need_id, self.no_need, self.noise = need_id, no_need, noise
        self.contexts = []

    async def analyze_feedback(self, context):
        self.contexts.append(deepcopy(context))
        return FeedbackAnalysisOutput.model_validate(
            {
                "feedback_results": [
                    {"feedback_id": item["id"], "category": "FUNCTIONAL", "is_noise": self.noise}
                    for item in context["feedback"]
                ],
                "candidate_needs": []
                if self.no_need
                else [
                    {
                        "title": "Đăng nhập Google",
                        "description": "Người dùng cần đăng nhập Google.",
                        "source_feedback_ids": [item["id"] for item in context["feedback"]],
                        "matched_existing_need_id": self.need_id,
                        "confidence": 0.9345,
                    }
                ],
            }
        )


def seed_need(client, project, text="Đăng nhập Google.", status=UserNeedStatus.CANDIDATE):
    with client.app.state.session_factory() as session:
        row = UserNeed(
            project_id=UUID(project),
            title=text,
            description=text,
            status=status,
            confidence=Decimal("0.5123"),
        )
        session.add(row)
        session.commit()
        return str(row.id)


def prepare(client, *, text="Tôi muốn đăng nhập Google.", needs=True, **ai_options):
    stop_worker(client)
    project = _create_project(client)
    need = seed_need(client, project) if needs else None
    feedback = _create_feedback(client, project, text)
    ai = MatchingAI(need, **ai_options)
    client.app.state.analysis_dispatcher.ai_client = ai
    return project, feedback, need, ai


def analyze(client, project, feedback):
    response = start(client, project, "feedback", feedback)
    assert response.status_code == 202
    identifier = response.json()["data"]["analysis_run_id"]
    dispatch(client, identifier)
    return run_data(client, project, identifier)


def proposals(client, project, **params):
    response = client.get(f"/api/v1/projects/{project}/matching-proposals", params=params)
    assert response.status_code == 200
    return response.json()


def resolve(client, project, proposal, resolution="LINK_EXISTING", **data):
    return client.post(
        f"/api/v1/projects/{project}/matching-proposals/{proposal}/resolve",
        json={"resolution": resolution, "review_note": "BA reviewed source evidence.", **data},
    )


def count_links(client, feedback):
    with client.app.state.session_factory() as session:
        return session.scalar(
            select(func.count())
            .select_from(FeedbackNeedLink)
            .where(FeedbackNeedLink.feedback_id == UUID(feedback))
        )


@pytest.mark.parametrize("status", [UserNeedStatus.CANDIDATE, UserNeedStatus.CONFIRMED])
def test_matching_agreement_links_and_preserves_original_confidence_and_lifecycle(client, status):
    project, feedback, need, ai = prepare(client)
    with client.app.state.session_factory() as session:
        session.get(UserNeed, UUID(need)).status = status
        session.commit()
    run = analyze(client, project, feedback)
    assert run["status"] == "COMPLETED"
    row = proposals(client, project)["data"][0]
    assert row["status"] == "APPLIED" and row["match_decision"] == "MATCH"
    assert row["llm_proposed_need_id"] == row["final_need_id"] == need
    assert Decimal(row["matching_score"]) != Decimal("0.9345")
    assert row["matching_snapshot"]["llm_candidate"]["confidence"] == 0.9345
    assert row["matching_snapshot"]["candidate_scores"][0]["components"]["action"] == "1.0000000"
    assert count_links(client, feedback) == 1
    detail = client.get(f"/api/v1/projects/{project}/needs/{need}").json()["data"]
    assert detail["confidence"] == "0.5123" and detail["status"] == status.value
    assert (
        client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json()["data"] == []
    )
    assert (
        ai.contexts[0]["existing_needs"]
        == run["input_snapshot"]["matching_context"]["existing_needs"]
    )
    assert run["input_snapshot"]["matching_policy"]["match_threshold"] == "0.7625000"


@pytest.mark.parametrize(
    ("text", "expected_reason"),
    [
        ("Tôi muốn xóa liên kết Google.", "llm_match_rejected_by_policy"),
        ("Tôi không muốn đăng nhập Google.", "llm_match_rejected_by_policy"),
        ("Google", "incomplete_or_uncertain_semantics"),
    ],
)
def test_veto_or_unknown_cannot_be_overridden_by_llm_confidence(client, text, expected_reason):
    project, feedback, _, _ = prepare(client, text=text)
    run = analyze(client, project, feedback)
    assert run["status"] == "COMPLETED"
    row = proposals(client, project)["data"][0]
    assert row["status"] == "PENDING_REVIEW" and row["reason"] == expected_reason
    assert count_links(client, feedback) == 0
    assert run["output_json"]["matching_review_required"] == 1
    assert run["output_json"]["feedback_mappings"] == []


def test_llm_other_than_top_one_requires_human_review(client):
    project, feedback, top, ai = prepare(client)
    other = seed_need(client, project, "Liên kết Google.")
    ai.need_id = other
    run = analyze(client, project, feedback)
    assert run["status"] == "COMPLETED"
    row = proposals(client, project)["data"][0]
    assert row["proposed_need_id"] == top and row["llm_proposed_need_id"] == other
    assert row["reason"] == "llm_backend_disagreement" and count_links(client, feedback) == 0


def test_close_candidates_and_no_llm_match_are_not_automatically_applied(client):
    project, feedback, _, ai = prepare(client)
    seed_need(client, project)
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    assert proposals(client, project)["data"][0]["status"] == "PENDING_REVIEW"
    assert count_links(client, feedback) == 0
    # A definite backend MATCH with an AI request to create a new Need is also a disagreement.
    project, feedback, _, ai = prepare(client)
    ai.need_id = None
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    assert proposals(client, project)["data"][0]["reason"] == "llm_backend_disagreement"
    assert count_links(client, feedback) == 0


def test_no_match_creates_candidate_and_no_need_is_not_used_for_omitted_valid_feedback(client):
    project, feedback, _, _ = prepare(client, needs=False)
    run = analyze(client, project, feedback)
    row = proposals(client, project)["data"][0]
    assert row["resolution"] == "CREATE_NEW" and row["matching_score"] is None
    assert row["match_decision"] == "NO_MATCH" and count_links(client, feedback) == 1
    assert run["output_json"]["feedback_mappings"][0]["outcome"] == "CREATED_NEW"
    project, feedback, _, _ = prepare(client, needs=False, no_need=True)
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    row = proposals(client, project)["data"][0]
    assert row["status"] == "PENDING_REVIEW" and row["reason"] == "llm_no_need_requires_review"
    # Without an AI need proposal the BA can supply a new candidate, never auto-confirmed.
    response = resolve(
        client,
        project,
        row["id"],
        "CREATE_NEW",
        title="Đăng nhập Google",
        description="Người dùng cần đăng nhập Google.",
    )
    assert response.status_code == 200
    assert response.json()["data"]["reviewed_by_id"] is not None
    with client.app.state.session_factory() as session:
        manual = session.get(UserNeed, UUID(response.json()["data"]["final_need_id"]))
        assert manual.confidence is None and manual.source_analysis_run_id is None
    project, feedback, _, _ = prepare(client, needs=False, no_need=True, noise=True)
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    assert proposals(client, project)["data"][0]["status"] == "NO_NEED"
    assert count_links(client, feedback) == 0


def test_human_resolution_is_once_only_snapshot_immutable_and_not_need_confirmation(client):
    project, feedback, need, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    before = proposals(client, project)["data"][0]
    response = resolve(client, project, before["id"], need_id=need)
    assert response.status_code == 200
    after = response.json()["data"]
    assert after["matching_snapshot"] == before["matching_snapshot"]
    assert after["resolution"] == "LINK_EXISTING" and after["review_note"]
    assert resolve(client, project, before["id"], "NO_NEED").status_code == 409
    assert count_links(client, feedback) == 1
    assert (
        client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json()["data"] == []
    )
    assert client.post(f"/api/v1/projects/{project}/needs/{need}/confirm").status_code == 200
    assert (
        len(client.get(f"/api/v1/projects/{project}/needs/{need}/review-decisions").json()["data"])
        == 1
    )
    with client.app.state.session_factory() as session:
        row = session.get(FeedbackMatchingProposal, UUID(before["id"]))
        row.reason = "overwrite"
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()


def test_snapshot_is_frozen_and_candidate_changes_defer_without_overwriting_snapshot(client):
    project, feedback, need, ai = prepare(client)
    accepted = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    before = deepcopy(run_data(client, project, accepted)["input_snapshot"])
    client.app.state.settings.feedback_need_match_threshold = Decimal("1")
    assert (
        client.patch(
            f"/api/v1/projects/{project}/needs/{need}", json={"description": "Xóa liên kết Google."}
        ).status_code
        == 200
    )
    dispatch(client, accepted)
    run = run_data(client, project, accepted)
    assert run["status"] == "COMPLETED" and run["input_snapshot"] == before
    assert ai.contexts[0]["existing_needs"] == before["matching_context"]["existing_needs"]
    row = proposals(client, project)["data"][0]
    assert row["reason"] == "candidate_snapshot_changed" and count_links(client, feedback) == 0


def test_feedback_edited_after_enqueue_fails_without_proposals(client):
    project, feedback, _, _ = prepare(client)
    accepted = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{feedback}",
            json={"content": "Xóa liên kết Google."},
        ).status_code
        == 200
    )
    dispatch(client, accepted)
    assert run_data(client, project, accepted)["status"] == "FAILED"
    assert proposals(client, project)["meta"]["total"] == 0


def test_failed_fence_rolls_back_proposals_links_and_retry_replays_same_matching_snapshot(client):
    project, feedback, _, _ = prepare(client)
    client.app.state.settings.analysis_max_attempts = 2
    accepted = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    dispatcher = client.app.state.analysis_dispatcher
    with patch.object(dispatcher.leases, "owned_update", return_value=False):
        dispatch(client, accepted)
    assert proposals(client, project)["meta"]["total"] == 0 and count_links(client, feedback) == 0
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, UUID(accepted))
        row.heartbeat_at = None
        session.commit()
    assert dispatcher.leases.recover() == 1
    dispatch(client, accepted)
    before = deepcopy(proposals(client, project)["data"])
    assert len(before) == 1 and count_links(client, feedback) == 1
    dispatch(client, accepted)
    assert proposals(client, project)["data"] == before


def test_pagination_project_scope_and_cross_project_need_are_guarded(client):
    project, feedback, _, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    another = _create_feedback(client, project, "Tôi muốn đăng nhập Google.")
    analyze(client, project, another)
    rows = proposals(client, project, page_size=1)
    assert rows["meta"]["total"] == 2 and len(rows["data"]) == 1
    assert rows["data"][0]["id"] != proposals(client, project, page=2, page_size=1)["data"][0]["id"]
    other_project = _create_project(client)
    other_need = seed_need(client, other_project)
    proposal_id = rows["data"][0]["id"]
    assert (
        client.get(f"/api/v1/projects/{other_project}/matching-proposals/{proposal_id}").status_code
        == 404
    )
    assert resolve(client, project, proposal_id, need_id=other_need).status_code == 404
    token = client.post(
        "/api/v1/auth/register",
        json={
            "email": "outsider@example.test",
            "full_name": "Outsider",
            "password": "separate-test-password",
        },
    ).json()["data"]["access_token"]
    assert (
        client.get(
            f"/api/v1/projects/{project}/matching-proposals",
            headers={"Authorization": f"Bearer {token}"},
        ).status_code
        == 404
    )


def test_legacy_run_is_readable_but_pending_without_snapshot_requires_new_request(client):
    project, feedback, _, _ = prepare(client)
    accepted = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, UUID(accepted))
        row.input_snapshot = {"feedback_ids": [feedback]}
        session.commit()
    assert run_data(client, project, accepted)["input_snapshot"] == {"feedback_ids": [feedback]}
    dispatch(client, accepted)
    assert run_data(client, project, accepted)["status"] == "FAILED"
    assert proposals(client, project)["data"] == []


def test_legacy_completed_run_keeps_unscored_output_and_is_not_reprocessed(client):
    project, feedback, _, _ = prepare(client)
    identifier = start(client, project, "feedback", feedback).json()["data"]["analysis_run_id"]
    with client.app.state.session_factory() as session:
        row = session.get(AnalysisRun, UUID(identifier))
        row.status = AnalysisStatus.COMPLETED
        row.input_snapshot, row.output_json = {"legacy": True}, {"candidate_needs": []}
        session.commit()
    before = run_data(client, project, identifier)
    dispatch(client, identifier)
    assert run_data(client, project, identifier) == before
    assert proposals(client, project, analysis_run_id=identifier)["data"] == []


def test_human_create_new_preserves_original_ai_confidence_only_for_unchanged_ai_text(client):
    for edited in (False, True):
        project, feedback, _, ai = prepare(client)
        ai.need_id = None
        run = analyze(client, project, feedback)
        row = proposals(client, project)["data"][0]
        data = {"title": "BA wording"} if edited else {}
        response = resolve(client, project, row["id"], "CREATE_NEW", **data)
        assert response.status_code == 200
        need_id = response.json()["data"]["final_need_id"]
        need = client.get(f"/api/v1/projects/{project}/needs/{need_id}").json()["data"]
        assert need["status"] == "CANDIDATE"
        assert need["confidence"] == (None if edited else "0.9345")
        with client.app.state.session_factory() as session:
            assert str(session.get(UserNeed, UUID(need_id)).source_analysis_run_id) == run["id"]
        assert (
            client.get(f"/api/v1/projects/{project}/needs/{need_id}/review-decisions").json()[
                "data"
            ]
            == []
        )


def test_resolution_veto_and_rejected_need_remain_guards_and_no_need_can_close_queue(client):
    project, feedback, need, _ = prepare(client, text="Xóa liên kết Google.")
    analyze(client, project, feedback)
    row = proposals(client, project)["data"][0]
    assert resolve(client, project, row["id"], need_id=need).status_code == 409
    assert client.post(f"/api/v1/projects/{project}/needs/{need}/reject").status_code == 200
    assert resolve(client, project, row["id"], need_id=need).status_code == 409
    assert client.post(f"/api/v1/projects/{project}/feedback/{feedback}/archive").status_code == 200
    assert resolve(client, project, row["id"], "CREATE_NEW").status_code == 409
    assert resolve(client, project, row["id"], "NO_NEED").status_code == 200
    assert proposals(client, project, status="PENDING_REVIEW")["meta"]["total"] == 0
    assert count_links(client, feedback) == 0


def test_valid_no_match_with_existing_pool_creates_candidate_and_group_links_once(client):
    project, feedback, _, ai = prepare(client, text="Xuất lịch sử uống thuốc.")
    client.app.state.analysis_dispatcher.ai_client = StubAIClient()
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    assert proposals(client, project)["data"][0]["resolution"] == "CREATE_NEW"
    project, feedback, _, _ = prepare(client, needs=False)
    other = _create_feedback(client, project, "Cho phép đăng nhập bằng Google.")
    response = client.post(
        f"/api/v1/projects/{project}/analysis/feedback",
        headers={"Idempotency-Key": str(uuid4())},
        json={"mode": "SELECTED", "feedback_ids": [feedback, other]},
    )
    assert response.status_code == 202
    dispatch(client, response.json()["data"]["analysis_run_id"])
    rows = proposals(client, project)["data"]
    assert len(rows) == 2 and rows[0]["final_need_id"] == rows[1]["final_need_id"]
    assert count_links(client, feedback) == count_links(client, other) == 1


@pytest.mark.parametrize("cross_project", [False, True])
def test_llm_id_outside_frozen_allowlist_fails_and_rolls_back(client, cross_project):
    project, feedback, need, ai = prepare(client)
    if cross_project:
        ai.need_id = seed_need(client, _create_project(client))
    else:
        assert client.post(f"/api/v1/projects/{project}/needs/{need}/reject").status_code == 200
    run = analyze(client, project, feedback)
    assert run["status"] == "FAILED" and count_links(client, feedback) == 0
    assert proposals(client, project)["data"] == []
    assert (
        client.get(f"/api/v1/projects/{project}/feedback/{feedback}").json()["data"]["status"]
        == "NEW"
    )


def test_no_need_signal_requires_manual_title_and_resolution_schema_is_strict(client):
    project, feedback, _, _ = prepare(client, needs=False, no_need=True)
    analyze(client, project, feedback)
    row = proposals(client, project)["data"][0]
    assert resolve(client, project, row["id"], "CREATE_NEW").status_code == 409
    for data in (
        {"review_note": " "},
        {"need_id": str(uuid4()), "resolution": "NO_NEED"},
        {"resolution": "LINK_EXISTING"},
        {"unknown": True},
    ):
        response = client.post(
            f"/api/v1/projects/{project}/matching-proposals/{row['id']}/resolve",
            json={"resolution": "NO_NEED", "review_note": "BA reviewed", **data},
        )
        assert response.status_code == 422


def test_viewer_can_read_proposal_but_cannot_resolve(client):
    from app.db.models import ProjectMember, User
    from app.db.models.enums import ProjectRole

    project, feedback, _, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    row = proposals(client, project)["data"][0]
    token = client.post(
        "/api/v1/auth/register",
        json={
            "email": "viewer@example.test",
            "full_name": "Viewer",
            "password": "separate-viewer-password",
        },
    ).json()["data"]["access_token"]
    with client.app.state.session_factory() as session:
        user = session.scalar(select(User).where(User.email == "viewer@example.test"))
        session.add(
            ProjectMember(project_id=UUID(project), user_id=user.id, role=ProjectRole.VIEWER)
        )
        session.commit()
    headers = {"Authorization": f"Bearer {token}"}
    assert (
        client.get(
            f"/api/v1/projects/{project}/matching-proposals/{row['id']}", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/projects/{project}/matching-proposals/{row['id']}/resolve",
            headers=headers,
            json={"resolution": "NO_NEED", "review_note": "Viewer cannot review"},
        ).status_code
        == 403
    )


@pytest.mark.parametrize("noise", [False, True])
def test_llm_no_need_cannot_discard_feedback_when_backend_finds_matching_evidence(client, noise):
    project, feedback, _, _ = prepare(client, no_need=True, noise=noise)
    assert analyze(client, project, feedback)["status"] == "COMPLETED"
    row = proposals(client, project)["data"][0]
    assert row["matching_snapshot"]["evaluation"]["decision"] == "MATCH"
    assert row["status"] == "PENDING_REVIEW" and row["match_decision"] == "NEEDS_REVIEW"
    assert count_links(client, feedback) == 0


@pytest.mark.parametrize("confirm_target", [False, True])
def test_ba_can_link_need_created_in_same_run_outside_original_candidate_snapshot(
    client, confirm_target
):
    project, feedback, _, _ = prepare(client, needs=False)
    second = _create_feedback(client, project, "Tôi muốn đăng nhập Google.")

    class SeparateSignals(MatchingAI):
        async def analyze_feedback(self, context):
            output = await super().analyze_feedback(context)
            data = output.model_dump(mode="json")
            signal = data["candidate_needs"][0]
            data["candidate_needs"] = [
                {**signal, "source_feedback_ids": [item["id"]]} for item in context["feedback"]
            ]
            return FeedbackAnalysisOutput.model_validate(data)

    client.app.state.analysis_dispatcher.ai_client = SeparateSignals()
    accepted = client.post(
        f"/api/v1/projects/{project}/analysis/feedback",
        headers={"Idempotency-Key": str(uuid4())},
        json={"mode": "SELECTED", "feedback_ids": [feedback, second]},
    )
    assert accepted.status_code == 202
    run_id = accepted.json()["data"]["analysis_run_id"]
    dispatch(client, run_id)
    rows = proposals(client, project)["data"]
    applied = next(row for row in rows if row["status"] == "APPLIED")
    pending = next(row for row in rows if row["status"] == "PENDING_REVIEW")
    assert pending["reason"] == "new_group_requires_duplicate_review"
    assert pending["matching_snapshot"]["candidate_scores"] == []
    target = applied["final_need_id"]
    snapshot = deepcopy(pending["matching_snapshot"])
    if confirm_target:
        assert client.post(f"/api/v1/projects/{project}/needs/{target}/confirm").status_code == 200
    before = client.get(f"/api/v1/projects/{project}/needs/{target}/review-decisions").json()[
        "data"
    ]
    linked = resolve(client, project, pending["id"], need_id=target)
    assert linked.status_code == 200
    assert linked.json()["data"]["final_need_id"] == target
    assert linked.json()["data"]["matching_snapshot"] == snapshot
    assert count_links(client, pending["feedback_id"]) == 1
    with client.app.state.session_factory() as session:
        need = session.get(UserNeed, UUID(target))
        assert str(need.source_analysis_run_id) == run_id
        assert need.status == (
            UserNeedStatus.CONFIRMED if confirm_target else UserNeedStatus.CANDIDATE
        )
    assert (
        client.get(f"/api/v1/projects/{project}/needs/{target}/review-decisions").json()["data"]
        == before
    )


@pytest.mark.parametrize("resolution", ["LINK_EXISTING", "CREATE_NEW"])
@pytest.mark.parametrize(
    "note", [{}, {"review_note": None}, {"review_note": ""}, {"review_note": " \t\n "}]
)
def test_optional_review_note_is_stored_as_null_without_changing_matching(client, resolution, note):
    project, feedback, need, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    before = proposals(client, project)["data"][0]
    payload = {"resolution": resolution, **note}
    if resolution == "LINK_EXISTING":
        payload["need_id"] = need
    else:
        signal = before["matching_snapshot"]["llm_candidate"]
        payload.update(title=signal["title"], description=signal["description"])
    path = f"/api/v1/projects/{project}/matching-proposals/{before['id']}"
    response = client.post(path + "/resolve", json=payload)
    assert response.status_code == 200
    after = response.json()["data"]
    assert after["review_note"] is None and after["resolution"] == resolution
    assert after["reviewed_by_id"] is not None and after["resolved_at"] is not None
    for field in ("matching_snapshot", "matching_score", "match_decision", "analysis_run_id"):
        assert after[field] == before[field]
    with client.app.state.session_factory() as session:
        assert session.get(FeedbackMatchingProposal, UUID(after["id"])).review_note is None
    assert client.get(path).json()["data"] == after
    assert client.post(path + "/resolve", json=payload).status_code == 409
    assert client.get(path).json()["data"] == after
    assert (
        client.get(
            f"/api/v1/projects/{project}/needs/{after['final_need_id']}/review-decisions"
        ).json()["data"]
        == []
    )


@pytest.mark.parametrize(
    "note", [{}, {"review_note": None}, {"review_note": ""}, {"review_note": " \t\n "}]
)
def test_no_need_requires_real_note_and_does_not_mutate_proposal_on_error(client, note):
    project, feedback, _, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    before = proposals(client, project)["data"][0]
    path = f"/api/v1/projects/{project}/matching-proposals/{before['id']}"
    response = client.post(path + "/resolve", json={"resolution": "NO_NEED", **note})
    assert response.status_code == 422
    assert client.get(path).json()["data"] == before
    assert count_links(client, feedback) == 0


@pytest.mark.parametrize("resolution", ["LINK_EXISTING", "CREATE_NEW", "NO_NEED"])
def test_supplied_note_is_trimmed_and_existing_resolved_note_remains_readable(client, resolution):
    project, feedback, need, ai = prepare(client)
    ai.need_id = None
    analyze(client, project, feedback)
    before = proposals(client, project)["data"][0]
    payload = {"resolution": resolution, "review_note": " \nBA đã kiểm tra bằng chứng. \t"}
    if resolution == "LINK_EXISTING":
        payload["need_id"] = need
    response = client.post(
        f"/api/v1/projects/{project}/matching-proposals/{before['id']}/resolve", json=payload
    )
    assert response.status_code == 200
    after = response.json()["data"]
    for _ in range(2):
        read = client.get(f"/api/v1/projects/{project}/matching-proposals/{before['id']}").json()[
            "data"
        ]
        assert read == after and read["review_note"] == "BA đã kiểm tra bằng chứng."
    assert after["matching_snapshot"] == before["matching_snapshot"]
