"""Fail-closed, read-only checks for the preserved Manual Gap 2 database."""

from __future__ import annotations

import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

DATABASE = "reqforge_gap2c_manual_test"
REVISION = "20261109_0012"
HOST = "127.0.0.1"
PORT = 55432
CONTAINER = "reqforge-gap5a-pgtest"


def require_manual_url(value: str | None) -> str:
    if os.environ.get("REQFORGE_ALLOW_TEST_DB_CLEANUP") is not None:
        raise RuntimeError("Unset REQFORGE_ALLOW_TEST_DB_CLEANUP for preserved Manual TEST")
    if not value:
        raise RuntimeError("An explicit DATABASE_URL is required; .env is not used")
    try:
        url = make_url(value)
        safe = (
            url.drivername == "postgresql+psycopg"
            and url.host == HOST
            and url.port == PORT
            and url.database == DATABASE
            and bool(url.username)
            and not url.query  # libpq query parameters must not override host/port/dbname.
        )
    except (ValueError, TypeError):
        safe = False
    if not safe:
        raise RuntimeError("Only 127.0.0.1:55432/reqforge_gap2c_manual_test is allowed")
    return value


def verify_database(value: str) -> dict:
    """SELECT/catalog reads only. No schema creation, migrations, cleanup or seed."""
    url = require_manual_url(value)
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            database, role, version = connection.execute(
                text(
                    "SELECT current_database(), current_user, current_setting('server_version_num')"
                )
            ).one()
            if database != DATABASE or not 160000 <= int(version) < 170000:
                raise RuntimeError("Actual database or PostgreSQL major version is unexpected")
            tables = set(inspect(connection).get_table_names(schema="public"))
            if "alembic_version" not in tables:
                raise RuntimeError("Manual TEST has no Alembic revision; refusing startup")
            revisions = list(connection.scalars(text("SELECT version_num FROM alembic_version")))
            if revisions != [REVISION]:
                raise RuntimeError("Manual TEST must be at revision 20261109_0012")
            from app.db.base import Base
            from app.db.models import AnalysisRun  # noqa: F401 — register ORM metadata

            if not set(Base.metadata.tables).issubset(tables):
                raise RuntimeError("Manual TEST schema is incomplete")
            return {
                "database": database,
                "role": role,
                "revision": revisions[0],
                "table_count": len(tables),
                "postgres_major": 16,
            }
    finally:
        engine.dispose()
