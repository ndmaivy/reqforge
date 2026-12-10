"""Opt-in native PostgreSQL verification, pinned to a new private disposable cluster.

Requires PostgreSQL binaries installed in the private directory; never starts Docker.
Does not connect to or stop existing ReqForge services.
"""

import json
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path("/private/tmp/reqforge-pre-e2e-20261202")
DATA = PRIVATE / "pgdata"
BIN = PRIVATE / "pgsql/bin"
STATE = PRIVATE / "cluster.json"
PORT = 55452
DATABASE = "reqforge_pre_e2e_api_test"
ROLE = "pre_e2e_test"
PURPOSE = "pre-e2e-technical-verification-20261202"


def environment():
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PG", "LLM_", "OPENAI_", "JWT_", "CONTRADICTION_"))
        and k
        not in {
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "REQFORGE_ALLOW_TEST_DB_CLEANUP",
            "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
        }
    }
    env.update(
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        LLM_PROVIDER="stub",
        CONTRADICTION_LLM_ENABLED="false",
        CONTRADICTION_ALLOW_EXTERNAL="false",
        PYTHONPATH="/private/tmp/reqforge-gap347-deps" + os.pathsep + str(ROOT),
    )
    return env


def pg(*args):
    return subprocess.run(
        [str(BIN / args[0]), *args[1:]],
        env=environment(),
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout


def url(database=DATABASE):
    from sqlalchemy.engine import URL

    assert database in {DATABASE, "postgres"}
    return URL.create(
        "postgresql+psycopg", username=ROLE, host="127.0.0.1", port=PORT, database=database
    ).render_as_string(hide_password=False)


def engine(database=DATABASE):
    from sqlalchemy import create_engine

    return create_engine(
        url(database),
        connect_args={
            "password": (PRIVATE / "password").read_text(),
            "connect_timeout": 3,
        },
    )


def identity(connection, database=DATABASE):
    from sqlalchemy import text

    saved = json.loads(STATE.read_text())
    assert saved["purpose"] == PURPOSE and saved["port"] == PORT
    assert saved["data"] == str(DATA) and DATA.resolve() == DATA
    values = connection.execute(
        text(
            "SELECT current_database(), current_user, inet_server_port(), "
            "current_setting('data_directory'), system_identifier::text FROM pg_control_system()"
        )
    ).one()
    assert values[:4] == (database, ROLE, PORT, str(DATA))
    if "system_identifier" in saved:
        assert values[4] == saved["system_identifier"]
    else:
        saved["system_identifier"] = values[4]
        STATE.write_text(json.dumps(saved, indent=2))


def prepare():
    assert PRIVATE.resolve() == PRIVATE and BIN.is_dir()
    assert not STATE.exists() and not DATA.exists(), "Never recreate an existing cluster"
    PRIVATE.chmod(0o700)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORT))
    password = PRIVATE / "password"
    assert not password.exists()
    password.write_text(secrets.token_urlsafe(40))
    password.chmod(0o600)
    pg(
        "initdb",
        "-D",
        str(DATA),
        "-U",
        ROLE,
        "--pwfile=" + str(password),
        "--auth-local=trust",
        "--auth-host=scram-sha-256",
        "--locale=C",
        "--encoding=UTF8",
    )
    with (DATA / "postgresql.conf").open("a") as handle:
        handle.write(
            f"\nlisten_addresses='127.0.0.1'\nport={PORT}\n"
            f"unix_socket_directories='{PRIVATE}'\nmax_connections=40\n"
            "statement_timeout='30s'\nlock_timeout='10s'\n"
            "idle_in_transaction_session_timeout='60s'\n"
        )
    STATE.write_text(json.dumps({"purpose": PURPOSE, "data": str(DATA), "port": PORT}))
    pg("pg_ctl", "-D", str(DATA), "-l", str(PRIVATE / "postgres.log"), "-w", "start")
    maintenance = engine("postgres")
    from sqlalchemy import text

    with maintenance.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        identity(connection, "postgres")
        assert set(connection.scalars(text("SELECT datname FROM pg_database"))) == {
            "postgres",
            "template0",
            "template1",
        }
        connection.exec_driver_sql("CREATE DATABASE " + DATABASE)
    maintenance.dispose()
    print("Created new native private PostgreSQL; no Docker/container operation.")


def checked_settings():
    from app.core.config import Settings

    target = engine()
    with target.connect() as connection:
        identity(connection)
    target.dispose()
    env = environment()
    env.update(DATABASE_URL=url(), PGPASSWORD=(PRIVATE / "password").read_text())
    os.environ.clear()
    os.environ.update(env)
    return Settings(_env_file=None, database_url=url(), llm_provider="stub")


def migrate():
    from alembic.config import Config
    from sqlalchemy import inspect, text

    from alembic import command

    settings = checked_settings()
    target = engine()
    with target.connect() as connection:
        identity(connection)
        assert inspect(connection).get_table_names() == [], "Do not replay migration on used data"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    report = []
    for revision in ("20261118_0016", "20261123_0017", "20261130_0018"):
        with patch("app.core.config.get_settings", return_value=settings):
            command.upgrade(config, revision)
        with target.connect() as connection:
            identity(connection)
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == revision
            report.append(
                {"revision": revision, "tables": len(inspect(connection).get_table_names())}
            )
        (PRIVATE / "migrations.json").write_text(json.dumps(report, indent=2))
    target.dispose()
    check_schema(settings)


def check_schema(settings=None):
    from alembic.config import Config

    from alembic import command

    settings = settings or checked_settings()
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    with patch("app.core.config.get_settings", return_value=settings):
        command.check(config)


def tests(paths):
    checked_settings()
    env = dict(os.environ)
    env.update(
        TEST_DATABASE_URL=url(), REQFORGE_ALLOW_TEST_DB_CLEANUP="YES_DISPOSABLE_API_TEST_DATABASE"
    )
    result = subprocess.run([sys.executable, "-m", "pytest", *paths], cwd=ROOT, env=env)
    raise SystemExit(result.returncode)


def stop():
    checked_settings()  # cluster system identifier + data directory + database identity
    pg("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop")
    print("Stopped only the verified disposable native cluster; retained data and logs.")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "test":
        tests(sys.argv[2:])
    else:
        {"prepare": prepare, "migrate": migrate, "check": check_schema, "stop": stop}[action]()
