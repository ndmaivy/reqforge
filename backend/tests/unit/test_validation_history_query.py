from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.db.models.enums import AnalysisType
from app.modules.analysis.repository import AnalysisRunRepository


def test_postgres_query_scopes_subject_or_nullable_legacy_before_page_and_count():
    session = Mock()
    session.scalars.return_value = []
    session.scalar.return_value = 0
    project, requirement = uuid4(), uuid4()
    rows, total = AnalysisRunRepository(session).list(project, 2, 10, None, None, requirement)
    assert rows == [] and total == 0
    statements = [session.scalars.call_args.args[0], session.scalar.call_args.args[0]]
    for statement in statements:
        sql = str(statement.compile(dialect=postgresql.dialect()))
        assert "analysis_runs.project_id =" in sql
        assert "analysis_runs.analysis_type =" in sql
        assert "subject_requirement_id IS NULL" in sql
        assert "input_snapshot ->>" in sql
        values = statement.compile(dialect=postgresql.dialect()).params.values()
        assert project in values and requirement in values
        assert AnalysisType.REQUIREMENT_VALIDATION in values
    listing = str(statements[0].compile(dialect=postgresql.dialect()))
    assert "created_at DESC, analysis_runs.id DESC" in listing
    assert "LIMIT" in listing and "OFFSET" in listing
