"""Immutable matching evidence plus a single, separately audited resolution."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import CreatedAtMixin


class FeedbackMatchingProposal(CreatedAtMixin, Base):
    __tablename__ = "feedback_matching_proposals"
    __table_args__ = (
        UniqueConstraint(
            "analysis_run_id", "feedback_id", "signal_index", name="uq_matching_proposal_signal"
        ),
        Index("ix_matching_proposals_queue", "project_id", "status", "created_at", "id"),
        Index("ix_matching_proposals_feedback", "feedback_id"),
        Index("ix_matching_proposals_run", "analysis_run_id"),
        CheckConstraint("signal_index >= -1", name="ck_matching_signal_index"),
        CheckConstraint(
            "match_decision IN ('MATCH', 'NEEDS_REVIEW', 'NO_MATCH')", name="ck_matching_decision"
        ),
        CheckConstraint(
            "matching_score IS NULL OR (matching_score >= 0 AND matching_score <= 1)",
            name="ck_matching_score",
        ),
        CheckConstraint(
            "(status = 'PENDING_REVIEW' AND resolution IS NULL AND final_need_id IS NULL "
            "AND resolved_at IS NULL AND reviewed_by_id IS NULL "
            "AND resolution_snapshot IS NULL) OR "
            "(status = 'APPLIED' AND resolution IN ('LINK_EXISTING', 'CREATE_NEW') "
            "AND final_need_id IS NOT NULL AND resolved_at IS NOT NULL "
            "AND resolution_snapshot IS NOT NULL) OR "
            "(status = 'NO_NEED' AND resolution = 'NO_NEED' AND final_need_id IS NULL "
            "AND resolved_at IS NOT NULL AND resolution_snapshot IS NOT NULL)",
            name="ck_matching_resolution",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="RESTRICT")
    )
    feedback_id: Mapped[UUID] = mapped_column(ForeignKey("feedback.id", ondelete="RESTRICT"))
    signal_index: Mapped[int] = mapped_column()
    # Historical identifiers, like ReviewDecisionEvent.subject_id. Snapshots survive Need deletion.
    llm_proposed_need_id: Mapped[UUID | None] = mapped_column()
    proposed_need_id: Mapped[UUID | None] = mapped_column()
    match_decision: Mapped[str] = mapped_column(String(20))
    matching_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 7))
    reason: Mapped[str] = mapped_column(String(100))
    matching_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
    )
    status: Mapped[str] = mapped_column(String(20))
    resolution: Mapped[str | None] = mapped_column(String(20))
    final_need_id: Mapped[UUID | None] = mapped_column()
    reviewed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    resolution_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
    )


MUTABLE_RESOLUTION_FIELDS = frozenset(
    {
        "status",
        "resolution",
        "final_need_id",
        "reviewed_by_id",
        "resolved_at",
        "review_note",
        "resolution_snapshot",
    }
)


@event.listens_for(FeedbackMatchingProposal, "before_update")
def immutable_matching_snapshot(mapper, connection, target):
    state = inspect(target)
    if any(
        attr.history.has_changes()
        for attr in state.attrs
        if attr.key not in MUTABLE_RESOLUTION_FIELDS
    ):
        raise ValueError("Matching proposal evidence is immutable")
    history = state.attrs.status.history
    if not history.deleted or history.deleted[0] != "PENDING_REVIEW":
        raise ValueError("Matching proposal has already been resolved")
