"""Optional hybrid contradiction observations; no existing history is rewritten."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261130_0018"
down_revision = "20261123_0017"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "feedback_detection_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("snapshot", json_type, nullable=False),
        sa.Column("results", json_type, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "project_id", "created_by_id", "idempotency_key", name="uq_detection_key"
        ),
        sa.CheckConstraint(
            "status IN ('RUNNING','COMPLETED','FAILED')", name="ck_detection_status"
        ),
    )
    op.create_index(
        "ix_detection_project", "feedback_detection_runs", ["project_id", "created_at", "id"]
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM feedback_detection_runs")):
        raise RuntimeError("Refusing downgrade: detection observations are nonempty")
    op.drop_table("feedback_detection_runs")
