from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.db.models.enums import AnalysisStatus, AnalysisType, RequirementType
from app.modules.requirements.repository import RequirementRepository
from app.modules.requirements.validation_snapshot import (
    FINGERPRINT_VERSION,
    content_fingerprint,
    validation_is_current,
)


def _inputs():
    requirement = SimpleNamespace(
        id=uuid4(),
        project_id=uuid4(),
        title="Nhắc uống thuốc",
        description="Hệ thống phải hiển thị lịch nhắc uống thuốc của người dùng.",
        type=RequirementType.FUNCTIONAL,
    )
    content = {
        "id": str(requirement.id),
        "title": requirement.title,
        "description": requirement.description,
        "type": requirement.type.value,
        "status": "NEEDS_REVIEW",
    }
    run = SimpleNamespace(
        project_id=requirement.project_id,
        status=AnalysisStatus.COMPLETED,
        analysis_type=AnalysisType.REQUIREMENT_VALIDATION,
        completed_at=datetime.now(UTC),
        started_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
        input_snapshot={"requirement_id": str(requirement.id), "context": {"requirement": content}},
    )
    return requirement, run


@pytest.mark.parametrize("field", ["title", "description", "type"])
def test_content_change_invalidates_validation(field):
    requirement, run = _inputs()
    assert validation_is_current(requirement, run)
    setattr(requirement, field, RequirementType.USABILITY if field == "type" else "Changed")
    assert not validation_is_current(requirement, run)


def test_fingerprint_is_exact_deterministic_and_ignores_review_metadata():
    requirement, run = _inputs()
    content = run.input_snapshot["context"]["requirement"]
    original = content_fingerprint(content)
    assert original == content_fingerprint(dict(reversed(list(content.items()))))
    run.input_snapshot["requirement_content_fingerprint"] = {
        "version": FINGERPRINT_VERSION,
        "sha256": original,
    }
    requirement.updated_at = datetime.now(UTC) + timedelta(days=1)
    requirement.status = "APPROVED"
    requirement.reviewed_by_id = uuid4()
    assert validation_is_current(requirement, run)
    content["description"] += " "
    assert content_fingerprint(content) != original
    assert not validation_is_current(requirement, run)


@pytest.mark.parametrize(
    "snapshot",
    [
        None,
        {},
        [],
        {"context": None},
        {"requirement_id": "unknown", "context": {"requirement": {}}},
    ],
)
def test_incomplete_legacy_snapshot_fails_closed(snapshot):
    requirement, run = _inputs()
    run.input_snapshot = snapshot
    assert not validation_is_current(requirement, run)


@pytest.mark.parametrize("fingerprint", [{}, {"version": "unknown", "sha256": "bad"}])
def test_bad_fingerprint_is_not_treated_as_legacy(fingerprint):
    requirement, run = _inputs()
    run.input_snapshot["requirement_content_fingerprint"] = fingerprint
    assert not validation_is_current(requirement, run)


def test_complete_legacy_context_can_be_verified_without_rewriting_it():
    requirement, run = _inputs()
    assert validation_is_current(requirement, run)
    assert "requirement_content_fingerprint" not in run.input_snapshot
    assert not validation_is_current(requirement, None)
    run.status = AnalysisStatus.FAILED
    assert not validation_is_current(requirement, run)


def test_reopen_requires_a_new_validation_capture():
    requirement, run = _inputs()
    reopened = datetime.now(UTC)
    assert not validation_is_current(requirement, run, reopened)
    run.input_snapshot["validation_context_captured_at"] = (
        reopened + timedelta(seconds=1)
    ).isoformat()
    assert validation_is_current(requirement, run, reopened)
    run.input_snapshot["validation_context_captured_at"] = "invalid"
    assert not validation_is_current(requirement, run, reopened)


@pytest.mark.parametrize("publication", [False, True])
def test_requirement_lock_compiles_for_postgres_and_refreshes_cached_state(publication):
    session = Mock()
    if publication:
        RequirementRepository(session).lock_validation_publication(uuid4())
    else:
        session.execute.return_value.first.return_value = None
        RequirementRepository(session).get(uuid4(), with_traceability=True, for_update=True)
    statement = session.scalar.call_args.args[0]
    assert "FOR UPDATE" in str(statement.compile(dialect=postgresql.dialect()))
    if not publication:
        assert statement.get_execution_options()["populate_existing"] is True
