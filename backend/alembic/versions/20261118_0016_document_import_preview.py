"""Immutable confirmed document origin and unique preview confirmation; no backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261118_0016"
down_revision = "20261117_0015"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("feedback_import_batches", sa.Column("preview_id", sa.Uuid(), nullable=True))
    op.add_column(
        "feedback_import_batches",
        sa.Column(
            "source_snapshot",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_feedback_import_preview", "feedback_import_batches", ["preview_id"]
    )
    # Existing 0014 immutable-origin trigger includes all non-undo columns dynamically.


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT count(*) FROM feedback_import_batches "
            "WHERE preview_id IS NOT NULL OR source_snapshot IS NOT NULL"
        )
    ):
        raise RuntimeError("Refusing to destroy confirmed document provenance")
    op.drop_constraint("uq_feedback_import_preview", "feedback_import_batches", type_="unique")
    op.drop_column("feedback_import_batches", "source_snapshot")
    op.drop_column("feedback_import_batches", "preview_id")
