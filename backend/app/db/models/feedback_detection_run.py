"""Detection observations are separate from BA decisions and analysis consumption."""

from uuid import UUID, uuid4

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import CreatedAtMixin


class FeedbackDetectionRun(CreatedAtMixin, Base):
    __tablename__ = "feedback_detection_runs"
    __table_args__ = (
        UniqueConstraint("project_id", "created_by_id", "idempotency_key", name="uq_detection_key"),
        CheckConstraint("status IN ('RUNNING','COMPLETED','FAILED')", name="ck_detection_status"),
        Index("ix_detection_project", "project_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    created_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(255))
    snapshot: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    results: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
