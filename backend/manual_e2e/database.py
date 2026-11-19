"""Explicitly create/migrate ONLY a previously absent Manual Gap 2 database. Never cleanup."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from alembic import command
from app.core.config import Settings
from manual_e2e.safety import (
    CONTAINER,
    DATABASE,
    HOST,
    PORT,
    REVISION,
    require_manual_url,
    verify_database,
)


def validate_container(data: dict) -> str:
    if data.get("name") != f"/{CONTAINER}" or data.get("running") is not True:
        raise RuntimeError("Expected TEST container is not running")
    if not re.fullmatch(r"postgres:16(?:[.\-][\w.\-]+)?", data.get("image", "")):
        raise RuntimeError("Expected official PostgreSQL 16 TEST image")
    ports = data.get("ports", {}).get("5432/tcp", [])
    if ports != [{"HostIp": HOST, "HostPort": str(PORT)}]:
        raise RuntimeError("Unexpected TEST port binding")
    if any(mount.get("Type") != "tmpfs" for mount in data.get("mounts", [])):
        raise RuntimeError("TEST container must have no persistent/bind/production mounts")
    if not data.get("id"):
        raise RuntimeError("Missing TEST container identity")
    return data["id"]


def verify_container() -> str:
    daemon = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if daemon.returncode or not re.fullmatch(r"\d+[.\w\-]+", daemon.stdout.strip()):
        raise RuntimeError("Docker daemon is unavailable/paused; no database operation allowed")
    # Select only safe metadata. Never request .Config.Env or connection passwords.
    template = (
        '{"id":{{json .Id}},"name":{{json .Name}},'
        '"image":{{json .Config.Image}},"running":{{json .State.Running}},'
        '"ports":{{json .NetworkSettings.Ports}},"mounts":{{json .Mounts}}}'
    )
    result = subprocess.run(
        ["docker", "inspect", CONTAINER, "--format", template],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode:
        raise RuntimeError("Cannot inspect the named TEST container")
    data = json.loads(result.stdout)
    identity = validate_container(data)
    print("Verified TEST container: " + json.dumps(data))
    return identity


def provision(value: str) -> dict:
    url = require_manual_url(value)  # Must pass before connecting, even to maintenance DB.
    identity = verify_container()
    maintenance = make_url(url).set(database="postgres")
    engine = create_engine(maintenance, connect_args={"connect_timeout": 5})
    created = False
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            database, version = connection.execute(
                text("SELECT current_database(), current_setting('server_version_num')")
            ).one()
            if database != "postgres" or not 160000 <= int(version) < 170000:
                raise RuntimeError("Unexpected TEST maintenance connection")
            exists = connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": DATABASE}
            )
            if not exists:
                if verify_container() != identity:
                    raise RuntimeError("Container identity changed; stop before database creation")
                # Constant identifier, no input interpolation; no DROP/overwrite path.
                connection.exec_driver_sql("CREATE DATABASE reqforge_gap2c_manual_test")
                created = True
                print("Created previously absent database: " + DATABASE)
    finally:
        engine.dispose()
    if not created:
        print("Database already exists: read-only verification only; NO migration/reset/seed")
        return {"created": False, **verify_database(url)}

    # Only this invocation's newly created, empty database may be migrated.
    target = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with target.connect() as connection:
            if connection.scalar(text("SELECT current_database()")) != DATABASE:
                raise RuntimeError("Actual target database mismatch")
            if inspect(connection).get_table_names(schema="public"):
                raise RuntimeError("New database is not empty; stop without migrating")
    finally:
        target.dispose()
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    settings = Settings(
        _env_file=None,
        database_url=url,
        llm_provider="stub",
        llm_api_key=None,
        app_env="manual-test",
    )
    if verify_container() != identity:
        raise RuntimeError("Container identity changed; stop without migrating")
    # Alembic env.py uses get_settings(); no existing .env/secret values are read.
    with patch("app.core.config.get_settings", return_value=settings):
        command.upgrade(config, REVISION)
    return {"created": True, **verify_database(url)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["inspect", "verify", "provision-new"])
    args = parser.parse_args()
    try:
        if args.action == "inspect":
            verify_container()
            return
        url = require_manual_url(os.environ.get("DATABASE_URL"))
        if args.action == "provision-new":
            report = provision(url)
        else:
            verify_container()
            report = verify_database(url)
        print(json.dumps(report))
    except Exception as error:
        # Known guard messages contain no secret; driver exceptions are never printed.
        if isinstance(error, RuntimeError):
            print(str(error))
        raise SystemExit("Manual TEST preflight/provision stopped; no automatic cleanup") from None


if __name__ == "__main__":
    main()
