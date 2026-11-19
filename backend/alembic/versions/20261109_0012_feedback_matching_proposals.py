"""Persist quantitative matching proposals and one-time BA resolutions; no backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261109_0012"
down_revision = "20261107_0011"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON(none_as_null=True).with_variant(
        postgresql.JSONB(none_as_null=True), "postgresql"
    )
    op.create_table(
        "feedback_matching_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "analysis_run_id",
            sa.Uuid(),
            sa.ForeignKey("analysis_runs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "feedback_id",
            sa.Uuid(),
            sa.ForeignKey("feedback.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("signal_index", sa.Integer(), nullable=False),
        sa.Column("llm_proposed_need_id", sa.Uuid()),
        sa.Column("proposed_need_id", sa.Uuid()),
        sa.Column("match_decision", sa.String(20), nullable=False),
        sa.Column("matching_score", sa.Numeric(8, 7)),
        sa.Column("reason", sa.String(100), nullable=False),
        sa.Column("matching_snapshot", json_type, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("resolution", sa.String(20)),
        sa.Column("final_need_id", sa.Uuid()),
        sa.Column("reviewed_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("review_note", sa.Text()),
        sa.Column("resolution_snapshot", json_type),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint(
            "analysis_run_id", "feedback_id", "signal_index", name="uq_matching_proposal_signal"
        ),
        sa.CheckConstraint("signal_index >= -1", name="ck_matching_signal_index"),
        sa.CheckConstraint(
            "match_decision IN ('MATCH', 'NEEDS_REVIEW', 'NO_MATCH')", name="ck_matching_decision"
        ),
        sa.CheckConstraint(
            "matching_score IS NULL OR (matching_score >= 0 AND matching_score <= 1)",
            name="ck_matching_score",
        ),
        sa.CheckConstraint(
            "(status = 'PENDING_REVIEW' AND resolution IS NULL AND final_need_id IS NULL "
            "AND resolved_at IS NULL AND reviewed_by_id IS NULL "
            "AND resolution_snapshot IS NULL) OR "
            "(status = 'APPLIED' AND resolution IN ('LINK_EXISTING', 'CREATE_NEW') "
            "AND final_need_id IS NOT NULL AND resolved_at IS NOT NULL "
            "AND resolution_snapshot IS NOT NULL) OR "
            "(status = 'NO_NEED' AND resolution = 'NO_NEED' AND final_need_id IS NULL "
            "AND resolved_at IS NOT NULL AND resolution_snapshot IS NOT NULL)",
            name="ck_matching_resolution",
        ),
    )
    op.create_index(
        "ix_matching_proposals_queue",
        "feedback_matching_proposals",
        ["project_id", "status", "created_at", "id"],
    )
    op.create_index(
        "ix_matching_proposals_feedback", "feedback_matching_proposals", ["feedback_id"]
    )
    op.create_index("ix_matching_proposals_run", "feedback_matching_proposals", ["analysis_run_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION protect_matching_proposal() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Matching proposal history cannot be deleted';
              END IF;
              IF (to_jsonb(NEW) - ARRAY['status','resolution','final_need_id','reviewed_by_id',
                  'resolved_at','review_note','resolution_snapshot']) IS DISTINCT FROM
                 (to_jsonb(OLD) - ARRAY['status','resolution','final_need_id','reviewed_by_id',
                  'resolved_at','review_note','resolution_snapshot']) THEN
                RAISE EXCEPTION 'Matching proposal evidence is immutable';
              END IF;
              IF OLD.status <> 'PENDING_REVIEW' OR NEW.status = 'PENDING_REVIEW'
                 OR NEW.reviewed_by_id IS NULL THEN
                RAISE EXCEPTION 'Matching proposal requires a single human resolution';
              END IF;
              RETURN NEW;
            END $$;
            CREATE TRIGGER trg_matching_proposal_immutable BEFORE UPDATE OR DELETE
              ON feedback_matching_proposals FOR EACH ROW
              EXECUTE FUNCTION protect_matching_proposal();
        """)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER trg_matching_proposal_immutable ON feedback_matching_proposals")
        op.execute("DROP FUNCTION protect_matching_proposal()")
    op.drop_table("feedback_matching_proposals")
