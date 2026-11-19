from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql

from app.core.exceptions import ImportUndoBlocked
from app.db.models.enums import AnalysisType
from app.modules.feedback.import_batches import (
    ImportBatchService,
    contains_feedback,
    has_evidence_manifest,
)


def test_batch_migration_offline_postgresql_ddl_is_additive_and_history_protected():
    path = Path(__file__).parents[2] / "alembic/versions/20261116_0014_feedback_import_batches.py"
    spec = spec_from_file_location("batch_migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "20261116_0014" and module.down_revision == "20261110_0013"
    buffer = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        module.upgrade()
    sql = buffer.getvalue()
    for fragment in (
        "CREATE TABLE feedback_import_batches", "feedback_ids JSONB NOT NULL",
        "ADD COLUMN import_batch_id UUID", "fk_feedback_import_batch_project",
        "ON DELETE RESTRICT", "ck_feedback_import_batch_state", "ck_feedback_import_batch_count",
        "CREATE TRIGGER trg_feedback_import_batch_history BEFORE UPDATE OR DELETE",
        "ix_feedback_import_batches_project_time", "ix_feedback_import_batch_id",
        "ERRCODE='55000'",
    ):
        assert fragment in sql
    assert "INSERT INTO" not in sql and "UPDATE feedback SET" not in sql
    assert "DROP " not in sql and "TRUNCATE" not in sql


def test_undo_project_gate_is_full_row_lock_and_nowait():
    session = Mock()
    session.scalar.side_effect = [uuid4(), SimpleNamespace(status="UNDONE")]
    service = ImportBatchService(session)
    service.projects = Mock()
    with pytest.raises(ImportUndoBlocked):
        service.undo(uuid4(), uuid4(), uuid4())
    statement = session.scalar.call_args_list[0].args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE NOWAIT" in sql and "NO KEY UPDATE" not in sql
    session.rollback.assert_called_once()


@pytest.mark.parametrize("shape", ["text", "compact", "dict", "nested", "unrelated"])
def test_legacy_snapshot_reference_scan_accepts_uuid_formats_without_substring_false_match(shape):
    identifier = uuid4()
    value = {
        "text": f"Source feedback: {str(identifier).upper()}",
        "compact": identifier.hex,
        "dict": {identifier.hex: "evidence"},
        "nested": {"history": [{"source": str(identifier)}]},
        "unrelated": "a" + identifier.hex + "b",
    }[shape]
    assert contains_feedback(value, {str(identifier)}) is (shape != "unrelated")


@pytest.mark.parametrize("kind,snapshot,expected", [
    (AnalysisType.FEEDBACK_ANALYSIS, {"feedback_ids": []}, True),
    (AnalysisType.REQUIREMENT_VALIDATION, {"context": {"feedback": []}}, True),
    (AnalysisType.REQUIREMENT_GENERATION, {"context": {"needs": [{"feedback": []}]}}, True),
    (AnalysisType.REQUIREMENT_VALIDATION, {"context": {}}, False),
    (AnalysisType.REQUIREMENT_GENERATION, {"context": {"needs": [{}]}}, False),
    (AnalysisType.REQUIREMENT_GENERATION, {"context": {"needs": []}}, True),
    (AnalysisType.REQUIREMENT_VALIDATION, {}, False),
    (AnalysisType.FEEDBACK_ANALYSIS, None, False),
])
def test_unknown_legacy_input_cannot_be_treated_as_an_empty_evidence_set(kind, snapshot, expected):
    run = SimpleNamespace(analysis_type=kind, input_snapshot=snapshot)
    assert has_evidence_manifest(run) is expected
