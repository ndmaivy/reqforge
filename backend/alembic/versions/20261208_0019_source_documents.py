"""Private retained source documents and immutable anchors; no historical backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261208_0019"
down_revision = "20261130_0018"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "source_documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("storage_key", sa.String(100), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("preview_id", sa.Uuid()),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("id", "project_id", name="uq_source_document_project"),
        sa.UniqueConstraint("preview_id", name="uq_source_document_preview"),
        sa.UniqueConstraint("storage_key", name="uq_source_document_storage"),
        sa.CheckConstraint(
            "byte_size > 0 AND length(content) = byte_size", name="ck_document_size"
        ),
        sa.CheckConstraint(
            "(status = 'STAGED' AND expires_at IS NOT NULL) OR "
            "(status = 'AVAILABLE' AND expires_at IS NULL)",
            name="ck_document_state",
        ),
    )
    op.create_index(
        "ix_source_documents_project", "source_documents", ["project_id", "created_at", "id"]
    )
    op.create_table(
        "source_anchors",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("feedback_id", sa.Uuid()),
        sa.Column("page", sa.Integer()),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("extraction_version", sa.String(100), nullable=False),
        sa.Column("geometry", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["source_documents.id", "source_documents.project_id"],
            ondelete="RESTRICT",
            name="fk_anchor_document_project",
        ),
        sa.UniqueConstraint("feedback_id", name="uq_anchor_feedback"),
        sa.CheckConstraint("page IS NULL OR page > 0", name="ck_anchor_page"),
    )
    op.create_table(
        "requirement_document_citations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "project_id"],
            ["source_documents.id", "source_documents.project_id"],
            ondelete="RESTRICT",
            name="fk_citation_document_project",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            ["requirements.id", "requirements.project_id"],
            ondelete="RESTRICT",
            name="fk_citation_requirement_project",
        ),
        sa.UniqueConstraint("requirement_id", "document_id", name="uq_requirement_document"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
        CREATE FUNCTION protect_source_document() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            IF OLD.status <> 'STAGED' THEN
              RAISE EXCEPTION 'Retained source document is immutable' USING ERRCODE='23514';
            END IF;
            RETURN OLD;
          END IF;
          IF OLD.status <> 'STAGED' OR NEW.status <> 'AVAILABLE' OR NEW.expires_at IS NOT NULL
            OR (to_jsonb(NEW) - ARRAY['status','expires_at']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status','expires_at']) THEN
            RAISE EXCEPTION 'Retained source document is immutable' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER source_document_immutable BEFORE UPDATE OR DELETE ON source_documents
          FOR EACH ROW EXECUTE FUNCTION protect_source_document();
        CREATE FUNCTION protect_source_citation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'Source evidence is append-only' USING ERRCODE='23514';
        END $$;
        CREATE TRIGGER source_anchor_immutable BEFORE UPDATE OR DELETE ON source_anchors
          FOR EACH ROW EXECUTE FUNCTION protect_source_citation();
        CREATE TRIGGER requirement_citation_immutable BEFORE UPDATE OR DELETE
          ON requirement_document_citations
          FOR EACH ROW EXECUTE FUNCTION protect_source_citation();
        """)


def downgrade():
    for table in ("source_documents", "source_anchors", "requirement_document_citations"):
        if op.get_bind().scalar(sa.text(f"SELECT count(*) FROM {table}")):
            raise RuntimeError("Refusing downgrade: source evidence exists; archive it explicitly")
    op.drop_table("requirement_document_citations")
    op.drop_table("source_anchors")
    op.drop_table("source_documents")
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "DROP FUNCTION protect_source_citation(); DROP FUNCTION protect_source_document()"
        )
