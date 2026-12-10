"""Immutable content snapshots, separate from lifecycle decisions and validation results."""

from datetime import datetime
from typing import Any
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
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RequirementVersion(Base):
    __tablename__ = "requirement_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            ["requirements.id", "requirements.project_id"],
            ondelete="RESTRICT",
            name="fk_requirement_version_subject",
        ),
        UniqueConstraint("requirement_id", "version_number", name="uq_requirement_version_number"),
        Index("ix_requirement_versions_project", "project_id"),
        CheckConstraint("version_number >= 1", name="ck_requirement_version_number"),
        CheckConstraint(
            "change_kind <> 'AI_GENERATION' OR change_analysis_run_id IS NOT NULL",
            name="ck_requirement_version_ai_run",
        ),
        CheckConstraint(
            "change_kind IN ('MANUAL_CREATE','AI_GENERATION','HUMAN_EDIT','LEGACY_CAPTURE')",
            name="ck_requirement_version_kind",
        ),
        CheckConstraint(
            "(actor_type = 'HUMAN' AND actor_user_id IS NOT NULL "
            "AND change_kind IN ('MANUAL_CREATE','HUMAN_EDIT')) OR "
            "(actor_type = 'AI' AND actor_user_id IS NULL AND change_kind = 'AI_GENERATION') OR "
            "(actor_type = 'SYSTEM' AND actor_user_id IS NULL AND change_kind = 'LEGACY_CAPTURE')",
            name="ck_requirement_version_actor",
        ),
        CheckConstraint(
            "length(content_hash) = 64 AND length(validation_fingerprint) = 64",
            name="ck_requirement_version_hashes",
        ),
        CheckConstraint(
            "jsonb_typeof(content_snapshot) = 'object' AND jsonb_typeof(changed_fields) = 'array'",
            name="ck_requirement_version_json",
        ).ddl_if(dialect="postgresql"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    requirement_id: Mapped[UUID] = mapped_column()
    version_number: Mapped[int] = mapped_column(Integer)
    snapshot_schema_version: Mapped[str] = mapped_column(String(60))
    content_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql")
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    validation_fingerprint: Mapped[str] = mapped_column(String(64))
    validation_fingerprint_version: Mapped[str] = mapped_column(String(60))
    change_kind: Mapped[str] = mapped_column(String(30))
    actor_type: Mapped[str] = mapped_column(String(10))
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    initiated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    change_analysis_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="RESTRICT")
    )
    proposal_source_analysis_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="RESTRICT")
    )
    changed_fields: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    change_note: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


@event.listens_for(RequirementVersion, "before_update")
@event.listens_for(RequirementVersion, "before_delete")
def reject_version_mutation(mapper, connection, target):
    raise ValueError("Requirement versions are immutable")
