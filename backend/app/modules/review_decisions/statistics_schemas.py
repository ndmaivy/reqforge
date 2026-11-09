from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.db.models.enums import ReviewSubjectType

ConfidenceBand = Literal["LOW", "MEDIUM", "HIGH", "NULL"]


class EventConfidenceBucket(BaseModel):
    band: ConfidenceBand
    event_count: int
    accepted_events: int
    rejected_events: int
    reopened_events: int


class ProposalConfidenceBucket(BaseModel):
    band: ConfidenceBand
    proposal_count: int
    accepted_proposals: int
    rejected_proposals: int
    awaiting_review_proposals: int


class ReviewEventLevelStatistics(BaseModel):
    total_events: int
    accepted_events: int
    rejected_events: int
    reopened_events: int
    confidence_null_events: int
    acceptance_rate: float | None
    by_confidence: list[EventConfidenceBucket]


class ReviewProposalLevelStatistics(BaseModel):
    total_ai_proposals: int
    non_ai_or_unattributed_current_entities: int
    reviewed_proposals: int
    proposals_without_recorded_review: int
    review_coverage: float | None
    accepted_proposals: int
    rejected_proposals: int
    awaiting_review_proposals: int
    reviewed_confidence_null_proposals: int
    acceptance_rate: float | None
    by_first_review_confidence: list[ProposalConfidenceBucket]


class ReviewDecisionStatisticsResponse(BaseModel):
    project_id: UUID
    subject_type: ReviewSubjectType | None
    confidence_thresholds: dict[str, float]
    event_period: dict[str, datetime | None]
    proposal_scope: Literal["ALL_TIME"]
    proposal_identity: Literal["SUBJECT_TYPE_AND_SUBJECT_ID"]
    event_level: ReviewEventLevelStatistics
    proposal_level: ReviewProposalLevelStatistics
    limitations: list[str]
