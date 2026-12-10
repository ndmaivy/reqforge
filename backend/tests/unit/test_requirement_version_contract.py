from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.core.exceptions import InvalidStateTransition
from app.db.models import AnalysisRun, Requirement
from app.db.models.enums import AnalysisType
from app.modules.requirements.versions import append_version, read_statement


def test_migration_graph_and_postgres_sql_without_connecting():
    root = Path(__file__).parents[2]
    config = Config()
    config.set_main_option("script_location", str(root / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_heads() == ["20261208_0019"]
    assert scripts.get_revision("20261208_0019").down_revision == "20261130_0018"
    assert scripts.get_revision("20261130_0018").down_revision == "20261123_0017"
    assert scripts.get_revision("20261123_0017").down_revision == "20261118_0016"
    assert scripts.get_revision("20261118_0016").down_revision == "20261117_0015"
    assert scripts.get_revision("20261117_0015").down_revision == "20261116_0014"
    assert scripts.get_revision("20261116_0014").down_revision == "20261110_0013"
    assert scripts.get_revision("20261110_0013").down_revision == "20261109_0012"
    spec = spec_from_file_location(
        "version_migration", root / "alembic/versions/20261110_0013_requirement_versions.py"
    )
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    buffer = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        migration.upgrade()
    sql = buffer.getvalue()
    assert "CREATE TABLE requirement_versions" in sql and "JSONB" in sql
    assert "CREATE TRIGGER trg_requirement_versions_immutable" in sql
    assert "FOREIGN KEY(requirement_id, project_id)" in sql
    assert "UNIQUE (requirement_id, version_number)" in sql
    assert "INSERT INTO" not in sql and "TRUNCATE" not in sql
    with pytest.raises(RuntimeError, match="nonempty"):
        with Operations.context(context):
            # A nonempty mock result must refuse destructive downgrade.
            from unittest.mock import patch

            with patch.object(
                migration.op, "get_bind", return_value=SimpleNamespace(scalar=lambda _: 1)
            ):
                migration.downgrade()


def test_capture_query_reads_live_and_head_in_one_statement_without_row_lock():
    statement = read_statement(select(Requirement).where(Requirement.id == uuid4()))
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "LEFT OUTER JOIN requirement_versions" in sql
    assert "ORDER BY requirement_versions.version_number DESC" in sql
    assert "FOR UPDATE" not in sql
    assert statement.get_execution_options()["populate_existing"]


@pytest.mark.parametrize("missing", [False, True])
def test_change_provenance_cannot_point_to_other_project_or_validation(missing):
    session = Mock()
    session.scalar.return_value = None
    run_id = uuid4()
    project = uuid4()
    requirement = SimpleNamespace(
        id=uuid4(),
        project_id=project,
        title="Title",
        description="Description",
        type=SimpleNamespace(value="FUNCTIONAL"),
        source_type=SimpleNamespace(value="MANUAL"),
        source_reference=None,
        additional_context=None,
        generated_by=SimpleNamespace(value="AI"),
        confidence=None,
        source_analysis_run_id=run_id,
    )
    session.get.return_value = (
        None
        if missing
        else AnalysisRun(
            id=run_id, project_id=project, analysis_type=AnalysisType.REQUIREMENT_VALIDATION
        )
    )
    with pytest.raises(InvalidStateTransition):
        append_version(session, requirement, "AI_GENERATION", run_id=run_id, need_ids=[])
    session.add.assert_not_called()


def test_ai_creation_never_invents_missing_generation_provenance():
    session = Mock()
    with pytest.raises(InvalidStateTransition, match="Generation run"):
        append_version(session, Mock(), "AI_GENERATION")
    session.add.assert_not_called()


def test_remaining_gaps_migration_is_nullable_additive_and_refuses_lossy_downgrade():
    root = Path(__file__).parents[2]
    spec = spec_from_file_location(
        "remaining_migration", root / "alembic/versions/20261123_0017_remaining_gaps.py"
    )
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "20261118_0016"
    buffer = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        migration.upgrade()
    sql = buffer.getvalue()
    assert "ADD COLUMN source_metadata JSONB" in sql
    assert "ADD COLUMN evaluation_snapshot JSONB" in sql
    assert "ix_finding_equivalence" in sql
    assert "NOT NULL" not in sql and "UPDATE " not in sql and "INSERT INTO" not in sql
    assert "DROP " not in sql and "TRUNCATE" not in sql
    from unittest.mock import patch

    for results in ([1], [0, 1]):
        with (
            Operations.context(context),
            patch.object(
                migration.op,
                "get_bind",
                return_value=SimpleNamespace(scalar=Mock(side_effect=results)),
            ),
        ):
            with pytest.raises(RuntimeError, match="would be lost"):
                migration.downgrade()
