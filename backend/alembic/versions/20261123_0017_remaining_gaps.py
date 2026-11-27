"""Finding dismiss traceability and structured source metadata; no legacy backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261123_0017"
down_revision = "20261118_0016"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON(none_as_null=True).with_variant(
        postgresql.JSONB(none_as_null=True), "postgresql"
    )
    op.add_column("feedback", sa.Column("source_metadata", json_type, nullable=True))
    op.add_column("consistency_findings", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.add_column(
        "consistency_findings", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "consistency_findings", sa.Column("evaluation_fingerprint", sa.String(64), nullable=True)
    )
    op.add_column(
        "consistency_findings", sa.Column("evaluation_snapshot", json_type, nullable=True)
    )
    op.create_index(
        "ix_finding_equivalence", "consistency_findings", ["project_id", "evaluation_fingerprint"]
    )


def downgrade():
    bind = op.get_bind()
    if bind.scalar(
        sa.text("SELECT count(*) FROM feedback WHERE source_metadata IS NOT NULL")
    ) or bind.scalar(
        sa.text(
            "SELECT count(*) FROM consistency_findings WHERE resolution_note IS NOT NULL "
            "OR resolved_at IS NOT NULL OR evaluation_snapshot IS NOT NULL "
            "OR evaluation_fingerprint IS NOT NULL"
        )
    ):
        raise RuntimeError("Refusing downgrade: source metadata or finding history would be lost")
    op.drop_index("ix_finding_equivalence", table_name="consistency_findings")
    for column in (
        "evaluation_snapshot",
        "evaluation_fingerprint",
        "resolved_at",
        "resolution_note",
    ):
        op.drop_column("consistency_findings", column)
    op.drop_column("feedback", "source_metadata")
