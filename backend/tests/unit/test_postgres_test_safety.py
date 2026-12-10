from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, inspect
from sqlalchemy.dialects import postgresql

from tests import conftest
from tests.postgres_safety import (
    CLEANUP_CONFIRMATION,
    CLEANUP_ENV,
    UnsafeTestDatabase,
    assert_postgres_error,
    authorize_cleanup_target,
    cleanup_disposable_api_database,
    migration_head,
)

SAFE_URL = "postgresql+psycopg://test_runner@127.0.0.1:55432/reqforge_gap5b_api_test"


@pytest.mark.parametrize("port", [5432, 55445, 55450, 55451])
def test_pre_e2e_target_rejects_other_ports(port):
    with pytest.raises(UnsafeTestDatabase, match="pinned"):
        authorize_cleanup_target(
            f"postgresql+psycopg://pre_e2e_test@127.0.0.1:{port}/reqforge_pre_e2e_api_test",
            CLEANUP_CONFIRMATION,
        )


def test_pre_e2e_target_requires_exact_role_and_host():
    for host, role in [("localhost", "pre_e2e_test"), ("127.0.0.1", "other")]:
        with pytest.raises(UnsafeTestDatabase, match="pinned"):
            authorize_cleanup_target(
                f"postgresql+psycopg://{role}@{host}:55452/reqforge_pre_e2e_api_test",
                CLEANUP_CONFIRMATION,
            )
    assert (
        authorize_cleanup_target(
            "postgresql+psycopg://pre_e2e_test@127.0.0.1:55452/reqforge_pre_e2e_api_test",
            CLEANUP_CONFIRMATION,
        )
        == "reqforge_pre_e2e_api_test"
    )


@pytest.mark.parametrize("port", [5432, 55445, 55450])
def test_hybrid_disposable_name_cannot_authorize_protected_ports(port):
    with pytest.raises(UnsafeTestDatabase, match="pinned"):
        authorize_cleanup_target(
            f"postgresql+psycopg://hybrid_con_test@127.0.0.1:{port}/reqforge_hybrid_con_api_test",
            CLEANUP_CONFIRMATION,
        )


def _metadata():
    metadata = MetaData()
    Table("analysis_runs", metadata, Column("id", Integer, primary_key=True))
    return metadata


def _connection(database="reqforge_gap5b_api_test", schema="public", revisions=None):
    connection = MagicMock()
    connection.execute.return_value.one.return_value = (database, schema)
    connection.scalars.return_value = revisions if revisions is not None else ["20261107_0011"]
    connection.dialect = postgresql.dialect()
    return connection


def _inspector(tables=None, columns=None):
    inspector = MagicMock()
    inspector.get_table_names.return_value = (
        tables if tables is not None else ["analysis_runs", "alembic_version"]
    )
    inspector.get_columns.return_value = columns if columns is not None else [{"name": "id"}]
    return inspector


def _cleanup(connection, confirmation=CLEANUP_CONFIRMATION):
    cleanup_disposable_api_database(
        connection,
        database_url=SAFE_URL,
        confirmation=confirmation,
        expected_revision="20261107_0011",
        metadata=_metadata(),
    )


def _truncate_statements(connection):
    return [
        str(call.args[0])
        for call in connection.execute.call_args_list
        if str(call.args[0]).startswith("TRUNCATE")
    ]


@pytest.mark.parametrize(
    "database",
    [
        "reqforge",
        "reqforge_gap5a_test",
        "reqforge_gap5b_manual_test",
        "arbitrary_test",
        "reqforge_gap2_gap6_manual_test",
        "reqforge_imp01_manual_test",
        "reqforge_imp_con_manual_test",
        "reqforge_imp_con_file_manual_test",
    ],
)
def test_fixture_rejects_unapproved_database_before_creating_engine(
    monkeypatch, tmp_path, database
):
    monkeypatch.setenv(
        "TEST_DATABASE_URL", f"postgresql+psycopg://test_runner@localhost/{database}"
    )
    monkeypatch.setenv(CLEANUP_ENV, CLEANUP_CONFIRMATION)
    with patch.object(conftest, "create_db_engine") as create_engine_mock:
        with pytest.raises(UnsafeTestDatabase, match="allowed disposable"):
            next(conftest.raw_client.__wrapped__(tmp_path))
    create_engine_mock.assert_not_called()


@pytest.mark.parametrize("confirmation", [None, "", "true", "1"])
def test_missing_explicit_opt_in_stops_before_database_reads(confirmation):
    connection = _connection()
    with pytest.raises(UnsafeTestDatabase, match="explicit confirmation"):
        _cleanup(connection, confirmation)
    connection.execute.assert_not_called()
    connection.scalars.assert_not_called()


@pytest.mark.parametrize("database", ["reqforge", "reqforge_api_test", "unlisted_test"])
def test_real_database_must_match_url_and_allowlist(database):
    connection = _connection(database=database)
    with pytest.raises(UnsafeTestDatabase, match="Connected database"):
        _cleanup(connection)
    assert not _truncate_statements(connection)


@pytest.mark.parametrize(
    "tables,columns,error",
    [
        ([], [{"name": "id"}], "missing tables"),
        (["alembic_version"], [{"name": "id"}], "missing tables"),
        (["analysis_runs"], [{"name": "id"}], "missing tables"),
        (["analysis_runs", "alembic_version"], [], "missing"),
        (["analysis_runs", "alembic_version", "manual_evidence"], [{"name": "id"}], "unexpected"),
    ],
)
def test_incomplete_or_unexpected_schema_is_never_cleaned(tables, columns, error):
    connection = _connection()
    with patch("tests.postgres_safety.inspect", return_value=_inspector(tables, columns)):
        with pytest.raises(UnsafeTestDatabase, match=error):
            _cleanup(connection)
    assert not _truncate_statements(connection)


@pytest.mark.parametrize("revisions", [[], ["20261017_0009"], ["20261107_0010"], ["x", "y"]])
def test_wrong_or_missing_alembic_revision_prevents_cleanup(revisions):
    connection = _connection(revisions=revisions)
    with patch("tests.postgres_safety.inspect", return_value=_inspector()):
        with pytest.raises(UnsafeTestDatabase, match="Alembic revision"):
            _cleanup(connection)
    assert not _truncate_statements(connection)


def test_non_public_schema_is_rejected():
    connection = _connection(schema="other_schema")
    with pytest.raises(UnsafeTestDatabase, match="public schema"):
        _cleanup(connection)
    assert not _truncate_statements(connection)


def test_authorized_cleanup_runs_only_after_all_checks_on_same_connection():
    connection = _connection()
    with patch("tests.postgres_safety.inspect", return_value=_inspector()):
        _cleanup(connection)
    assert _truncate_statements(connection) == [
        "TRUNCATE TABLE public.analysis_runs RESTART IDENTITY"
    ]
    assert "alembic_version" not in _truncate_statements(connection)[0]
    assert "CASCADE" not in _truncate_statements(connection)[0]
    assert "current_database()" in str(connection.execute.call_args_list[0].args[0])


def test_schema_inspection_failure_never_reaches_cleanup():
    connection = _connection()
    with patch("tests.postgres_safety.inspect", side_effect=RuntimeError("inspection failed")):
        with pytest.raises(RuntimeError, match="inspection failed"):
            _cleanup(connection)
    assert not _truncate_statements(connection)


def test_non_postgres_test_url_is_rejected():
    with pytest.raises(UnsafeTestDatabase, match="must use PostgreSQL"):
        authorize_cleanup_target("sqlite:///:memory:", CLEANUP_CONFIRMATION)


@pytest.mark.parametrize(
    "database,role,port",
    [
        ("reqforge_imp02_api_test", "imp02_test", 55436),
        ("reqforge_imp03_api_test", "imp03_test", 55437),
        ("reqforge_imp04_api_test", "imp04_test", 55438),
        ("reqforge_con01_api_test", "con01_test", 55439),
        ("reqforge_con02_api_test", "con02_test", 55440),
        ("reqforge_con02_final_api_test", "con02_final_test", 55441),
        ("reqforge_con03_api_test", "con03_test", 55442),
        ("reqforge_file_api_test", "file_test", 55444),
        ("reqforge_con03_refresh_api_test", "con03_refresh_test", 55446),
        ("reqforge_tests12_api_test", "tests12_test", 55447),
        ("reqforge_notification_api_test", "notification_test", 55448),
        ("reqforge_remaining_gaps_api_test", "remaining_gaps_test", 55449),
        ("reqforge_hybrid_con_api_test", "hybrid_con_test", 55451),
    ],
)
def test_import_disposable_requires_confirmation_and_its_own_port_without_connecting(
    database, role, port
):
    from sqlalchemy.engine import make_url

    from tests.integration.test_validation_locking_postgres import _target

    target = f"postgresql+psycopg://{role}@127.0.0.1:{port}/{database}"
    assert authorize_cleanup_target(target, CLEANUP_CONFIRMATION) == database
    with pytest.raises(UnsafeTestDatabase, match="explicit confirmation"):
        authorize_cleanup_target(target, None)
    engine = MagicMock()
    engine.url = make_url(target)
    connection = engine.connect.return_value.__enter__.return_value
    connection.scalar.side_effect = [database, migration_head()]
    client = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    assert _target(client) is engine
    for other_port in (
        5432,
        55432,
        55433,
        55434,
        55435,
        55436,
        55437,
        55438,
        55439,
        55440,
        55441,
        55442,
        55443,
        55444,
        55445,
        55446,
        55447,
        55448,
        55449,
    ):
        if other_port == port:
            continue
        engine.connect.reset_mock()
        engine.url = make_url(target).set(port=other_port)
        with pytest.raises(AssertionError):
            _target(client)
        engine.connect.assert_not_called()


def test_expected_revision_is_read_from_migration_files_without_database_access():
    assert migration_head() == "20261208_0019"


def test_sqlite_schema_is_ready_before_app_startup(monkeypatch, tmp_path):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    sentinel = object()

    def check_before_startup(settings):
        engine = create_engine(settings.database_url)
        try:
            assert "analysis_runs" in inspect(engine).get_table_names()
        finally:
            engine.dispose()
        return sentinel

    fake_client = MagicMock()
    with (
        patch.object(conftest, "create_app", side_effect=check_before_startup),
        patch.object(conftest, "TestClient", return_value=fake_client) as client_constructor,
    ):
        generator = conftest.raw_client.__wrapped__(tmp_path)
        next(generator)
        client_constructor.assert_called_once_with(sentinel)
        generator.close()


def _db_error(sqlstate, constraint=None, message=""):
    return SimpleNamespace(
        orig=SimpleNamespace(
            sqlstate=sqlstate,
            diag=SimpleNamespace(constraint_name=constraint, message_primary=message),
        )
    )


def test_integrity_assertions_accept_expected_sqlstate_and_constraint():
    assert_postgres_error(
        _db_error("23503", "fk_review_decision_events_source_run"),
        sqlstate="23503",
        constraint="fk_review_decision_events_source_run",
    )
    assert_postgres_error(
        _db_error("55000", message="review_decision_events is append-only"),
        sqlstate="55000",
        message="review_decision_events is append-only",
    )


@pytest.mark.parametrize(
    "error",
    [
        _db_error("42P01"),  # undefined table must never count as protection working
        _db_error("23503", "unrelated_foreign_key"),
        _db_error(None),
    ],
)
def test_integrity_assertions_reject_wrong_failure(error):
    with pytest.raises(AssertionError):
        assert_postgres_error(
            error, sqlstate="23503", constraint="fk_review_decision_events_source_run"
        )


def test_integrity_assertions_reject_unrelated_trigger_with_same_sqlstate():
    with pytest.raises(AssertionError):
        assert_postgres_error(
            _db_error("55000", message="different failure"),
            sqlstate="55000",
            message="review_decision_events is append-only",
        )
