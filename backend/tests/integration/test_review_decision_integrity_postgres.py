"""Optional PostgreSQL checks for migration 20261107_0011.

Set REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL only to a disposable database whose
name contains "test". This module never runs migrations.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.models import AnalysisRun, Project, ReviewDecisionEvent, User, UserNeed
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    ReviewDecision,
    ReviewSubjectType,
    UserNeedStatus,
)
from tests.postgres_safety import assert_postgres_error, migration_head

TEST_DATABASE_ENV = "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL"
EXPECTED_REVISION = migration_head()


@pytest.fixture(scope="module")
def migrated_postgres_session():
    database_url = os.getenv(TEST_DATABASE_ENV)
    if not database_url:
        pytest.skip(f"Set {TEST_DATABASE_ENV} to run migrated PostgreSQL integrity checks")

    parsed = make_url(database_url)
    database_name = (parsed.database or "").lower()
    if database_name == "reqforge" or "test" not in database_name:
        pytest.fail("Refusing PostgreSQL integrity test: database name must be a dedicated test DB")

    from sqlalchemy import create_engine

    engine: Engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            actual_database = connection.scalar(text("SELECT current_database()"))
            if actual_database != parsed.database or actual_database.lower() == "reqforge":
                pytest.fail("PostgreSQL connection target did not match the dedicated test DB")
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
            if revision != EXPECTED_REVISION:
                pytest.skip(f"PostgreSQL test DB must already be at {EXPECTED_REVISION}")

        connection = engine.connect()
        outer_transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            outer_transaction.rollback()
            connection.close()
    finally:
        engine.dispose()


def _analysis_run(project_id, user_id, analysis_type: AnalysisType) -> AnalysisRun:
    return AnalysisRun(
        project_id=project_id,
        analysis_type=analysis_type,
        model="stub-test",
        idempotency_key=f"integrity-{uuid4()}",
        created_by_id=user_id,
        status=AnalysisStatus.COMPLETED,
        input_snapshot={},
        output_json={},
    )


def _assert_statement_rejected(
    session: Session,
    statement,
    *,
    sqlstate: str,
    constraint: str | None = None,
    message: str | None = None,
) -> None:
    with pytest.raises(DBAPIError) as raised:
        with session.begin_nested():
            session.execute(statement)
    assert_postgres_error(raised.value, sqlstate=sqlstate, constraint=constraint, message=message)


def test_postgres_rejects_event_mutation_and_provenance_deletion(migrated_postgres_session):
    session = migrated_postgres_session
    project = Project(name=f"Integrity {uuid4()}")
    reviewer = User(
        full_name="Integrity reviewer",
        email=f"integrity-{uuid4()}@example.test",
        password_hash="unused-test-hash",
    )
    session.add_all([project, reviewer])
    session.flush()

    generation = _analysis_run(project.id, reviewer.id, AnalysisType.FEEDBACK_ANALYSIS)
    validation = _analysis_run(project.id, reviewer.id, AnalysisType.REQUIREMENT_VALIDATION)
    session.add_all([generation, validation])
    session.flush()

    need = UserNeed(
        project_id=project.id,
        title="Need under audit",
        description="Evidence-backed test need",
        status=UserNeedStatus.CONFIRMED,
        confidence="0.8000",
        source_analysis_run_id=generation.id,
    )
    session.add(need)
    session.flush()
    event = ReviewDecisionEvent(
        project_id=project.id,
        subject_type=ReviewSubjectType.USER_NEED,
        subject_id=need.id,
        decision=ReviewDecision.CONFIRMED,
        previous_status="CANDIDATE",
        new_status="CONFIRMED",
        reviewer_id=reviewer.id,
        source_analysis_run_id=generation.id,
        validation_analysis_run_id=validation.id,
        validation_status_snapshot="CURRENT",
        ai_confidence_snapshot="0.8000",
        proposal_snapshot={"title": need.title, "confidence": "0.8000"},
    )
    session.add(event)
    session.flush()

    _assert_statement_rejected(
        session,
        update(ReviewDecisionEvent)
        .where(ReviewDecisionEvent.id == event.id)
        .values(review_note="tampered"),
        sqlstate="55000",
        message="review_decision_events is append-only",
    )
    _assert_statement_rejected(
        session,
        delete(ReviewDecisionEvent).where(ReviewDecisionEvent.id == event.id),
        sqlstate="55000",
        message="review_decision_events is append-only",
    )
    _assert_statement_rejected(
        session,
        delete(AnalysisRun).where(AnalysisRun.id == generation.id),
        sqlstate="23503",
        constraint="fk_review_decision_events_source_run",
    )
    _assert_statement_rejected(
        session,
        delete(AnalysisRun).where(AnalysisRun.id == validation.id),
        sqlstate="23503",
        constraint="fk_review_decision_validation_run",
    )
    _assert_statement_rejected(
        session,
        delete(UserNeed).where(UserNeed.id == need.id),
        sqlstate="23503",
        message="user need has review history and cannot be hard-deleted",
    )
    session.expire_all()
    unchanged = session.get(ReviewDecisionEvent, event.id)
    assert unchanged is not None
    assert str(unchanged.ai_confidence_snapshot) == "0.8000"
    assert unchanged.source_analysis_run_id == generation.id
    assert unchanged.validation_analysis_run_id == validation.id


def test_postgres_project_delete_cannot_cascade_review_history(migrated_postgres_session):
    session = migrated_postgres_session
    project = Project(name=f"Protected project {uuid4()}")
    session.add(project)
    session.flush()
    event = ReviewDecisionEvent(
        project_id=project.id,
        subject_type=ReviewSubjectType.REQUIREMENT,
        subject_id=uuid4(),
        decision=ReviewDecision.APPROVED,
        previous_status="NEEDS_REVIEW",
        new_status="APPROVED",
        reviewer_id=None,
        source_analysis_run_id=None,
        validation_analysis_run_id=None,
        validation_status_snapshot="NOT_RUN",
        ai_confidence_snapshot=None,
        proposal_snapshot={"title": "Standalone review snapshot"},
    )
    session.add(event)
    session.flush()

    _assert_statement_rejected(
        session,
        delete(Project).where(Project.id == project.id),
        sqlstate="23503",
        constraint="fk_review_decision_events_project",
    )
    session.expire_all()
    assert session.get(ReviewDecisionEvent, event.id) is not None


def test_postgres_user_delete_cannot_null_reviewer_snapshot(migrated_postgres_session):
    session = migrated_postgres_session
    project = Project(name=f"Reviewer retention {uuid4()}")
    reviewer = User(
        full_name="Retained reviewer",
        email=f"retained-{uuid4()}@example.test",
        password_hash="unused-test-hash",
    )
    session.add_all([project, reviewer])
    session.flush()
    event = ReviewDecisionEvent(
        project_id=project.id,
        subject_type=ReviewSubjectType.REQUIREMENT,
        subject_id=uuid4(),
        decision=ReviewDecision.REJECTED,
        previous_status="NEEDS_REVIEW",
        new_status="REJECTED",
        reviewer_id=reviewer.id,
        source_analysis_run_id=None,
        validation_analysis_run_id=None,
        validation_status_snapshot="NOT_RUN",
        ai_confidence_snapshot=None,
        proposal_snapshot={"title": "Retained reviewer snapshot"},
    )
    session.add(event)
    session.flush()

    _assert_statement_rejected(
        session,
        delete(User).where(User.id == reviewer.id),
        sqlstate="23503",
        constraint="fk_review_decision_events_reviewer",
    )
    session.expire_all()
    assert session.get(ReviewDecisionEvent, event.id).reviewer_id == reviewer.id
