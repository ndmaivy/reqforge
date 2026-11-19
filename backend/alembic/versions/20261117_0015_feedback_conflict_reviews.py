"""CON-02 Option A: preserved conflict review and explicit exclusions; no backfill."""

from alembic import op

revision = "20261117_0015"
down_revision = "20261116_0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_feedback_id_project", "feedback", ["id", "project_id"])
    op.execute("""CREATE TABLE feedback_conflict_cases (
	id UUID NOT NULL,
	project_id UUID NOT NULL,
	feedback_a_id UUID NOT NULL,
	feedback_b_id UUID NOT NULL,
	revision INTEGER DEFAULT '0' NOT NULL,
	status VARCHAR(30) DEFAULT 'UNREVIEWED' NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(feedback_a_id, project_id) REFERENCES feedback (id, project_id) ON DELETE RESTRICT,
	FOREIGN KEY(feedback_b_id, project_id) REFERENCES feedback (id, project_id) ON DELETE RESTRICT,
	CONSTRAINT uq_conflict_pair UNIQUE (project_id, feedback_a_id, feedback_b_id),
	CONSTRAINT uq_conflict_case_project UNIQUE (id, project_id),
	CONSTRAINT ck_conflict_canonical_pair CHECK (feedback_a_id < feedback_b_id),
	CONSTRAINT ck_conflict_revision CHECK (revision >= 0),
        CONSTRAINT ck_conflict_status CHECK (status IN
    ('UNREVIEWED','CLARIFICATION_REQUIRED','RESOLVED')),
	FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE RESTRICT
)""")
    op.execute(
        'CREATE INDEX ix_conflict_project_time ON feedback_conflict_cases (project_id, '
        'created_at, id)'
    )
    op.execute("""CREATE TABLE feedback_conflict_review_events (
	id UUID NOT NULL,
	case_id UUID NOT NULL,
	project_id UUID NOT NULL,
	sequence INTEGER NOT NULL,
	resolution VARCHAR(30) NOT NULL,
	reviewer_id UUID NOT NULL,
	decided_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	kept_feedback_id UUID,
	excluded_feedback_id UUID,
	review_note TEXT,
	snapshot JSONB NOT NULL,
	PRIMARY KEY (id),
        FOREIGN KEY(case_id, project_id) REFERENCES feedback_conflict_cases (id, project_id) ON
    DELETE RESTRICT,
        FOREIGN KEY(excluded_feedback_id, project_id) REFERENCES feedback (id, project_id) ON
    DELETE RESTRICT,
    FOREIGN KEY(kept_feedback_id, project_id) REFERENCES feedback (id, project_id)
        ON DELETE RESTRICT,
	CONSTRAINT uq_conflict_event_sequence UNIQUE (case_id, sequence),
	CONSTRAINT uq_conflict_event_exclusion UNIQUE (id, project_id, excluded_feedback_id),
	CONSTRAINT ck_conflict_event_sequence CHECK (sequence > 0),
        CONSTRAINT ck_conflict_resolution CHECK (resolution IN
    ('KEEP_A_EXCLUDE_B','KEEP_B_EXCLUDE_A','NEEDS_CLARIFICATION')),
        CONSTRAINT ck_conflict_exclusion_note CHECK ((resolution = 'NEEDS_CLARIFICATION' AND
    excluded_feedback_id IS NULL AND kept_feedback_id IS NULL) OR (resolution <>
    'NEEDS_CLARIFICATION' AND excluded_feedback_id IS NOT NULL AND kept_feedback_id IS NOT NULL
    AND excluded_feedback_id <> kept_feedback_id AND review_note IS NOT NULL AND
    length(trim(review_note)) > 0)),
	FOREIGN KEY(reviewer_id) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute(
        'CREATE INDEX ix_conflict_event_case ON feedback_conflict_review_events (project_id, '
        'case_id, sequence)'
    )
    op.execute("""CREATE TABLE feedback_exclusions (
	feedback_id UUID NOT NULL,
	project_id UUID NOT NULL,
	event_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (feedback_id),
	FOREIGN KEY(feedback_id, project_id) REFERENCES feedback (id, project_id) ON DELETE RESTRICT,
        FOREIGN KEY(event_id, project_id, feedback_id) REFERENCES
    feedback_conflict_review_events (id, project_id, excluded_feedback_id) ON DELETE RESTRICT
)""")
    op.execute("CREATE INDEX ix_feedback_exclusion_project ON feedback_exclusions (project_id)")
    op.execute("""
        CREATE FUNCTION validate_conflict_decision_pair() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE a uuid; b uuid;
        BEGIN
            SELECT feedback_a_id, feedback_b_id INTO a,b FROM feedback_conflict_cases
                WHERE id=NEW.case_id AND project_id=NEW.project_id;
            IF (NEW.resolution='KEEP_A_EXCLUDE_B' AND
                (NEW.kept_feedback_id IS DISTINCT FROM a OR
                 NEW.excluded_feedback_id IS DISTINCT FROM b)) OR
               (NEW.resolution='KEEP_B_EXCLUDE_A' AND
                (NEW.kept_feedback_id IS DISTINCT FROM b OR
                 NEW.excluded_feedback_id IS DISTINCT FROM a)) THEN
                RAISE EXCEPTION 'Decision must match canonical feedback pair' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER trg_conflict_decision_pair BEFORE INSERT
            ON feedback_conflict_review_events FOR EACH ROW
            EXECUTE FUNCTION validate_conflict_decision_pair();
        CREATE FUNCTION protect_conflict_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Feedback conflict history is append-only' USING ERRCODE='55000';
        END $$;
        CREATE TRIGGER trg_conflict_review_immutable BEFORE UPDATE OR DELETE
            ON feedback_conflict_review_events FOR EACH ROW EXECUTE FUNCTION
    protect_conflict_history();
        CREATE TRIGGER trg_feedback_exclusion_immutable BEFORE UPDATE OR DELETE
            ON feedback_exclusions FOR EACH ROW EXECUTE FUNCTION protect_conflict_history();
    """)


def downgrade():
    import sqlalchemy as sa

    bind = op.get_bind()
    for name in (
        "feedback_conflict_cases",
        "feedback_conflict_review_events",
        "feedback_exclusions",
    ):
        if bind.scalar(sa.text(f"SELECT count(*) FROM {name}")):
            raise RuntimeError("Refusing to destroy nonempty conflict review history")
    op.execute("DROP TRIGGER trg_feedback_exclusion_immutable ON feedback_exclusions")
    op.execute("DROP TRIGGER trg_conflict_review_immutable ON feedback_conflict_review_events")
    op.execute("DROP FUNCTION protect_conflict_history()")
    op.execute("DROP TRIGGER trg_conflict_decision_pair ON feedback_conflict_review_events")
    op.execute("DROP FUNCTION validate_conflict_decision_pair()")
    op.drop_table("feedback_exclusions")
    op.drop_table("feedback_conflict_review_events")
    op.drop_table("feedback_conflict_cases")
    op.drop_constraint("uq_feedback_id_project", "feedback", type_="unique")
