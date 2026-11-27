"""Snapshot the experimental policy and authorized context once, before enqueue commits."""

from decimal import Decimal

from sqlalchemy import select

from app.db.models import Feedback, UserNeed
from app.db.models.enums import UserNeedStatus
from app.modules.analysis.need_matching.scoring import ALGORITHM_VERSION, MatchingPolicy
from app.modules.analysis.need_matching.semantics import EXTRACTOR_VERSION
from app.modules.feedback.eligibility import eligible_feedback

CALIBRATION_ID = (
    "synthetic_development:8f210aea420685206ce5c57047b356b37935bdfc81839c5a75a975d596339869"
)


def configured_policy(settings) -> MatchingPolicy:
    thresholds = (
        settings.feedback_need_match_threshold,
        settings.feedback_need_review_threshold,
        settings.feedback_need_minimum_margin,
    )
    calibration = (
        CALIBRATION_ID
        if thresholds == (Decimal("0.7625000"), Decimal("0.6388889"), Decimal("0.0285714"))
        else "uncalibrated_config_override"
    )
    return MatchingPolicy(
        settings.feedback_need_match_threshold,
        settings.feedback_need_review_threshold,
        settings.feedback_need_minimum_margin,
        settings.feedback_need_candidate_limit,
        calibration,
    )


def feedback_snapshot(item):
    return {
        "id": str(item.id),
        "content": item.content,
        "source": item.source,
        # Keep legacy PENDING snapshots compatible when the new nullable field is absent.
        **({"source_metadata": item.source_metadata} if item.source_metadata is not None else {}),
        "feedback_date": item.feedback_date.isoformat() if item.feedback_date else None,
    }


def need_snapshot(need):
    return {
        "id": str(need.id),
        "title": need.title,
        "description": need.description,
        "status": need.status.value,
    }


def capture_matching_snapshot(session, project, feedback_ids, policy):
    feedback = list(
        session.scalars(select(Feedback).where(Feedback.id.in_(feedback_ids), eligible_feedback()))
    )
    by_id = {item.id: item for item in feedback}
    needs = session.scalars(
        select(UserNeed)
        .where(
            UserNeed.project_id == project.id,
            UserNeed.status.in_([UserNeedStatus.CANDIDATE, UserNeedStatus.CONFIRMED]),
        )
        .order_by(UserNeed.id)
    )
    return {
        "matching_algorithm_version": ALGORITHM_VERSION,
        "matching_extractor_version": EXTRACTOR_VERSION,
        "matching_policy": policy.snapshot(),
        "matching_policy_experimental": True,
        "matching_context": {
            "project": {
                key: str(project.id) if key == "id" else getattr(project, key)
                for key in ("id", "name", "description", "goal", "target_users", "platform")
            },
            "feedback": [feedback_snapshot(by_id[identifier]) for identifier in feedback_ids],
            "existing_needs": [need_snapshot(need) for need in needs],
        },
    }
