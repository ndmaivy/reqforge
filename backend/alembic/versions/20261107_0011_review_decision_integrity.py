"""Protect review history, proposal subjects, and analysis provenance.

Revision ID: 20261107_0011
Revises: 20261107_0010
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261107_0011"
down_revision: str | None = "20261107_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Preserve reviewer and proposal provenance instead of allowing FK actions to mutate events.
    op.drop_constraint(
        "review_decision_events_project_id_fkey",
        "review_decision_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        "review_decision_events_reviewer_id_fkey",
        "review_decision_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        "review_decision_events_source_analysis_run_id_fkey",
        "review_decision_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_review_decision_validation_run",
        "review_decision_events",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_review_decision_events_project",
        "review_decision_events",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_review_decision_events_reviewer",
        "review_decision_events",
        "users",
        ["reviewer_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_review_decision_events_source_run",
        "review_decision_events",
        "analysis_runs",
        ["source_analysis_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_review_decision_validation_run",
        "review_decision_events",
        "analysis_runs",
        ["validation_analysis_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.execute(
        """
        CREATE FUNCTION reject_review_decision_event_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'review_decision_events is append-only'
                USING ERRCODE = '55000';
            RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_review_decision_events_append_only
        BEFORE UPDATE OR DELETE ON review_decision_events
        FOR EACH ROW EXECUTE FUNCTION reject_review_decision_event_mutation();
        """
    )
    op.execute(
        """
        CREATE FUNCTION prevent_reviewed_user_need_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM review_decision_events
                WHERE project_id = OLD.project_id
                  AND subject_type = 'USER_NEED'
                  AND subject_id = OLD.id
            ) THEN
                RAISE EXCEPTION 'user need has review history and cannot be hard-deleted'
                    USING ERRCODE = '23503';
            END IF;
            RETURN OLD;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_reviewed_user_need_delete
        BEFORE DELETE ON user_needs
        FOR EACH ROW EXECUTE FUNCTION prevent_reviewed_user_need_delete();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_reviewed_user_need_delete ON user_needs")
    op.execute("DROP FUNCTION IF EXISTS prevent_reviewed_user_need_delete()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_review_decision_events_append_only "
        "ON review_decision_events"
    )
    op.execute("DROP FUNCTION IF EXISTS reject_review_decision_event_mutation()")

    op.drop_constraint(
        "fk_review_decision_events_project", "review_decision_events", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_review_decision_events_reviewer", "review_decision_events", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_review_decision_events_source_run", "review_decision_events", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_review_decision_validation_run", "review_decision_events", type_="foreignkey"
    )
    op.create_foreign_key(
        None,
        "review_decision_events",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        None,
        "review_decision_events",
        "users",
        ["reviewer_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        None,
        "review_decision_events",
        "analysis_runs",
        ["source_analysis_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_review_decision_validation_run",
        "review_decision_events",
        "analysis_runs",
        ["validation_analysis_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
