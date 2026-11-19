"""Track feedback import origins and atomic, fail-closed undo. No legacy backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261116_0014"
down_revision = "20261110_0013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "feedback_import_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column(
            "imported_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("imported_count", sa.Integer(), nullable=False),
        sa.Column(
            "feedback_ids", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("status", sa.String(10), server_default="ACTIVE", nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
        sa.Column("undone_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.UniqueConstraint("id", "project_id", name="uq_feedback_import_batch_project"),
        sa.CheckConstraint("imported_count > 0", name="ck_feedback_import_batch_count"),
        sa.CheckConstraint(
            "(status = 'ACTIVE' AND undone_at IS NULL AND undone_by_id IS NULL) OR "
            "(status = 'UNDONE' AND undone_at IS NOT NULL AND undone_by_id IS NOT NULL)",
            name="ck_feedback_import_batch_state",
        ),
    )
    op.create_index(
        "ix_feedback_import_batches_project_time",
        "feedback_import_batches",
        ["project_id", "created_at", "id"],
    )
    op.add_column("feedback", sa.Column("import_batch_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_feedback_import_batch_project",
        "feedback",
        "feedback_import_batches",
        ["import_batch_id", "project_id"],
        ["id", "project_id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_feedback_import_batch_id", "feedback", ["import_batch_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION protect_feedback_import_batch() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'Import batch history cannot be deleted' USING ERRCODE='55000';
                END IF;
                IF (to_jsonb(NEW) - ARRAY['status','undone_at','undone_by_id']) IS DISTINCT FROM
                   (to_jsonb(OLD) - ARRAY['status','undone_at','undone_by_id']) OR
                   OLD.status <> 'ACTIVE' OR NEW.status <> 'UNDONE' THEN
                    RAISE EXCEPTION 'Import batch origin is immutable; undo once only'
                        USING ERRCODE='55000';
                END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER trg_feedback_import_batch_history BEFORE UPDATE OR DELETE
                ON feedback_import_batches FOR EACH ROW
                EXECUTE FUNCTION protect_feedback_import_batch();
        """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM feedback_import_batches")):
        raise RuntimeError("Refusing to destroy nonempty import batch history")
    op.drop_index("ix_feedback_import_batch_id", table_name="feedback")
    op.drop_constraint("fk_feedback_import_batch_project", "feedback", type_="foreignkey")
    op.drop_column("feedback", "import_batch_id")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER trg_feedback_import_batch_history ON feedback_import_batches")
        op.execute("DROP FUNCTION protect_feedback_import_batch()")
    op.drop_table("feedback_import_batches")
