from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.enums import FeedbackStatus
from app.db.models.mixins import TimestampMixin


class Feedback(TimestampMixin, Base):
    __tablename__ = "feedback"
    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_feedback_id_project"),
        ForeignKeyConstraint(
            ["import_batch_id", "project_id"],
            ["feedback_import_batches.id", "feedback_import_batches.project_id"],
            ondelete="RESTRICT",
            name="fk_feedback_import_batch_project",
        ),
        Index("ix_feedback_import_batch_id", "import_batch_id"),
        Index("ix_feedback_project_id", "project_id"),
        Index("ix_feedback_status", "status"),
        Index("ix_feedback_category", "category"),
        UniqueConstraint(
            "public_form_id",
            "public_submission_key",
            name="uq_feedback_form_submission_key",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), nullable=False)
    import_batch_id: Mapped[UUID | None] = mapped_column(nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str | None] = mapped_column(String(255))
    source_metadata: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
    )
    user_segment: Mapped[str | None] = mapped_column(String(255))
    context: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    feedback_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    category: Mapped[str | None] = mapped_column(String(100))
    is_noise: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    status: Mapped[FeedbackStatus] = mapped_column(
        Enum(FeedbackStatus, name="feedback_status"),
        nullable=False,
        default=FeedbackStatus.NEW,
        server_default=FeedbackStatus.NEW.value,
    )
    public_form_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("public_feedback_forms.id", ondelete="SET NULL")
    )
    submitted_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    public_submission_key: Mapped[str | None] = mapped_column(String(255))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    project: Mapped[Project] = relationship(back_populates="feedback_items")
    exclusion: Mapped[FeedbackExclusion | None] = relationship(
        "FeedbackExclusion", uselist=False, lazy="selectin", viewonly=True
    )
    need_links: Mapped[list[FeedbackNeedLink]] = relationship(back_populates="feedback")
    similarity_links_low: Mapped[list[FeedbackSimilarityLink]] = relationship(
        foreign_keys="FeedbackSimilarityLink.feedback_low_id", back_populates="feedback_low"
    )
    similarity_links_high: Mapped[list[FeedbackSimilarityLink]] = relationship(
        foreign_keys="FeedbackSimilarityLink.feedback_high_id", back_populates="feedback_high"
    )


from app.db.models.feedback_conflict import FeedbackExclusion  # noqa: E402
from app.db.models.feedback_need_link import FeedbackNeedLink  # noqa: E402
from app.db.models.feedback_similarity_link import FeedbackSimilarityLink  # noqa: E402
from app.db.models.project import Project  # noqa: E402
