from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.models import (
    AnalysisRun,
    Project,
    ProjectMember,
    Requirement,
    ReviewDecisionEvent,
    User,
    UserNeed,
)
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    GeneratedByType,
    ProjectRole,
    RequirementSourceType,
    RequirementStatus,
    RequirementType,
    ReviewDecision,
    ReviewSubjectType,
    UserNeedStatus,
)


def _project(client, name: str = "Review statistics") -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201
    return response.json()["data"]["id"]


def _add_ai_run(session, project_id: UUID, user_id: UUID, name: str) -> AnalysisRun:
    analysis_type = (
        AnalysisType.FEEDBACK_ANALYSIS
        if name.startswith("need")
        else AnalysisType.REQUIREMENT_GENERATION
    )
    run = AnalysisRun(
        project_id=project_id,
        analysis_type=analysis_type,
        model="stub-v1",
        idempotency_key=f"statistics-{name}-{uuid4()}",
        created_by_id=user_id,
        status=AnalysisStatus.COMPLETED,
        input_snapshot={},
        output_json={},
    )
    session.add(run)
    session.flush()
    return run


def _event(
    *,
    project_id: UUID,
    subject_type: ReviewSubjectType,
    subject_id: UUID,
    decision: ReviewDecision,
    confidence: Decimal | None,
    decided_at: datetime,
    source_run_id: UUID | None,
    proposal_snapshot: dict,
) -> ReviewDecisionEvent:
    return ReviewDecisionEvent(
        project_id=project_id,
        subject_type=subject_type,
        subject_id=subject_id,
        decision=decision,
        previous_status="NEEDS_REVIEW",
        new_status=decision.value,
        reviewer_id=None,
        decided_at=decided_at,
        source_analysis_run_id=source_run_id,
        ai_confidence_snapshot=confidence,
        proposal_snapshot=proposal_snapshot,
    )


def _seed_statistics_fixture(client, project_id: str) -> dict[str, UUID]:
    ids: dict[str, UUID] = {}
    project_uuid = UUID(project_id)
    with client.app.state.session_factory() as session:
        user_id = session.scalar(select(User.id).where(User.email == "test@example.com"))
        need_run = _add_ai_run(session, project_uuid, user_id, "need-seed")
        need_confirmed = UserNeed(
            project_id=project_uuid,
            title="AI need confirmed",
            description="AI generated need",
            status=UserNeedStatus.CONFIRMED,
            confidence=Decimal("0.1000"),  # deliberately changed after the review event
            source_analysis_run_id=need_run.id,
        )
        need_rejected = UserNeed(
            project_id=project_uuid,
            title="AI need rejected",
            description="Another AI generated need",
            status=UserNeedStatus.REJECTED,
            confidence=None,
            source_analysis_run_id=need_run.id,
        )
        need_unreviewed = UserNeed(
            project_id=project_uuid,
            title="AI need awaiting review",
            description="Not reviewed yet",
            status=UserNeedStatus.CANDIDATE,
            confidence=Decimal("0.7100"),
            source_analysis_run_id=need_run.id,
        )
        need_manual_or_unknown = UserNeed(
            project_id=project_uuid,
            title="Unattributed need",
            description="No source analysis run",
            status=UserNeedStatus.CANDIDATE,
            confidence=Decimal("0.9900"),
            source_analysis_run_id=None,
        )
        req_run = _add_ai_run(session, project_uuid, user_id, "requirement-seed")
        requirement_ai = Requirement(
            project_id=project_uuid,
            title="AI requirement",
            description="Generated requirement",
            type=RequirementType.FUNCTIONAL,
            status=RequirementStatus.APPROVED,
            generated_by=GeneratedByType.AI,
            source_type=RequirementSourceType.AI_FROM_USER_NEED,
            source_analysis_run_id=req_run.id,
            confidence=Decimal("0.9900"),  # events below retain the original snapshot
        )
        requirement_manual = Requirement(
            project_id=project_uuid,
            title="Manual requirement",
            description="Manually written requirement",
            type=RequirementType.FUNCTIONAL,
            status=RequirementStatus.APPROVED,
            generated_by=GeneratedByType.HUMAN,
            source_type=RequirementSourceType.MANUAL,
            source_analysis_run_id=None,
            confidence=None,
        )
        session.add_all(
            [need_confirmed, need_rejected, need_unreviewed, need_manual_or_unknown,
             requirement_ai, requirement_manual]
        )
        session.flush()
        for name, value in (
            ("need_confirmed", need_confirmed),
            ("need_rejected", need_rejected),
            ("need_unreviewed", need_unreviewed),
            ("requirement_ai", requirement_ai),
            ("requirement_manual", requirement_manual),
        ):
            ids[name] = value.id

        def time(day: int) -> datetime:
            return datetime(2026, 2, day, 12, 0, tzinfo=UTC)
        events = [
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.USER_NEED,
                subject_id=need_confirmed.id,
                decision=ReviewDecision.CONFIRMED,
                confidence=Decimal("0.9100"),
                decided_at=time(1),
                source_run_id=need_run.id,
                proposal_snapshot={"source_analysis_run_id": str(need_run.id)},
            ),
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.USER_NEED,
                subject_id=need_rejected.id,
                decision=ReviewDecision.REJECTED,
                confidence=None,
                decided_at=time(2),
                source_run_id=need_run.id,
                proposal_snapshot={"source_analysis_run_id": str(need_run.id)},
            ),
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.REQUIREMENT,
                subject_id=requirement_ai.id,
                decision=ReviewDecision.APPROVED,
                confidence=Decimal("0.4100"),
                decided_at=time(1),
                source_run_id=req_run.id,
                proposal_snapshot={
                    "source_analysis_run_id": str(req_run.id),
                    "generated_by": "AI",
                },
            ),
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.REQUIREMENT,
                subject_id=requirement_ai.id,
                decision=ReviewDecision.REOPENED,
                confidence=Decimal("0.4100"),
                decided_at=time(2),
                source_run_id=req_run.id,
                proposal_snapshot={
                    "source_analysis_run_id": str(req_run.id),
                    "generated_by": "AI",
                },
            ),
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.REQUIREMENT,
                subject_id=requirement_ai.id,
                decision=ReviewDecision.APPROVED,
                confidence=Decimal("0.4100"),
                decided_at=time(3),
                source_run_id=req_run.id,
                proposal_snapshot={
                    "source_analysis_run_id": str(req_run.id),
                    "generated_by": "AI",
                },
            ),
            _event(
                project_id=project_uuid,
                subject_type=ReviewSubjectType.REQUIREMENT,
                subject_id=requirement_manual.id,
                decision=ReviewDecision.APPROVED,
                confidence=Decimal("0.9900"),
                decided_at=time(3),
                source_run_id=None,
                proposal_snapshot={"generated_by": "HUMAN"},
            ),
        ]
        session.add_all(events)
        session.commit()
    return ids


def test_stats_separate_event_and_proposal_levels_and_use_snapshots(client):
    project_id = _project(client)
    ids = _seed_statistics_fixture(client, project_id)

    need_response = client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics",
        params={"subject_type": "USER_NEED"},
    )
    assert need_response.status_code == 200
    need_stats = need_response.json()["data"]
    assert need_stats["event_level"]["total_events"] == 2
    assert need_stats["event_level"]["accepted_events"] == 1
    assert need_stats["event_level"]["rejected_events"] == 1
    assert need_stats["event_level"]["reopened_events"] == 0
    assert need_stats["event_level"]["confidence_null_events"] == 1
    assert need_stats["event_level"]["acceptance_rate"] == 0.5
    assert need_stats["proposal_level"]["total_ai_proposals"] == 3
    assert need_stats["proposal_level"]["reviewed_proposals"] == 2
    assert need_stats["proposal_level"]["proposals_without_recorded_review"] == 1
    assert need_stats["proposal_level"]["review_coverage"] == 2 / 3
    assert need_stats["proposal_level"]["acceptance_rate"] == 0.5
    assert need_stats["proposal_level"]["non_ai_or_unattributed_current_entities"] == 1
    assert need_stats["proposal_level"]["reviewed_confidence_null_proposals"] == 1
    assert next(
        bucket
        for bucket in need_stats["proposal_level"]["by_first_review_confidence"]
        if bucket["band"] == "NULL"
    )["proposal_count"] == 1

    requirement_response = client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics",
        params={"subject_type": "REQUIREMENT"},
    )
    assert requirement_response.status_code == 200
    requirement_stats = requirement_response.json()["data"]
    assert requirement_stats["event_level"]["total_events"] == 3
    assert requirement_stats["event_level"]["accepted_events"] == 2
    assert requirement_stats["event_level"]["reopened_events"] == 1
    assert requirement_stats["proposal_level"]["total_ai_proposals"] == 1
    assert requirement_stats["proposal_level"]["reviewed_proposals"] == 1
    assert requirement_stats["proposal_level"]["accepted_proposals"] == 1
    assert requirement_stats["proposal_level"]["awaiting_review_proposals"] == 0
    low_bucket = requirement_stats["event_level"]["by_confidence"][0]
    assert low_bucket["band"] == "LOW"
    assert low_bucket["event_count"] == 3  # snapshot 0.41, not current entity confidence 0.99

    # Reopen adds an event, not a proposal. The latest Reopen is awaiting review.
    reopened = client.post(
        f"/api/v1/projects/{project_id}/requirements/{ids['requirement_ai']}/reopen"
    )
    assert reopened.status_code == 200
    reopened_stats = client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics",
        params={"subject_type": "REQUIREMENT"},
    ).json()["data"]
    assert reopened_stats["event_level"]["total_events"] == 4
    assert reopened_stats["event_level"]["reopened_events"] == 2
    assert reopened_stats["proposal_level"]["total_ai_proposals"] == 1
    assert reopened_stats["proposal_level"]["awaiting_review_proposals"] == 1
    assert reopened_stats["proposal_level"]["accepted_proposals"] == 0


def test_confidence_bands_keep_null_separate_and_use_display_thresholds():
    from app.modules.review_decisions.statistics_service import _confidence_band

    assert _confidence_band(None) == "NULL"
    assert _confidence_band(Decimal("0.4999")) == "LOW"
    assert _confidence_band(Decimal("0.5000")) == "MEDIUM"
    assert _confidence_band(Decimal("0.7999")) == "MEDIUM"
    assert _confidence_band(Decimal("0.8000")) == "HIGH"


def test_stats_date_range_filters_events_but_proposal_scope_is_explicitly_all_time(client):
    project_id = _project(client)
    _seed_statistics_fixture(client, project_id)
    response = client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics",
        params={
            "subject_type": "REQUIREMENT",
            "decided_from": "2026-02-02T00:00:00Z",
            "decided_to": "2026-02-02T16:59:59Z",
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["event_level"]["total_events"] == 1
    assert data["event_level"]["reopened_events"] == 1
    assert data["proposal_scope"] == "ALL_TIME"
    assert data["proposal_level"]["total_ai_proposals"] == 1


def test_stats_empty_project_has_zero_counts_and_null_rates(client):
    project_id = _project(client, "Empty statistics")
    response = client.get(f"/api/v1/projects/{project_id}/review-decisions/statistics")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["event_level"]["total_events"] == 0
    assert data["event_level"]["acceptance_rate"] is None
    assert data["proposal_level"]["total_ai_proposals"] == 0
    assert data["proposal_level"]["review_coverage"] is None
    assert data["proposal_level"]["acceptance_rate"] is None
    assert all(bucket["event_count"] == 0 for bucket in data["event_level"]["by_confidence"])


def test_stats_authorization_is_project_scoped(client):
    project_id = _project(client, "Authorized stats")
    with client.app.state.session_factory() as session:
        other_user = User(
            full_name="Other",
            email="other-stats@example.com",
            password_hash="unused",
        )
        session.add(other_user)
        other_project = Project(name="Private project")
        session.add(other_project)
        session.flush()
        session.add(
            ProjectMember(
                project_id=other_project.id,
                user_id=other_user.id,
                role=ProjectRole.OWNER,
            )
        )
        session.commit()
        private_project_id = other_project.id

    assert client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics"
    ).status_code == 200
    denied = client.get(
        f"/api/v1/projects/{private_project_id}/review-decisions/statistics"
    )
    assert denied.status_code == 404


def test_stats_rejects_reversed_date_range(client):
    project_id = _project(client, "Invalid date range")
    response = client.get(
        f"/api/v1/projects/{project_id}/review-decisions/statistics",
        params={
            "decided_from": "2026-02-03T00:00:00+07:00",
            "decided_to": "2026-02-02T16:59:59Z",
        },
    )
    assert response.status_code == 422
