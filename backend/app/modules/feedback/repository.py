from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Feedback
from app.db.models.enums import FeedbackStatus
from app.modules.feedback.eligibility import eligible_feedback
from app.modules.feedback.filtering import origin_expressions


class FeedbackRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, feedback: Feedback) -> Feedback:
        self.session.add(feedback)
        return feedback

    def get(self, feedback_id: UUID) -> Feedback | None:
        return self.session.get(Feedback, feedback_id)

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        status: FeedbackStatus | None,
        source: str | None,
        category: str | None,
        user_segment: str | None,
        is_noise: bool | None,
        search: str | None,
        date_from: datetime | None,
        date_to: datetime | None,
        recorded_from: datetime | None = None,
        recorded_before: datetime | None = None,
        import_batch_id: UUID | None = None,
        origin_kind: str | None = None,
        tab: str | None = None,
        channel: str | None = None,
    ) -> tuple[list[Feedback], int]:
        recorded_at, origins = origin_expressions(self.session)
        filters = [Feedback.project_id == project_id]
        if tab == "ACTIVE":
            filters.append(Feedback.status != FeedbackStatus.ARCHIVED)
            filters.append(eligible_feedback())
        elif tab == "ARCHIVED":
            filters.append(Feedback.status == FeedbackStatus.ARCHIVED)
        if origin_kind:
            filters.append(origins[origin_kind])
        if import_batch_id is not None:
            filters.extend([Feedback.import_batch_id == import_batch_id, origins["FILE_IMPORT"]])
        if recorded_from is not None:
            filters.append(recorded_at >= recorded_from)
        if recorded_before is not None:
            filters.append(recorded_at < recorded_before)
        if status is not None:
            filters.append(Feedback.status == status)
        if source:
            filters.append(Feedback.source == source)
        if channel:
            normalized = func.lower(
                func.trim(func.replace(func.coalesce(Feedback.source, ""), "_", " "))
            )
            if channel == "OTHER":
                known = [
                    "interview",
                    "survey",
                    "usability test",
                    "app review",
                    "support",
                    "email",
                    "public feedback form",
                    "manual record",
                ]
                filters.append(normalized.not_in(known))
            else:
                filters.append(normalized == channel.lower().replace("_", " "))
        if category:
            normalized = func.upper(
                func.replace(func.replace(func.coalesce(Feedback.category, ""), "-", "_"), " ", "_")
            )
            if category.upper() == "UNCLASSIFIED":
                filters.append(
                    normalized.not_in(
                        [
                            "USABILITY",
                            "FEATURE_REQUEST",
                            "BUG",
                            "COMPLAINT",
                            "SUGGESTION",
                            "NON_FUNCTIONAL",
                        ]
                    )
                )
            else:
                filters.append(normalized == category.upper().replace("-", "_").replace(" ", "_"))
        if user_segment:
            filters.append(Feedback.user_segment == user_segment)
        if is_noise is not None:
            filters.append(Feedback.is_noise == is_noise)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Feedback.content.ilike(pattern),
                    Feedback.source.ilike(pattern),
                    Feedback.context.ilike(pattern),
                    Feedback.notes.ilike(pattern),
                    func.replace(cast(Feedback.id, String), "-", "").ilike(
                        f"%{search.strip().replace('-', '')}%"
                    ),
                )
            )
        if date_from:
            filters.append(Feedback.feedback_date >= date_from)
        if date_to:
            filters.append(Feedback.feedback_date <= date_to)
        ordering = [Feedback.created_at.desc(), Feedback.id.desc()]
        if tab is not None:
            ordering.insert(
                0,
                case(
                    (Feedback.status == FeedbackStatus.NEW, 0),
                    (Feedback.status == FeedbackStatus.ANALYZED, 1),
                    else_=2,
                ),
            )
        statement = (
            select(Feedback, recorded_at.label("recorded_at")).where(*filters).order_by(*ordering)
        )
        items = []
        for item, timestamp in self.session.execute(
            statement.offset((page - 1) * page_size).limit(page_size)
        ):
            # SQLite stores the application's UTC timestamps without an offset.
            item.recorded_at = (
                timestamp.replace(tzinfo=UTC) if timestamp.tzinfo is None else timestamp
            )
            items.append(item)
        total = self.session.scalar(select(func.count()).select_from(Feedback).where(*filters)) or 0
        return items, total
