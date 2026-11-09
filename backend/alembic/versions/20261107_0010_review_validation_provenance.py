"""Snapshot validation provenance on human review decisions.

Revision ID: 20261107_0010
Revises: 20261017_0009
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261107_0010"
down_revision: str | None = "20261017_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "review_decision_events",
        sa.Column("validation_analysis_run_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "review_decision_events",
        sa.Column("validation_status_snapshot", sa.String(length=20), nullable=True),
    )
    op.create_foreign_key(
        "fk_review_decision_validation_run",
        "review_decision_events",
        "analysis_runs",
        ["validation_analysis_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_review_decision_validation_status",
        "review_decision_events",
        "validation_status_snapshot IS NULL OR "
        "validation_status_snapshot IN ('CURRENT', 'OUTDATED', 'NOT_RUN')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_review_decision_validation_status",
        "review_decision_events",
        type_="check",
    )
    op.drop_constraint(
        "fk_review_decision_validation_run",
        "review_decision_events",
        type_="foreignkey",
    )
    op.drop_column("review_decision_events", "validation_status_snapshot")
    op.drop_column("review_decision_events", "validation_analysis_run_id")
