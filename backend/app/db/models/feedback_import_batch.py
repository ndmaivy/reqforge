"""Import origin is immutable; successful undo retains the batch audit record."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    event,
    func,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FeedbackImportBatch(Base):
    __tablename__ = "feedback_import_batches"
    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_feedback_import_batch_project"),
        UniqueConstraint("preview_id", name="uq_feedback_import_preview"),
        Index("ix_feedback_import_batches_project_time", "project_id", "created_at", "id"),
        CheckConstraint("imported_count > 0", name="ck_feedback_import_batch_count"),
        CheckConstraint(
            "(status = 'ACTIVE' AND undone_at IS NULL AND undone_by_id IS NULL) OR "
            "(status = 'UNDONE' AND undone_at IS NOT NULL AND undone_by_id IS NOT NULL)",
            name="ck_feedback_import_batch_state",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    preview_id: Mapped[UUID | None] = mapped_column(nullable=True)
    source_snapshot: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    imported_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    imported_count: Mapped[int] = mapped_column(Integer)
    feedback_ids: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE", server_default="ACTIVE")
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    undone_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


@event.listens_for(FeedbackImportBatch, "before_delete")
def reject_batch_delete(mapper, connection, target):
    raise ValueError("Import batch history cannot be deleted")


@event.listens_for(FeedbackImportBatch, "before_update")
def protect_batch_origin(mapper, connection, target):
    state = inspect(target)
    mutable = {"status", "undone_at", "undone_by_id"}
    if any(attr.history.has_changes() for attr in state.attrs if attr.key not in mutable):
        raise ValueError("Import batch origin is immutable")
    previous = state.attrs.status.history.deleted
    if not previous or previous[0] != "ACTIVE" or target.status != "UNDONE":
        raise ValueError("Import batch can only be undone once")
