from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_session
from app.api.schemas import DataResponse
from app.db.models import User
from app.db.models.enums import ReviewSubjectType
from app.modules.review_decisions.statistics_schemas import ReviewDecisionStatisticsResponse
from app.modules.review_decisions.statistics_service import ReviewDecisionStatisticsService

project_router = APIRouter(
    prefix="/projects/{project_id}/review-decisions",
    tags=["Review Decisions"],
)


@project_router.get(
    "/statistics",
    response_model=DataResponse[ReviewDecisionStatisticsResponse],
    summary="Get AI confidence and human review statistics",
)
def get_review_decision_statistics(
    project_id: UUID,
    subject_type: ReviewSubjectType | None = None,
    decided_from: datetime | None = Query(default=None),
    decided_to: datetime | None = Query(default=None),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[ReviewDecisionStatisticsResponse]:
    if decided_from and decided_to:
        normalized_from = (
            decided_from.replace(tzinfo=UTC)
            if decided_from.tzinfo is None
            else decided_from.astimezone(UTC)
        )
        normalized_to = (
            decided_to.replace(tzinfo=UTC)
            if decided_to.tzinfo is None
            else decided_to.astimezone(UTC)
        )
        if normalized_from > normalized_to:
            raise HTTPException(
                status_code=422,
                detail="decided_from must not be after decided_to",
            )
    statistics = ReviewDecisionStatisticsService(session).get_statistics(
        project_id,
        current_user.id,
        subject_type=subject_type,
        decided_from=decided_from,
        decided_to=decided_to,
    )
    return DataResponse(data=statistics)
