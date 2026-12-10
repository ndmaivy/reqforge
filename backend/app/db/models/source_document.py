"""Private source bytes and immutable citations; no static/public storage paths."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class SourceDocument(Base):
    __tablename__ = "source_documents"
    __table_args__ = (
        UniqueConstraint("id", "project_id", name="uq_source_document_project"),
        UniqueConstraint("preview_id", name="uq_source_document_preview"),
        UniqueConstraint("storage_key", name="uq_source_document_storage"),
        CheckConstraint("byte_size > 0 AND length(content) = byte_size", name="ck_document_size"),
        CheckConstraint(
            "(status = 'STAGED' AND expires_at IS NOT NULL) OR "
            "(status = 'AVAILABLE' AND expires_at IS NULL)",
            name="ck_document_state",
        ),
        Index("ix_source_documents_project", "project_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    uploaded_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    mime_type: Mapped[str] = mapped_column(String(100))
    byte_size: Mapped[int] = mapped_column(BigInteger)
    storage_key: Mapped[str] = mapped_column(String(100))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    preview_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceAnchor(Base):
    __tablename__ = "source_anchors"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["source_documents.id", "source_documents.project_id"],
            ondelete="RESTRICT",
            name="fk_anchor_document_project",
        ),
        UniqueConstraint("feedback_id", name="uq_anchor_feedback"),
        CheckConstraint("page IS NULL OR page > 0", name="ck_anchor_page"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID]
    document_id: Mapped[UUID]
    # Intentional retained identifier, not a cascading FK: safe Import Undo may delete
    # unused Feedback while the original document/anchor remains historical evidence.
    feedback_id: Mapped[UUID | None]
    page: Mapped[int | None]
    quote: Mapped[str] = mapped_column(Text)
    extraction_version: Mapped[str] = mapped_column(String(100))
    geometry: Mapped[dict] = mapped_column(JSON_TYPE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RequirementDocumentCitation(Base):
    __tablename__ = "requirement_document_citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["source_documents.id", "source_documents.project_id"],
            ondelete="RESTRICT",
            name="fk_citation_document_project",
        ),
        ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            ["requirements.id", "requirements.project_id"],
            ondelete="RESTRICT",
            name="fk_citation_requirement_project",
        ),
        UniqueConstraint("requirement_id", "document_id", name="uq_requirement_document"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID]
    requirement_id: Mapped[UUID]
    document_id: Mapped[UUID]
    created_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def immutable(mapper, connection, target):
    raise ValueError("Source evidence is immutable")


for model in (SourceAnchor, RequirementDocumentCitation):
    event.listen(model, "before_update", immutable)
    event.listen(model, "before_delete", immutable)


@event.listens_for(SourceDocument, "before_update")
def protect_document(mapper, connection, target):
    state = inspect(target)
    changed = {a.key for a in state.attrs if a.history.has_changes()}
    if changed - {"status", "expires_at"} or state.attrs.status.history.deleted != ["STAGED"]:
        immutable(mapper, connection, target)
    if target.status != "AVAILABLE" or target.expires_at is not None:
        immutable(mapper, connection, target)


@event.listens_for(SourceDocument, "before_delete")
def protect_document_delete(mapper, connection, target):
    if target.status != "STAGED":
        immutable(mapper, connection, target)
