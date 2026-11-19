"""CON-03 read-only projection of effective CON-02 exclusions and saved decisions."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import aliased

from app.core.exceptions import DomainError, FeedbackNotFound
from app.db.models import (
    Feedback,
    FeedbackConflictCase,
    FeedbackConflictReviewEvent,
    FeedbackExclusion,
    User,
)
from app.modules.feedback.filtering import utc_window
from app.modules.feedback.schemas import FeedbackOriginResponse, FeedbackResponse
from app.modules.feedback.service import FeedbackService
from app.modules.projects.service import ProjectService


class ExclusionInconsistent(DomainError):
    code = "FEEDBACK_EXCLUSION_INCONSISTENT"
    status_code = 409


class DecisionFeedbackSnapshot(BaseModel):
    id: UUID
    project_id: UUID
    content: str
    status: str
    origin: FeedbackOriginResponse | None = None


class ExcludedFeedbackResponse(BaseModel):
    project_id: UUID
    feedback_id: UUID
    case_id: UUID
    event_id: UUID
    resolution: Literal["KEEP_A_EXCLUDE_B", "KEEP_B_EXCLUDE_A"]
    reviewer_id: UUID
    reviewer_name: str | None
    decided_at: datetime
    review_note: str
    feedback: FeedbackResponse
    kept_feedback: FeedbackResponse
    feedback_snapshot: DecisionFeedbackSnapshot
    kept_feedback_snapshot: DecisionFeedbackSnapshot


class ExcludedFeedbackService:
    def __init__(self, session):
        self.session = session
        self.projects = ProjectService(session)

    @staticmethod
    def _query(project_id):
        excluded, kept = aliased(Feedback), aliased(Feedback)
        event, case = FeedbackConflictReviewEvent, FeedbackConflictCase
        # Outer joins preserve invalid projections so serialization can report inconsistency
        # rather than quietly hiding a broken event, Feedback or provenance reference.
        return (
            select(FeedbackExclusion, event, case, excluded, kept, User.full_name)
            .select_from(FeedbackExclusion)
            .outerjoin(event, event.id == FeedbackExclusion.event_id)
            .outerjoin(case, case.id == event.case_id)
            .outerjoin(excluded, excluded.id == FeedbackExclusion.feedback_id)
            .outerjoin(kept, kept.id == event.kept_feedback_id)
            .outerjoin(User, User.id == event.reviewer_id)
            .where(FeedbackExclusion.project_id == project_id)
        )

    def _serialize(self, row, project_id):
        exclusion, event, case, feedback, kept, reviewer_name = row

        def inconsistent():
            raise ExclusionInconsistent(
                "Exclusion history is inconsistent; no records were changed",
                {"feedback_id": str(exclusion.feedback_id)},
            )

        if event is None or case is None or feedback is None or kept is None:
            inconsistent()
        if any(item.project_id != project_id for item in (event, case, feedback, kept)):
            inconsistent()
        if (
            event.excluded_feedback_id != feedback.id
            or feedback.id == kept.id
            or case.status != "RESOLVED"
            or case.revision != event.sequence
            or reviewer_name is None
            or not event.review_note
            or not event.review_note.strip()
        ):
            inconsistent()
        expected = {
            "KEEP_A_EXCLUDE_B": (case.feedback_b_id, case.feedback_a_id),
            "KEEP_B_EXCLUDE_A": (case.feedback_a_id, case.feedback_b_id),
        }.get(event.resolution)
        if expected != (feedback.id, kept.id):
            inconsistent()
        try:
            raw = event.snapshot["feedback"]
            if not isinstance(raw, list) or len(raw) != 2:
                inconsistent()
            saved = [DecisionFeedbackSnapshot.model_validate(item) for item in raw]
            if {item.id for item in saved} != {feedback.id, kept.id} or any(
                item.project_id != project_id for item in saved
            ):
                inconsistent()
            for item in saved:
                if (
                    item.origin
                    and item.origin.import_batch
                    and (item.origin.import_batch.project_id != project_id)
                ):
                    inconsistent()
                if (
                    item.origin
                    and item.origin.kind == "FILE_IMPORT"
                    and (item.origin.import_batch is None or not item.origin.batch_position)
                ):
                    inconsistent()
            snapshots = {item.id: item for item in saved}
        except (KeyError, TypeError, ValidationError):
            inconsistent()
        service = FeedbackService(self.session)

        def live(item):
            response = FeedbackResponse.model_validate(item)
            response.origin = FeedbackOriginResponse.model_validate(service.describe_origin(item))
            return response

        return ExcludedFeedbackResponse(
            project_id=project_id,
            feedback_id=feedback.id,
            case_id=case.id,
            event_id=event.id,
            resolution=event.resolution,
            reviewer_id=event.reviewer_id,
            reviewer_name=reviewer_name,
            decided_at=(
                event.decided_at.replace(tzinfo=UTC)
                if event.decided_at.tzinfo is None
                else event.decided_at
            ),
            review_note=event.review_note,
            feedback=live(feedback),
            kept_feedback=live(kept),
            feedback_snapshot=snapshots[feedback.id],
            kept_feedback_snapshot=snapshots[kept.id],
        )

    def list(
        self,
        project_id,
        user_id,
        page,
        page_size,
        *,
        decided_from=None,
        decided_before=None,
        reviewer_id=None,
    ):
        self.projects.get(project_id, user_id)
        decided_from, decided_before = utc_window(decided_from, decided_before)
        query = self._query(project_id)
        event = FeedbackConflictReviewEvent
        timestamp = event.decided_at
        # SQLite server defaults omit fractional seconds, while bound datetimes include
        # them. Normalize this test/runtime dialect's text representation without losing
        # microseconds; PostgreSQL compares native timestamptz values directly.
        if self.session.get_bind().dialect.name == "sqlite":
            value = cast(timestamp, String)
            fraction = func.substr(func.substr(value, 21).op("||")("000000"), 1, 6)
            timestamp = func.substr(value, 1, 19).op("||")(".").op("||")(fraction)
            decided_from = decided_from.strftime("%Y-%m-%d %H:%M:%S.%f") if decided_from else None
            decided_before = (
                decided_before.strftime("%Y-%m-%d %H:%M:%S.%f") if decided_before else None
            )
        if decided_from is not None:
            query = query.where(timestamp >= decided_from)
        if decided_before is not None:
            query = query.where(timestamp < decided_before)
        if reviewer_id is not None:
            query = query.where(event.reviewer_id == reviewer_id)
        total = self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self.session.execute(
            query.order_by(timestamp.desc(), FeedbackExclusion.feedback_id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return [self._serialize(row, project_id) for row in rows], total

    def get(self, project_id, feedback_id, user_id):
        self.projects.get(project_id, user_id)
        row = self.session.execute(
            self._query(project_id).where(FeedbackExclusion.feedback_id == feedback_id)
        ).one_or_none()
        if row is None:
            raise FeedbackNotFound("Excluded feedback not found")
        return self._serialize(row, project_id)
