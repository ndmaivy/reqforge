"""Immutable Requirement content versions; no legacy backfill."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261110_0013"
down_revision = "20261109_0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_requirements_id_project", "requirements", ["id", "project_id"])
    op.create_table(
        "requirement_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("snapshot_schema_version", sa.String(length=60), nullable=False),
        sa.Column(
            "content_snapshot",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("validation_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("validation_fingerprint_version", sa.String(length=60), nullable=False),
        sa.Column("change_kind", sa.String(length=30), nullable=False),
        sa.Column("actor_type", sa.String(length=10), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("initiated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("change_analysis_run_id", sa.Uuid(), nullable=True),
        sa.Column("proposal_source_analysis_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "changed_fields",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("change_note", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(actor_type = 'HUMAN' AND actor_user_id IS NOT NULL "
            "AND change_kind IN ('MANUAL_CREATE','HUMAN_EDIT')) OR "
            "(actor_type = 'AI' AND actor_user_id IS NULL AND change_kind = 'AI_GENERATION') OR "
            "(actor_type = 'SYSTEM' AND actor_user_id IS NULL AND change_kind = 'LEGACY_CAPTURE')",
            name="ck_requirement_version_actor",
        ),
        sa.CheckConstraint(
            "change_kind IN ('MANUAL_CREATE','AI_GENERATION','HUMAN_EDIT','LEGACY_CAPTURE')",
            name="ck_requirement_version_kind",
        ),
        sa.CheckConstraint(
            "length(content_hash) = 64 AND length(validation_fingerprint) = 64",
            name="ck_requirement_version_hashes",
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_requirement_version_number"),
        sa.CheckConstraint(
            "change_kind <> 'AI_GENERATION' OR change_analysis_run_id IS NOT NULL",
            name="ck_requirement_version_ai_run",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["change_analysis_run_id"], ["analysis_runs.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["initiated_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["proposal_source_analysis_run_id"], ["analysis_runs.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            ["requirements.id", "requirements.project_id"],
            name="fk_requirement_version_subject",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "requirement_id", "version_number", name="uq_requirement_version_number"
        ),
    )

    op.create_index("ix_requirement_versions_project", "requirement_versions", ["project_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
            ALTER TABLE requirement_versions ADD CONSTRAINT ck_requirement_version_json
            CHECK (jsonb_typeof(content_snapshot) = 'object'
                   AND jsonb_typeof(changed_fields) = 'array');
            CREATE FUNCTION reject_requirement_version_mutation() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
                RAISE EXCEPTION 'Requirement versions are immutable' USING ERRCODE = '55000';
            END $$;
            CREATE TRIGGER trg_requirement_versions_immutable BEFORE UPDATE OR DELETE
            ON requirement_versions FOR EACH ROW
            EXECUTE FUNCTION reject_requirement_version_mutation();
        """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM requirement_versions")):
        raise RuntimeError("Refusing to destroy nonempty Requirement version history")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER trg_requirement_versions_immutable ON requirement_versions")
        op.execute("DROP FUNCTION reject_requirement_version_mutation()")
    op.drop_table("requirement_versions")
    op.drop_constraint("uq_requirements_id_project", "requirements", type_="unique")
