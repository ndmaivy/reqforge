from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Requirement, ReviewDecisionEvent, UserNeed
from app.db.models.enums import GeneratedByType, ReviewDecision, ReviewSubjectType
from app.modules.projects.service import ProjectService
from app.modules.review_decisions.statistics_schemas import (
    EventConfidenceBucket,
    ProposalConfidenceBucket,
    ReviewDecisionStatisticsResponse,
    ReviewEventLevelStatistics,
    ReviewProposalLevelStatistics,
)

LOW_MEDIUM_THRESHOLD = Decimal("0.5")
MEDIUM_HIGH_THRESHOLD = Decimal("0.8")

_BANDS = ("LOW", "MEDIUM", "HIGH", "NULL")
_ACCEPTED = {
    ReviewSubjectType.USER_NEED: ReviewDecision.CONFIRMED,
    ReviewSubjectType.REQUIREMENT: ReviewDecision.APPROVED,
}


def _confidence_band(value: Decimal | None) -> str:
    if value is None:
        return "NULL"
    if value < LOW_MEDIUM_THRESHOLD:
        return "LOW"
    if value < MEDIUM_HIGH_THRESHOLD:
        return "MEDIUM"
    return "HIGH"


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _is_ai_event(event: ReviewDecisionEvent) -> bool:
    if event.source_analysis_run_id is not None:
        return True
    if event.proposal_snapshot.get("source_analysis_run_id") is not None:
        return True
    return (
        event.subject_type is ReviewSubjectType.REQUIREMENT
        and event.proposal_snapshot.get("generated_by") == GeneratedByType.AI.value
    )


class ReviewDecisionStatisticsService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.projects = ProjectService(session)

    def get_statistics(
        self,
        project_id: UUID,
        user_id: UUID,
        subject_type: ReviewSubjectType | None = None,
        decided_from: datetime | None = None,
        decided_to: datetime | None = None,
    ) -> ReviewDecisionStatisticsResponse:
        self.projects.get(project_id, user_id)
        subjects = [subject_type] if subject_type else list(ReviewSubjectType)

        project_events = list(
            self.session.scalars(
                select(ReviewDecisionEvent)
                .where(
                    ReviewDecisionEvent.project_id == project_id,
                    ReviewDecisionEvent.subject_type.in_(subjects),
                )
                .order_by(ReviewDecisionEvent.decided_at, ReviewDecisionEvent.id)
            )
        )
        ai_events = [event for event in project_events if _is_ai_event(event)]
        period_events = [
            event
            for event in ai_events
            if (decided_from is None or _as_utc(event.decided_at) >= _as_utc(decided_from))
            and (decided_to is None or _as_utc(event.decided_at) <= _as_utc(decided_to))
        ]

        proposal_ids, excluded_count = self._ai_proposal_ids(project_id, subjects)
        proposal_ids.update((event.subject_type, event.subject_id) for event in ai_events)
        histories: dict[tuple[ReviewSubjectType, UUID], list[ReviewDecisionEvent]] = defaultdict(
            list
        )
        for event in ai_events:
            histories[(event.subject_type, event.subject_id)].append(event)

        event_level = self._event_statistics(period_events)
        proposal_level = self._proposal_statistics(proposal_ids, histories, excluded_count)
        return ReviewDecisionStatisticsResponse(
            project_id=project_id,
            subject_type=subject_type,
            confidence_thresholds={"low_below": 0.5, "high_from": 0.8},
            event_period={"from": decided_from, "to": decided_to},
            proposal_scope="ALL_TIME",
            proposal_identity="SUBJECT_TYPE_AND_SUBJECT_ID",
            event_level=event_level,
            proposal_level=proposal_level,
            limitations=[
                (
                    "Confidence is an AI-reported evidence-strength score, not a calibrated "
                    "probability."
                ),
                (
                    "Event statistics use only confidence snapshots stored on review events; "
                    "null is a separate band."
                ),
                (
                    "Proposal identity remains subject type plus entity ID. Content versions "
                    "are stored separately and are not counted as additional AI proposals."
                ),
                (
                    "Proposal totals and final outcomes are all-time; decided_from/decided_to "
                    "filter event-level counts only."
                ),
                (
                    "Reviewed proposal confidence uses the first non-reopen review event "
                    "snapshot. Unreviewed proposals have no review-time confidence and are not "
                    "placed into confidence bands."
                ),
                (
                    "Event acceptance rate = accepted AI-related events / (accepted + rejected "
                    "AI-related events); Reopen events are excluded from the denominator."
                ),
                (
                    "Proposal review coverage = unique reviewed AI proposals / all unique AI "
                    "proposals in scope."
                ),
                (
                    "Proposal acceptance rate = proposals whose latest decision is accepted / "
                    "(latest accepted + latest rejected); proposals awaiting review are excluded."
                ),
                (
                    "Legacy or unattributed User Needs without a source AnalysisRun cannot be "
                    "reliably distinguished from manually created items and are excluded from "
                    "the AI proposal denominator."
                ),
                (
                    "Review history is not backfilled. A proposal with no recorded event is "
                    "reported as having no review event on record; this does not prove it was "
                    "never reviewed before event history was introduced."
                ),
            ],
        )

    def _ai_proposal_ids(
        self, project_id: UUID, subjects: list[ReviewSubjectType]
    ) -> tuple[set[tuple[ReviewSubjectType, UUID]], int]:
        proposal_ids: set[tuple[ReviewSubjectType, UUID]] = set()
        excluded = 0
        if ReviewSubjectType.USER_NEED in subjects:
            needs = list(
                self.session.scalars(select(UserNeed).where(UserNeed.project_id == project_id))
            )
            for need in needs:
                if need.source_analysis_run_id is not None:
                    proposal_ids.add((ReviewSubjectType.USER_NEED, need.id))
                else:
                    excluded += 1
        if ReviewSubjectType.REQUIREMENT in subjects:
            requirements = list(
                self.session.scalars(
                    select(Requirement).where(Requirement.project_id == project_id)
                )
            )
            for requirement in requirements:
                if requirement.generated_by is GeneratedByType.AI:
                    proposal_ids.add((ReviewSubjectType.REQUIREMENT, requirement.id))
                else:
                    excluded += 1
        return proposal_ids, excluded

    @staticmethod
    def _event_statistics(events: list[ReviewDecisionEvent]) -> ReviewEventLevelStatistics:
        accepted_events = sum(event.decision is _ACCEPTED[event.subject_type] for event in events)
        rejected_events = sum(event.decision is ReviewDecision.REJECTED for event in events)
        reopened_events = sum(event.decision is ReviewDecision.REOPENED for event in events)
        event_buckets: dict[str, dict[str, int]] = {
            band: {
                "event_count": 0,
                "accepted_events": 0,
                "rejected_events": 0,
                "reopened_events": 0,
            }
            for band in _BANDS
        }
        for event in events:
            bucket = event_buckets[_confidence_band(event.ai_confidence_snapshot)]
            bucket["event_count"] += 1
            if event.decision is _ACCEPTED[event.subject_type]:
                bucket["accepted_events"] += 1
            elif event.decision is ReviewDecision.REJECTED:
                bucket["rejected_events"] += 1
            elif event.decision is ReviewDecision.REOPENED:
                bucket["reopened_events"] += 1
        decisive_events = accepted_events + rejected_events
        return ReviewEventLevelStatistics(
            total_events=len(events),
            accepted_events=accepted_events,
            rejected_events=rejected_events,
            reopened_events=reopened_events,
            confidence_null_events=event_buckets["NULL"]["event_count"],
            acceptance_rate=(accepted_events / decisive_events) if decisive_events else None,
            by_confidence=[
                EventConfidenceBucket(band=band, **event_buckets[band]) for band in _BANDS
            ],
        )

    @staticmethod
    def _proposal_statistics(
        proposal_ids: set[tuple[ReviewSubjectType, UUID]],
        histories: dict[tuple[ReviewSubjectType, UUID], list[ReviewDecisionEvent]],
        excluded_count: int,
    ) -> ReviewProposalLevelStatistics:
        buckets: dict[str, dict[str, int]] = {
            band: {
                "proposal_count": 0,
                "accepted_proposals": 0,
                "rejected_proposals": 0,
                "awaiting_review_proposals": 0,
            }
            for band in _BANDS
        }
        reviewed = accepted = rejected = awaiting_review = reviewed_null = 0

        for proposal_id in proposal_ids:
            events = histories.get(proposal_id, [])
            if not events:
                continue
            reviewed += 1
            first_decision = next(
                (event for event in events if event.decision is not ReviewDecision.REOPENED),
                events[0],
            )
            band = _confidence_band(first_decision.ai_confidence_snapshot)
            bucket = buckets[band]
            bucket["proposal_count"] += 1
            if first_decision.ai_confidence_snapshot is None:
                reviewed_null += 1

            final_event = events[-1]
            if final_event.decision in {
                ReviewDecision.CONFIRMED,
                ReviewDecision.APPROVED,
            }:
                accepted += 1
                bucket["accepted_proposals"] += 1
            elif final_event.decision is ReviewDecision.REJECTED:
                rejected += 1
                bucket["rejected_proposals"] += 1
            elif final_event.decision is ReviewDecision.REOPENED:
                awaiting_review += 1
                bucket["awaiting_review_proposals"] += 1

        total = len(proposal_ids)
        unreviewed = total - reviewed
        decisive = accepted + rejected
        return ReviewProposalLevelStatistics(
            total_ai_proposals=total,
            non_ai_or_unattributed_current_entities=excluded_count,
            reviewed_proposals=reviewed,
            proposals_without_recorded_review=unreviewed,
            review_coverage=(reviewed / total) if total else None,
            accepted_proposals=accepted,
            rejected_proposals=rejected,
            awaiting_review_proposals=awaiting_review,
            reviewed_confidence_null_proposals=reviewed_null,
            acceptance_rate=(accepted / decisive) if decisive else None,
            by_first_review_confidence=[
                ProposalConfidenceBucket(band=band, **buckets[band]) for band in _BANDS
            ],
        )
