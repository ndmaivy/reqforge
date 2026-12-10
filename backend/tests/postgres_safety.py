"""Fail-closed guards for destructive cleanup of disposable API test databases."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, inspect, text
from sqlalchemy.engine import Connection, make_url

DISPOSABLE_API_DATABASES = frozenset(
    {
        "reqforge_test",
        "reqforge_api_test",
        "reqforge_gap5b_api_test",
        "reqforge_gap2b_api_test",
        "reqforge_gap6b_api_test",
        "reqforge_imp01_api_test",
        "reqforge_imp02_api_test",
        "reqforge_imp03_api_test",
        "reqforge_imp04_api_test",
        "reqforge_con01_api_test",
        "reqforge_con02_api_test",
        "reqforge_con02_final_api_test",
        "reqforge_con03_api_test",
        "reqforge_file_api_test",
        "reqforge_con03_refresh_api_test",
        "reqforge_tests12_api_test",
        "reqforge_notification_api_test",
        "reqforge_remaining_gaps_api_test",
        "reqforge_hybrid_con_api_test",
        "reqforge_pre_e2e_api_test",
        "reqforge_sources_api_test",
        "reqforge_sources_import_bug_api_test",
        "reqforge_phase2_validation_api_test",
    }
)
CLEANUP_ENV = "REQFORGE_ALLOW_TEST_DB_CLEANUP"
CLEANUP_CONFIRMATION = "YES_DISPOSABLE_API_TEST_DATABASE"
TEST_SCHEMA = "public"


class UnsafeTestDatabase(RuntimeError):
    """The test target has not been proven safe for destructive API-test cleanup."""


def assert_postgres_error(
    error: Any,
    *,
    sqlstate: str,
    constraint: str | None = None,
    message: str | None = None,
) -> None:
    """Do not treat missing tables or unrelated FK failures as proof of integrity guards."""
    original = error.orig
    assert getattr(original, "sqlstate", None) == sqlstate, "Unexpected PostgreSQL SQLSTATE"
    if constraint is not None:
        diagnostic = getattr(original, "diag", None)
        assert getattr(diagnostic, "constraint_name", None) == constraint, (
            "Unexpected FK constraint"
        )
    if message is not None:
        diagnostic = getattr(original, "diag", None)
        assert message in (getattr(diagnostic, "message_primary", None) or str(original))


def authorize_cleanup_target(database_url: str, confirmation: str | None) -> str:
    """Check explicit opt-in and the URL before opening any database connection."""
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise UnsafeTestDatabase("TEST_DATABASE_URL must use PostgreSQL; unset it for SQLite tests")
    database_name = url.database
    if database_name in {
        "reqforge_sources_api_test",
        "reqforge_sources_import_bug_api_test",
        "reqforge_phase2_validation_api_test",
    } and (url.host != "127.0.0.1" or url.port != 55453 or url.username != "sources_test"):
        raise UnsafeTestDatabase("Source-document tests require pinned loopback/port/role")
    if database_name == "reqforge_pre_e2e_api_test" and (
        url.host != "127.0.0.1" or url.port != 55452 or url.username != "pre_e2e_test"
    ):
        raise UnsafeTestDatabase("Pre-E2E disposable tests require pinned loopback/port/role")
    if database_name == "reqforge_hybrid_con_api_test" and (
        url.host != "127.0.0.1" or url.port != 55451 or url.username != "hybrid_con_test"
    ):
        raise UnsafeTestDatabase("Hybrid disposable tests require pinned loopback/port/role")
    if database_name == "reqforge" or database_name not in DISPOSABLE_API_DATABASES:
        raise UnsafeTestDatabase("Cleanup target is not an allowed disposable API test database")
    if confirmation != CLEANUP_CONFIRMATION:
        raise UnsafeTestDatabase(f"Cleanup requires explicit confirmation through {CLEANUP_ENV}")
    return database_name


def migration_head() -> str:
    """Read revision files only; do not import Alembic env.py or connect to a database."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise UnsafeTestDatabase("API tests require a single migration head")
    return heads[0]


def validate_schema_and_revision(
    connection: Connection,
    *,
    expected_database: str,
    expected_revision: str,
    metadata: MetaData,
) -> None:
    """Use the actual cleanup connection for read-only checks before TRUNCATE."""
    actual_database, actual_schema = connection.execute(
        text("SELECT current_database(), current_schema()")
    ).one()
    if (
        actual_database == "reqforge"
        or actual_database not in DISPOSABLE_API_DATABASES
        or actual_database != expected_database
    ):
        raise UnsafeTestDatabase("Connected database does not match the authorized API test target")
    if actual_schema != TEST_SCHEMA:
        raise UnsafeTestDatabase("API tests require the public schema; refusing ambiguous cleanup")

    inspector = inspect(connection)
    expected_tables = {table.name for table in metadata.tables.values()}
    actual_tables = set(inspector.get_table_names(schema=TEST_SCHEMA))
    required_tables = expected_tables | {"alembic_version"}
    if missing := required_tables - actual_tables:
        raise UnsafeTestDatabase(f"Test schema is incomplete; missing tables: {sorted(missing)}")
    if unexpected := actual_tables - required_tables:
        raise UnsafeTestDatabase(
            f"Test schema has unexpected tables; refusing cleanup: {sorted(unexpected)}"
        )
    for table in metadata.tables.values():
        columns = {item["name"] for item in inspector.get_columns(table.name, schema=TEST_SCHEMA)}
        if missing_columns := set(table.columns.keys()) - columns:
            raise UnsafeTestDatabase(
                f"Test schema is incomplete: {table.name} missing {sorted(missing_columns)}"
            )

    revisions = set(connection.scalars(text('SELECT version_num FROM "public"."alembic_version"')))
    if revisions != {expected_revision}:
        raise UnsafeTestDatabase(
            "Test Alembic revision does not match the repository migration head"
        )


def cleanup_disposable_api_database(
    connection: Connection,
    *,
    database_url: str,
    confirmation: str | None,
    expected_revision: str,
    metadata: MetaData,
) -> None:
    expected_database = authorize_cleanup_target(database_url, confirmation)
    validate_schema_and_revision(
        connection,
        expected_database=expected_database,
        expected_revision=expected_revision,
        metadata=metadata,
    )
    preparer = connection.dialect.identifier_preparer
    table_names = ", ".join(
        f"{preparer.quote_schema(TEST_SCHEMA)}.{preparer.quote(table.name)}"
        for table in sorted(metadata.tables.values(), key=lambda table: table.name)
    )
    # No CASCADE: unexpected dependencies must fail instead of extending cleanup's scope.
    connection.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY"))
