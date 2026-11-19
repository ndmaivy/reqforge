"""Opt-in Gap 2 + Gap 6 TEST environment. No production settings, seed or cleanup command.

python3 -m manual_e2e.integrated prepare --container-credential
python3 -m manual_e2e.integrated serve --container-credential
Without the explicit flag, the TEST password is requested privately using getpass.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

from alembic import command
from app.core.config import Settings
from manual_e2e.database import CONTAINER, verify_container
from manual_e2e.integrated_fixture import IntegratedManualAI

ROOT = Path(__file__).resolve().parents[1]
MANUAL = "reqforge_gap2_gap6_manual_test"
API = "reqforge_gap6b_api_test"
INTEGRITY = "reqforge_gap6b_integrity_test"
REVISION = "20261110_0013"
ALLOWED = frozenset({"postgres", MANUAL, API, INTEGRITY})
EXPECTED_ROLE = "gap5a_test"


def url_for(database: str) -> str:
    if database not in ALLOWED:
        raise RuntimeError("Database is outside the integrated TEST allowlist")
    return URL.create(
        "postgresql+psycopg",
        username=EXPECTED_ROLE,
        host="127.0.0.1",
        port=55432,
        database=database,
    ).render_as_string(hide_password=False)  # URL contains no password.


def clean_environment(password: str) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    for key in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
        "REQFORGE_ALLOW_TEST_DB_CLEANUP",
    ):
        env.pop(key, None)
    env.update(
        PGPASSWORD=password, PGHOSTADDR="127.0.0.1", DATABASE_URL="sqlite://", LLM_PROVIDER="stub"
    )
    return env


def engine_for(database: str, password: str):
    return create_engine(
        url_for(database),
        connect_args={
            "password": password,
            "hostaddr": "127.0.0.1",
            "connect_timeout": 5,
        },
    )


def authenticate(container_credential: bool) -> str:
    verify_container()  # Never read even TEST credentials before Docker safety passes.
    if os.environ.get("REQFORGE_ALLOW_TEST_DB_CLEANUP") is not None:
        raise RuntimeError("Unset cleanup confirmation before using preserved Manual tooling")
    if container_credential:
        result = subprocess.run(
            ["docker", "exec", CONTAINER, "sh", "-c", 'printf %s "$POSTGRES_PASSWORD"'],
            capture_output=True,
            timeout=10,
        )
        if result.returncode or not result.stdout:
            raise RuntimeError("TEST container credential unavailable; use the getpass prompt")
        password = result.stdout.decode()
    else:
        password = getpass.getpass("PostgreSQL TEST password (gap5a_test at 55432): ")
    if not password:
        raise RuntimeError("A nonempty TEST password is required")
    engine = engine_for("postgres", password)
    try:
        with engine.connect() as conn:
            name, role, version, can_create = conn.execute(
                text(
                    "SELECT current_database(), current_user, "
                    "current_setting('server_version_num'), "
                    "(SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname=current_user)"
                )
            ).one()
            if name != "postgres" or role != EXPECTED_ROLE or not 160000 <= int(version) < 170000:
                raise RuntimeError("Unexpected TEST maintenance connection")
            if not can_create:
                raise RuntimeError("TEST role lacks CREATEDB; no privilege changes are allowed")
            print(
                json.dumps(
                    {
                        "authentication": "PASS",
                        "database": name,
                        "role": role,
                        "host": "127.0.0.1",
                        "host_port": 55432,
                        "postgres_major": 16,
                    }
                )
            )
    finally:
        engine.dispose()
    return password


def alembic_config():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def verify_graph():
    graph = ScriptDirectory.from_config(alembic_config())
    if graph.get_heads() != [REVISION]:
        raise RuntimeError("Integrated runner is pinned to a single revision 0013")
    for child, parent in ((REVISION, "20261109_0012"), ("20261109_0012", "20261107_0011")):
        if graph.get_revision(child).down_revision != parent:
            raise RuntimeError("Unexpected 0011 -> 0012 -> 0013 graph")


def migrate(database: str, password: str, revision: str):
    settings = Settings(
        _env_file=None,
        database_url=url_for(database),
        llm_provider="stub",
        llm_api_key=None,
        jwt_secret_key=secrets.token_hex(32),
        app_env="manual-test",
    )
    with (
        patch.dict(os.environ, clean_environment(password), clear=True),
        patch("app.core.config.get_settings", return_value=settings),
    ):
        command.upgrade(alembic_config(), revision)


def verify(database: str, password: str, revision: str = REVISION) -> dict:
    verify_container()
    engine = engine_for(database, password)
    try:
        with engine.connect() as conn:
            name, role, schema, version = conn.execute(
                text(
                    "SELECT current_database(), current_user, current_schema(), "
                    "current_setting('server_version_num')"
                )
            ).one()
            if (name, role, schema) != (database, EXPECTED_ROLE, "public") or not (
                160000 <= int(version) < 170000
            ):
                raise RuntimeError("Actual TEST identity/schema/version mismatch")
            inspector = inspect(conn)
            tables = set(inspector.get_table_names(schema="public"))
            if "alembic_version" not in tables or list(
                conn.scalars(text("SELECT version_num FROM public.alembic_version"))
            ) != [revision]:
                raise RuntimeError("TEST Alembic revision mismatch")
            from app.db.base import Base
            from app.db.models import RequirementVersion  # noqa: F401

            expected = set(Base.metadata.tables) | {"alembic_version"}
            if revision == "20261109_0012":
                expected -= {"requirement_versions"}
            elif revision == "20261107_0011":
                expected -= {"feedback_matching_proposals", "requirement_versions"}
            if tables != expected:
                raise RuntimeError("TEST table set does not match the requested revision")
            triggers = dict(
                conn.execute(
                    text(
                        "SELECT t.tgname, t.tgenabled FROM pg_trigger t JOIN pg_class c "
                        "ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                        "WHERE n.nspname='public' AND NOT t.tgisinternal"
                    )
                ).all()
            )
            required = {
                "trg_review_decision_events_append_only",
                "trg_prevent_reviewed_user_need_delete",
            }
            if revision != "20261107_0011":
                required.add("trg_matching_proposal_immutable")
            if revision == REVISION:
                required.add("trg_requirement_versions_immutable")
            if any(triggers.get(trigger) != "O" for trigger in required):
                raise RuntimeError("Required TEST integrity triggers are missing or disabled")
            details = {}
            for table in ("feedback_matching_proposals", "requirement_versions"):
                if table not in tables:
                    continue
                model = Base.metadata.tables[table]
                columns = {column["name"]: column for column in inspector.get_columns(table)}
                if set(columns) != set(model.columns.keys()):
                    raise RuntimeError("New TEST table column mismatch")
                for field in (
                    "matching_snapshot",
                    "resolution_snapshot",
                    "content_snapshot",
                    "changed_fields",
                ):
                    if field in columns and str(columns[field]["type"]) != "JSONB":
                        raise RuntimeError("Expected PostgreSQL JSONB column")
                uniques = {item["name"] for item in inspector.get_unique_constraints(table)}
                checks = {item["name"] for item in inspector.get_check_constraints(table)}
                indexes = {item["name"] for item in inspector.get_indexes(table)}
                foreign_keys = inspector.get_foreign_keys(table)
                expected_uniques = {
                    c.name for c in model.constraints if c.__class__.__name__ == "UniqueConstraint"
                }
                expected_checks = {
                    c.name for c in model.constraints if c.__class__.__name__ == "CheckConstraint"
                }
                if (
                    not expected_uniques <= uniques
                    or not expected_checks <= checks
                    or not {index.name for index in model.indexes} <= indexes
                ):
                    raise RuntimeError("New TEST table constraints/indexes mismatch")
                for fk in model.foreign_key_constraints:
                    actual = [
                        key
                        for key in foreign_keys
                        if key["constrained_columns"] == [column.name for column in fk.columns]
                        and key["referred_table"] == fk.referred_table.name
                        and key["referred_columns"]
                        == [element.column.name for element in fk.elements]
                        and key.get("options", {}).get("ondelete") == fk.ondelete
                    ]
                    if not actual:
                        raise RuntimeError("New TEST table FK/ON DELETE mismatch")
                details[table] = {
                    "uniques": sorted(uniques),
                    "checks": sorted(checks),
                    "indexes": sorted(indexes),
                    "fk_count": len(foreign_keys),
                }
            report = {
                "database": name,
                "role": role,
                "revision": revision,
                "table_count": len(tables),
                "triggers": sorted(required),
                "new_tables": details,
            }
            if database == MANUAL:
                quote = conn.dialect.identifier_preparer.quote
                report["row_counts"] = {
                    table: conn.scalar(text("SELECT count(*) FROM public." + quote(table)))
                    for table in sorted(tables - {"alembic_version"})
                }
            print(json.dumps(report))
            return report
    finally:
        engine.dispose()


def provision(database: str, password: str, *, stepped: bool = False) -> bool:
    if database not in {API, INTEGRITY, MANUAL}:
        raise RuntimeError("Creation target is not approved")
    identity = verify_container()
    engine = engine_for("postgres", password)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            if conn.scalar(text("SELECT current_database()")) != "postgres":
                raise RuntimeError("Unexpected maintenance database")
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": database}
            )
            if exists:
                print("Existing database: read-only verification; NO migration/reset: " + database)
                verify(database, password)
                return False
            if verify_container() != identity:
                raise RuntimeError("TEST container changed before CREATE DATABASE")
            # Identifier comes only from the fixed three-name allowlist, never arbitrary input.
            conn.exec_driver_sql('CREATE DATABASE "' + database + '"')
            print("Created new TEST database: " + database)
    finally:
        engine.dispose()
    engine = engine_for(database, password)
    try:
        with engine.connect() as conn:
            if conn.scalar(text("SELECT current_database()")) != database or inspect(
                conn
            ).get_table_names(schema="public"):
                raise RuntimeError("New target was not empty; stop without migration")
    finally:
        engine.dispose()
    for revision in ("20261107_0011", "20261109_0012", REVISION) if stepped else (REVISION,):
        if verify_container() != identity:
            raise RuntimeError("TEST container changed before migration")
        migrate(database, password, revision)
        verify(database, password, revision)
    return True


def run_suite(password: str, name: str, arguments: list[str], *, integrity: bool = False):
    verify(INTEGRITY if integrity else API, password)
    env = clean_environment(password)
    if integrity:
        env["REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL"] = url_for(INTEGRITY)
    else:
        from tests.postgres_safety import (
            CLEANUP_CONFIRMATION,
            CLEANUP_ENV,
            authorize_cleanup_target,
        )

        authorize_cleanup_target(url_for(API), CLEANUP_CONFIRMATION)
        env.update(TEST_DATABASE_URL=url_for(API))
        env[CLEANUP_ENV] = CLEANUP_CONFIRMATION
    # Capture then redact before persisting output, including unexpected exception traces.
    report_path = Path("/tmp") / f"reqforge-gap2-gap6-{name}.xml"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *arguments, f"--junitxml={report_path}"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    log_path = Path("/tmp") / f"reqforge-gap2-gap6-{name}.txt"
    log_path.write_text((result.stdout + result.stderr).replace(password, "[REDACTED]"))
    if report_path.exists():
        report_path.write_text(report_path.read_text().replace(password, "[REDACTED]"))
    counts = []
    if report_path.exists():
        counts = [
            {key: suite.attrib.get(key) for key in ("tests", "failures", "errors", "skipped")}
            for suite in ElementTree.parse(report_path).getroot().iter("testsuite")
        ]
    print(
        json.dumps(
            {"suite": name, "exit_code": result.returncode, "counts": counts, "log": str(log_path)}
        ),
        flush=True,
    )
    if result.returncode:
        raise RuntimeError("PostgreSQL regression failed; Manual DB creation is blocked")


def audit_automated(password: str):
    """Read-only Alembic comparison; known pre-existing drift is reported, not repaired."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db.base import Base

    verify(API, password)
    engine = engine_for(API, password)
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"compare_type": True})
            diffs = compare_metadata(context, Base.metadata)
            summary = []
            unexpected = []
            for diff in diffs:
                operation, constraint = diff[0], diff[1]
                table = getattr(getattr(constraint, "table", None), "name", None)
                name = getattr(constraint, "name", None)
                item = {"operation": operation, "constraint": name, "table": table}
                old_unique = (
                    operation == "add_constraint"
                    and name == "uq_user_need_evidence_review"
                    and table == "user_need_evidence_reviews"
                )
                expression = "".join(str(getattr(constraint, "sqltext", "")).split()).lower()
                expression = expression.replace("::text", "").replace("(", "").replace(")", "")
                migration_only_check = (
                    operation == "remove_constraint"
                    and name == "ck_requirement_version_json"
                    and table == "requirement_versions"
                    and expression
                    == "jsonb_typeofcontent_snapshot='object'andjsonb_typeofchanged_fields='array'"
                )
                item["classification"] = (
                    "pre_existing_drift"
                    if old_unique
                    else "postgres_only_migration_check"
                    if migration_only_check
                    else "unexpected"
                )
                summary.append(item)
                if not old_unique and not migration_only_check:
                    unexpected.append(item)
            print(
                json.dumps(
                    {
                        "schema_drift": summary,
                        "unexpected_drift": unexpected,
                        "alembic_comparison_clean": not bool(diffs),
                    }
                )
            )
            if unexpected:
                raise RuntimeError("Unexpected schema drift; do not use Manual DB until reviewed")
    finally:
        engine.dispose()


def prepare(password: str):
    verify_graph()
    if not provision(API, password, stepped=True):
        raise RuntimeError("API database already exists; cleanup needs a separate explicit review")
    if not provision(INTEGRITY, password):
        raise RuntimeError("Integrity database already exists; stop without tests/cleanup")
    run_suite(password, "api", ["tests/api"])
    run_suite(
        password,
        "concurrency",
        [
            "tests/integration",
            "--ignore=tests/integration/test_review_decision_integrity_postgres.py",
        ],
    )
    run_suite(
        password,
        "integrity",
        ["tests/integration/test_review_decision_integrity_postgres.py"],
        integrity=True,
    )
    verify(API, password)
    verify(INTEGRITY, password)
    audit_automated(password)
    # No manual provisioning can execute before every preceding test command succeeds.
    provision(MANUAL, password)


def serve(password: str):
    import uvicorn

    report = verify(MANUAL, password)
    defaults = Settings.model_fields
    policy = {
        name: defaults[name].default
        for name in (
            "feedback_need_match_threshold",
            "feedback_need_review_threshold",
            "feedback_need_minimum_margin",
            "feedback_need_candidate_limit",
        )
    }
    settings = Settings(
        _env_file=None,
        database_url=url_for(MANUAL),
        app_env="manual-test",
        llm_provider="stub",
        llm_api_key=None,
        llm_model=None,
        jwt_secret_key=secrets.token_hex(32),
        cors_origins=["http://127.0.0.1:5174", "http://localhost:5174"],
        public_feedback_base_url="http://127.0.0.1:5174/feedback",
        **policy,
    )
    with (
        patch.dict(os.environ, clean_environment(password), clear=True),
        patch("app.core.config.get_settings", return_value=settings),
    ):
        from app.main import create_app

        app = create_app(settings)
        original = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(app):
            verify(MANUAL, password)
            with patch("app.main.create_ai_client", return_value=IntegratedManualAI()):
                async with original(app):
                    yield

        app.router.lifespan_context = lifespan

        @app.get("/manual-e2e/identity", include_in_schema=False)
        def test_identity():
            # This route exists only in the explicitly launched loopback TEST runner.
            with app.state.session_factory() as session:
                database, role = session.execute(
                    text("SELECT current_database(), current_user")
                ).one()
                if database != MANUAL or role != EXPECTED_ROLE:
                    raise RuntimeError("Manual application connection target mismatch")
                return {
                    "database": database,
                    "role": role,
                    "revision": session.scalar(
                        text("SELECT version_num FROM public.alembic_version")
                    ),
                    "fixture": IntegratedManualAI.model_name,
                    "real_provider": False,
                }

        print("Manual integrated backend: " + json.dumps(report), flush=True)
        print(
            "AI fixture: gap2-gap6-controlled-fixture-v1. No real AI, no seed, no cleanup.",
            flush=True,
        )
        uvicorn.run(app, host="127.0.0.1", port=18000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["inspect", "auth", "prepare", "audit-automated", "verify-manual", "serve"],
    )
    parser.add_argument(
        "--container-credential",
        action="store_true",
        help="Read only the verified TEST container password into memory",
    )
    args = parser.parse_args()
    try:
        if args.action == "inspect":
            verify_container()
            return
        password = authenticate(args.container_credential)
        if args.action == "auth":
            return
        verify_graph()
        if args.action == "prepare":
            prepare(password)
        elif args.action == "audit-automated":
            audit_automated(password)
        elif args.action == "verify-manual":
            verify(MANUAL, password)
        elif args.action == "serve":
            serve(password)
    except Exception as exc:
        # Never print the driver exception, connection string, password or traceback.
        original = getattr(exc, "orig", exc)
        print(
            json.dumps(
                {
                    "error_type": type(original).__name__,
                    "sqlstate": getattr(original, "sqlstate", None),
                }
            )
        )
        if isinstance(exc, RuntimeError):
            print(str(exc))
        raise SystemExit("Integrated TEST setup stopped; no automatic reset/cleanup") from None


if __name__ == "__main__":
    main()
