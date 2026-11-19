"""CON-02 cases are projections; decisions and exclusions preserve original evidence."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import CreatedAtMixin


class FeedbackConflictCase(CreatedAtMixin, Base):
    __tablename__ = "feedback_conflict_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["feedback_a_id", "project_id"],
            ["feedback.id", "feedback.project_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["feedback_b_id", "project_id"],
            ["feedback.id", "feedback.project_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("project_id", "feedback_a_id", "feedback_b_id", name="uq_conflict_pair"),
        UniqueConstraint("id", "project_id", name="uq_conflict_case_project"),
        CheckConstraint("feedback_a_id < feedback_b_id", name="ck_conflict_canonical_pair"),
        CheckConstraint("revision >= 0", name="ck_conflict_revision"),
        CheckConstraint(
            "status IN ('UNREVIEWED','CLARIFICATION_REQUIRED','RESOLVED')",
            name="ck_conflict_status",
        ),
        Index("ix_conflict_project_time", "project_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    feedback_a_id: Mapped[UUID] = mapped_column(nullable=False)
    feedback_b_id: Mapped[UUID] = mapped_column(nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(
        String(30), default="UNREVIEWED", server_default="UNREVIEWED"
    )


class FeedbackConflictReviewEvent(Base):
    __tablename__ = "feedback_conflict_review_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "project_id"],
            ["feedback_conflict_cases.id", "feedback_conflict_cases.project_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["excluded_feedback_id", "project_id"],
            ["feedback.id", "feedback.project_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["kept_feedback_id", "project_id"],
            ["feedback.id", "feedback.project_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("case_id", "sequence", name="uq_conflict_event_sequence"),
        UniqueConstraint(
            "id", "project_id", "excluded_feedback_id", name="uq_conflict_event_exclusion"
        ),
        CheckConstraint("sequence > 0", name="ck_conflict_event_sequence"),
        CheckConstraint(
            "resolution IN ('KEEP_A_EXCLUDE_B','KEEP_B_EXCLUDE_A','NEEDS_CLARIFICATION')",
            name="ck_conflict_resolution",
        ),
        CheckConstraint(
            "(resolution = 'NEEDS_CLARIFICATION' AND excluded_feedback_id IS NULL "
            "AND kept_feedback_id IS NULL) OR (resolution <> 'NEEDS_CLARIFICATION' "
            "AND excluded_feedback_id IS NOT NULL AND kept_feedback_id IS NOT NULL "
            "AND excluded_feedback_id <> kept_feedback_id AND review_note IS NOT NULL "
            "AND length(trim(review_note)) > 0)",
            name="ck_conflict_exclusion_note",
        ),
        Index("ix_conflict_event_case", "project_id", "case_id", "sequence"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(nullable=False)
    project_id: Mapped[UUID] = mapped_column(nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution: Mapped[str] = mapped_column(String(30), nullable=False)
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kept_feedback_id: Mapped[UUID | None] = mapped_column(nullable=True)
    excluded_feedback_id: Mapped[UUID | None] = mapped_column(nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=False)


class FeedbackExclusion(CreatedAtMixin, Base):
    __tablename__ = "feedback_exclusions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["feedback_id", "project_id"],
            ["feedback.id", "feedback.project_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["event_id", "project_id", "feedback_id"],
            [
                "feedback_conflict_review_events.id",
                "feedback_conflict_review_events.project_id",
                "feedback_conflict_review_events.excluded_feedback_id",
            ],
            ondelete="RESTRICT",
        ),
        Index("ix_feedback_exclusion_project", "project_id"),
    )
    feedback_id: Mapped[UUID] = mapped_column(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(nullable=False)
    event_id: Mapped[UUID] = mapped_column(nullable=False)
