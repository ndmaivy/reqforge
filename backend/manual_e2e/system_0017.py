"""Isolated Manual0017. Never seed, clean or migrate an existing database."""

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = Path("/private/tmp/reqforge-manual-e2e-0017-deps")
if DEPENDENCIES.is_dir():
    sys.path.insert(0, str(DEPENDENCIES))
sys.path.insert(0, str(ROOT))
CONTAINER = "reqforge-manual-e2e-0017-pgtest"
VOLUME = "reqforge_manual_e2e_0017_pgdata"
DATABASE = "reqforge_manual_e2e_0017"
ROLE = "manual_e2e_0017_test"
PG_PORT, API_PORT, WEB_PORT = 55450, 18004, 5178
IMAGE = "postgres:16-alpine"
PURPOSE = "full-system-manual-e2e-0017"
REVISION = "20261123_0017"
PRIVATE = Path("/private/tmp/reqforge-manual-e2e-0017")
STATE = PRIVATE / "state.json"
JWT_FILE = PRIVATE / "jwt-secret"


def docker(*args, **kwargs):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30, **kwargs)
    if result.returncode:
        raise RuntimeError("Docker operation failed: " + result.stderr.strip()[:300])
    return result.stdout.strip()


def check_ports(ports):
    for port in ports:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))


def verify_container(*, require_running=True):
    saved = json.loads(STATE.read_text())
    template = (
        '{"id":{{json .Id}},"name":{{json .Name}},"image":{{json .Config.Image}},'
        '"running":{{json .State.Running}},"ports":{{json .HostConfig.PortBindings}},'
        '"mounts":{{json .Mounts}},'
        '"purpose":{{json (index .Config.Labels "reqforge.purpose")}}}'
    )
    result = json.loads(docker("inspect", CONTAINER, "--format", template))
    assert result["id"] == saved["container_id"] and result["name"] == "/" + CONTAINER
    assert result["image"] == IMAGE and result["purpose"] == PURPOSE
    if require_running:
        assert result["running"]
    assert result["ports"] == {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(PG_PORT)}]}
    assert len(result["mounts"]) == 1
    mount = result["mounts"][0]
    assert mount["Type"] == "volume" and mount["Name"] == VOLUME
    assert mount["Destination"] == "/var/lib/postgresql/data" and mount["RW"] is True
    assert VOLUME != "feedback-requirements_reqforge_postgres_data"
    assert (
        docker("volume", "inspect", VOLUME, "--format", '{{index .Labels "reqforge.purpose"}}')
        == PURPOSE
    )
    return result


def password():
    verify_container()
    value = docker("exec", CONTAINER, "sh", "-c", 'printf %s "$POSTGRES_PASSWORD"')
    assert value
    return value


def url(database=DATABASE):
    from sqlalchemy.engine import URL

    assert database in {"postgres", DATABASE}
    return URL.create(
        "postgresql+psycopg", username=ROLE, host="127.0.0.1", port=PG_PORT, database=database
    ).render_as_string(hide_password=False)


def engine(database, secret):
    from sqlalchemy import create_engine

    return create_engine(
        url(database),
        connect_args={"password": secret, "hostaddr": "127.0.0.1", "connect_timeout": 5},
    )


def identity(connection, database=DATABASE):
    from sqlalchemy import text

    row = connection.execute(
        text(
            "SELECT current_database(),current_user,current_setting('server_version_num'),"
            "inet_server_port(),(SELECT system_identifier::text FROM pg_control_system())"
        )
    ).one()
    assert (
        row[0] == database and row[1] == ROLE and 160000 <= int(row[2]) < 170000 and row[3] == 5432
    )
    saved = json.loads(STATE.read_text())
    if "cluster_id" in saved:
        assert row[4] == saved["cluster_id"]
    else:
        saved["cluster_id"] = row[4]
        STATE.write_text(json.dumps(saved))
    return {
        "database": row[0],
        "role": row[1],
        "postgres_version_number": row[2],
        "cluster_id": row[4],
        "host": "127.0.0.1",
        "port": PG_PORT,
    }


def verify_schema(connection):
    from sqlalchemy import inspect, text

    import app.db.models  # noqa: F401
    from app.db.base import Base

    inspector = inspect(connection)
    assert set(inspector.get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
    for table in Base.metadata.tables.values():
        assert set(table.c.keys()) <= {item["name"] for item in inspector.get_columns(table.name)}
    triggers = list(
        connection.scalars(
            text(
                "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                "WHERE NOT t.tgisinternal AND t.tgenabled='O'"
            )
        )
    )
    assert {
        "trg_feedback_import_batch_history",
        "trg_requirement_versions_immutable",
        "trg_review_decision_events_append_only",
        "trg_prevent_reviewed_user_need_delete",
        "trg_matching_proposal_immutable",
        "trg_conflict_decision_pair",
        "trg_conflict_review_immutable",
        "trg_feedback_exclusion_immutable",
    } <= set(triggers)
    return {
        "revision": REVISION,
        "tables": len(inspector.get_table_names()),
        "triggers": sorted(triggers),
    }


def counts(connection):
    from sqlalchemy import text

    import app.db.models  # noqa: F401
    from app.db.base import Base

    tables = sorted(Base.metadata.tables)
    return {table: connection.scalar(text(f"SELECT count(*) FROM {table}")) for table in tables}


def verify_dependencies():
    from importlib.metadata import version

    import defusedxml
    import pypdf

    assert Path(defusedxml.__file__).is_relative_to(DEPENDENCIES)
    assert Path(pypdf.__file__).is_relative_to(DEPENDENCIES)
    assert version("pypdf") == "7.1.1" and version("defusedxml") == "0.7.1"


def clean_env(secret):
    for key in list(os.environ):
        if key.startswith(("PG", "LLM_", "OPENAI_", "JWT_")) or key in {
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
            "REQFORGE_ALLOW_TEST_DB_CLEANUP",
            "OPENAI_API_KEY",
            "LLM_API_KEY",
        }:
            os.environ.pop(key, None)
    os.environ.update(
        PGPASSWORD=secret, PGHOSTADDR="127.0.0.1", DATABASE_URL=url(), LLM_PROVIDER="stub"
    )


def settings():
    from app.core.config import Settings

    return Settings(
        _env_file=None,
        database_url=url(),
        app_env="manual-test",
        llm_provider="stub",
        llm_api_key=None,
        llm_model=None,
        jwt_secret_key=JWT_FILE.read_text().strip(),
        cors_origins=[f"http://127.0.0.1:{WEB_PORT}"],
        public_feedback_base_url=f"http://127.0.0.1:{WEB_PORT}/feedback",
        log_level="INFO",
    )


def config():
    from alembic.config import Config

    value = Config(str(ROOT / "alembic.ini"))
    value.set_main_option("script_location", str(ROOT / "alembic"))
    return value


def provision_new():
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect, text

    graph = ScriptDirectory.from_config(config())
    assert graph.get_heads() == [REVISION]
    assert graph.get_revision(REVISION).down_revision == "20261118_0016"
    docker("info", "--format", "{{.ServerVersion}}")
    assert CONTAINER not in docker("ps", "-a", "--format", "{{.Names}}").splitlines(), (
        "Container already exists; do not modify"
    )
    assert VOLUME not in docker("volume", "ls", "--format", "{{.Name}}").splitlines(), (
        "Volume already exists; do not modify"
    )
    assert not PRIVATE.exists(), "Manual private directory exists; do not overwrite"
    check_ports([PG_PORT, API_PORT, WEB_PORT])
    verify_dependencies()
    docker("image", "inspect", IMAGE, "--format", "{{.Id}}")
    PRIVATE.mkdir(mode=0o700)
    with os.fdopen(os.open(JWT_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(secrets.token_urlsafe(48))
    created_volume = docker("volume", "create", "--label", "reqforge.purpose=" + PURPOSE, VOLUME)
    assert created_volume == VOLUME
    secret = secrets.token_urlsafe(40)
    new_id = docker(
        "run",
        "--detach",
        "--pull=never",
        "--name",
        CONTAINER,
        "--label",
        "reqforge.purpose=" + PURPOSE,
        "--publish",
        f"127.0.0.1:{PG_PORT}:5432",
        "--mount",
        f"type=volume,source={VOLUME},target=/var/lib/postgresql/data",
        "--env-file",
        "/dev/stdin",
        IMAGE,
        input=f"POSTGRES_USER={ROLE}\nPOSTGRES_DB=postgres\nPOSTGRES_PASSWORD={secret}\n",
    )
    STATE.write_text(
        json.dumps(
            {
                "container_id": new_id,
                "database": DATABASE,
                "container": CONTAINER,
                "volume": VOLUME,
                "port": PG_PORT,
            }
        )
    )
    print("NEW_CONTAINER " + json.dumps(verify_container()), flush=True)
    maintenance = engine("postgres", secret)
    deadline = time.monotonic() + 45
    tick = Event()
    while True:
        try:
            with maintenance.connect() as connection:
                print("MAINTENANCE " + json.dumps(identity(connection, "postgres")), flush=True)
            break
        except Exception:
            if time.monotonic() >= deadline:
                raise RuntimeError("New TEST database not ready; resources retained") from None
            tick.wait(0.25)
    with maintenance.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        identity(connection, "postgres")
        assert set(connection.scalars(text("SELECT datname FROM pg_database"))) == {
            "postgres",
            "template0",
            "template1",
        }
        verify_container()
        connection.exec_driver_sql("CREATE DATABASE reqforge_manual_e2e_0017")
    maintenance.dispose()
    target = engine(DATABASE, secret)
    with target.connect() as connection:
        print("NEW_DATABASE " + json.dumps(identity(connection)), flush=True)
        assert not inspect(connection).get_table_names()
    clean_env(secret)
    from alembic import command

    app_settings = settings()
    with patch("app.core.config.get_settings", return_value=app_settings):
        command.upgrade(config(), REVISION)
        command.current(config())
    with target.connect() as connection:
        print(
            "VERIFIED "
            + json.dumps(
                {**identity(connection), **verify_schema(connection), "counts": counts(connection)}
            ),
            flush=True,
        )
        assert all(value == 0 for value in counts(connection).values()), (
            "Unexpected data; no cleanup allowed"
        )
    target.dispose()


def verify():
    secret = password()
    target = engine(DATABASE, secret)
    with target.connect() as connection:
        from sqlalchemy import text

        connection.execute(text("SET TRANSACTION READ ONLY"))
        print(
            json.dumps(
                {**identity(connection), **verify_schema(connection), "counts": counts(connection)}
            ),
            flush=True,
        )
    target.dispose()


def serve():
    check_ports([API_PORT])
    verify_dependencies()
    secret = password()
    clean_env(secret)
    verify()
    app_settings = settings()
    # Avoid loading local .env or constructing any app with the production database URL.
    with patch("app.core.config.get_settings", return_value=app_settings):
        from app.main import create_app

        app = create_app(app_settings)
    from app.modules.feedback.contradictions import recognize_intent

    positive = recognize_intent("Cho phép thông báo")
    negative = recognize_intent("Không cho phép thông báo")
    assert positive and negative and positive.signature == negative.signature
    assert positive.evidence.polarity != negative.evidence.polarity
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def guarded_lifespan(instance):
        verify_container()
        preflight_engine = engine(DATABASE, secret)
        try:
            with preflight_engine.connect() as connection:
                identity(connection)
                verify_schema(connection)
        finally:
            preflight_engine.dispose()
        async with original_lifespan(instance):
            with instance.state.engine.connect() as connection:
                result = {**identity(connection), **verify_schema(connection)}
            assert instance.state.engine.url.render_as_string(hide_password=False) == url()
            from app.ai.client import StubAIClient

            assert instance.state.settings.llm_provider == "stub"
            assert type(instance.state.ai_client) is StubAIClient
            assert instance.state.settings.llm_api_key is None
            print("BACKEND_ACTUAL_TARGET " + json.dumps(result), flush=True)
            yield

    app.router.lifespan_context = guarded_lifespan

    @app.get("/__manual-e2e/identity", include_in_schema=False)
    def manual_identity():
        with app.state.engine.connect() as connection:
            return {
                **identity(connection),
                **verify_schema(connection),
                "counts": counts(connection),
                "ai_provider": app.state.settings.llm_provider,
                "ai_client": type(app.state.ai_client).__name__,
                "frontend_origin": f"http://127.0.0.1:{WEB_PORT}",
                "api_port": API_PORT,
                "notification_opposition_rule_loaded": True,
            }

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=API_PORT, log_level="info")


def require_manual_environment():
    for key in (
        "TEST_DATABASE_URL",
        "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
        "REQFORGE_ALLOW_TEST_DB_CLEANUP",
    ):
        if os.environ.get(key):
            raise RuntimeError("Manual mode refuses automated-test database or cleanup settings")


def safe_process_env():
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PG", "LLM_", "OPENAI_", "VITE_", "JWT_"))
        and key
        not in {
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
            "REQFORGE_ALLOW_TEST_DB_CLEANUP",
        }
    }
    environment["PYTHONPATH"] = str(DEPENDENCIES) + os.pathsep + str(ROOT)
    return environment


def http_json(path):
    import urllib.request

    with urllib.request.urlopen(f"http://127.0.0.1:{API_PORT}" + path, timeout=8) as response:
        assert response.status == 200
        return json.load(response)


def verify_running():
    import urllib.error
    import urllib.request

    verify_container()
    current = http_json("/__manual-e2e/identity")
    saved = json.loads(STATE.read_text())
    assert current["database"] == DATABASE and current["port"] == PG_PORT
    assert current["cluster_id"] == saved["cluster_id"] and current["revision"] == REVISION
    assert current["ai_provider"] == "stub" and current["ai_client"] == "StubAIClient"
    assert current["frontend_origin"] == f"http://127.0.0.1:{WEB_PORT}"
    assert current["api_port"] == API_PORT
    assert current["notification_opposition_rule_loaded"] is True
    assert http_json("/health")["status"] == "ok"
    assert http_json("/ready")["status"] == "ready"
    for origin, allowed in [
        (f"http://127.0.0.1:{WEB_PORT}", True),
        ("http://127.0.0.1:5175", False),
        ("http://127.0.0.1:5176", False),
        ("http://127.0.0.1:5177", False),
    ]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{API_PORT}/api/v1/auth/login",
            method="OPTIONS",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                assert allowed and response.status == 200
                assert response.headers["access-control-allow-origin"] == origin
        except urllib.error.HTTPError as error:
            assert not allowed and error.code == 400
            assert error.headers.get("access-control-allow-origin") is None
    origin = f"http://127.0.0.1:{WEB_PORT}"
    for path in ["/login", "/register"]:
        with urllib.request.urlopen(origin + path, timeout=8) as response:
            html = response.read().decode()
            assert response.status == 200 and 'id="root"' in html
    with urllib.request.urlopen(origin + "/src/services/api.ts", timeout=8) as response:
        javascript = response.read().decode()
        assert f"http://127.0.0.1:{API_PORT}" in javascript
        assert "http://127.0.0.1:18001" not in javascript
        assert "http://127.0.0.1:18002" not in javascript
        assert "http://127.0.0.1:18003" not in javascript
        assert "http://127.0.0.1:8000" not in javascript
    print("RUNNING_ENVIRONMENT " + json.dumps(current), flush=True)
    print("PASS: readiness, exact StubAIClient, frontend API binding and CORS", flush=True)


def serve_web():
    check_ports([WEB_PORT])
    verify_container()
    current = http_json("/__manual-e2e/identity")
    saved = json.loads(STATE.read_text())
    assert current["database"] == DATABASE and current["cluster_id"] == saved["cluster_id"]
    assert current["ai_client"] == "StubAIClient" and current["revision"] == REVISION
    environment = safe_process_env()
    environment["VITE_API_BASE_URL"] = f"http://127.0.0.1:{API_PORT}"
    frontend = ROOT.parent / "frontend"
    configuration = PRIVATE / "vite.config.mjs"
    configuration.write_text(
        "import base from " + json.dumps(str(frontend / "vite.config.ts")) + ";\n"
        "export default { ...base, envFile: false, cacheDir: "
        + json.dumps(str(PRIVATE / "vite-cache"))
        + ", server: { host: '127.0.0.1', port: 5178, strictPort: true } };\n"
    )
    os.chdir(frontend)
    os.execvpe(
        "node",
        [
            "node",
            str(frontend / "node_modules/vite/bin/vite.js"),
            "--config",
            str(configuration),
            "--host",
            "127.0.0.1",
            "--port",
            str(WEB_PORT),
            "--strictPort",
        ],
        environment,
    )


def listener(port):
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def process_started(pid):
    result = subprocess.run(
        ["/bin/ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, timeout=5
    )
    return result.stdout.strip() if result.returncode == 0 else None


def assert_owned_process(action, port):
    saved = json.loads(STATE.read_text())
    pid = saved[action + "_pid"]
    assert saved.get(action + "_started") and process_started(pid) == saved[action + "_started"]
    result = subprocess.run(
        ["/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert set(result.stdout.split()) == {str(pid)}, "Port is not owned by this runner's process"
    return pid


def start_database_if_needed():
    result = verify_container(require_running=False)
    if not result["running"]:
        check_ports([PG_PORT])
        # This constant and pinned container/volume identity can never address an old environment.
        docker("start", CONTAINER)
        tick = Event()
        for _ in range(120):
            try:
                verify()
                return
            except Exception:
                tick.wait(0.25)
        raise RuntimeError("New Manual database is not ready; no migration/reset attempted")


def stop_services():
    verify_container(require_running=False)
    # Leave PostgreSQL and its volume in place. Graceful stop, no cleanup/migration.
    for action, port in [("web", WEB_PORT), ("serve", API_PORT)]:
        if not listener(port):
            continue
        pid = assert_owned_process(action, port)
        os.kill(pid, signal.SIGTERM)
        tick = Event()
        for _ in range(120):
            if not listener(port):
                break
            tick.wait(0.25)
        else:
            raise RuntimeError("Service is still stopping; no force kill attempted")
        print("Stopped only new-environment service: " + action, flush=True)


def launch():
    start_database_if_needed()
    verify()
    env = safe_process_env()
    for action, log_name in [("serve", "backend.log"), ("web", "frontend.log")]:
        port = API_PORT if action == "serve" else WEB_PORT
        if listener(port):
            assert_owned_process(action, port)
            if action == "serve":
                current = http_json("/__manual-e2e/identity")
                assert current["database"] == DATABASE and current["revision"] == REVISION
                assert current["ai_client"] == "StubAIClient"
            else:
                verify_running()
            print("Reused healthy new-environment service: " + action, flush=True)
            continue
        check_ports([port])
        with (PRIVATE / log_name).open("ab") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "manual_e2e.system_0017", action],
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        saved = json.loads(STATE.read_text())
        saved[action + "_pid"] = process.pid
        saved[action + "_started"] = process_started(process.pid)
        STATE.write_text(json.dumps(saved))
        deadline = time.monotonic() + 45
        tick = Event()
        while True:
            if process.poll() is not None:
                raise RuntimeError(
                    "New TEST process exited; resources retained, inspect private logs"
                )
            try:
                if action == "serve":
                    current = http_json("/__manual-e2e/identity")
                    assert current["database"] == DATABASE
                    assert current["ai_client"] == "StubAIClient"
                else:
                    verify_running()
                break
            except Exception:
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "New TEST startup not ready; no existing process was changed"
                    ) from None
                tick.wait(0.25)
    print("New Manual services started; no account, Project or Feedback seeded.", flush=True)


if __name__ == "__main__":
    try:
        require_manual_environment()
        action = sys.argv[1]
        if action == "provision-new":
            provision_new()
        elif action == "verify":
            verify()
        elif action == "serve":
            serve()
        elif action == "web":
            serve_web()
        elif action == "launch":
            launch()
        elif action == "stop-services":
            stop_services()
        elif action == "check":
            verify_running()
        else:
            raise RuntimeError("Unknown action; no reset/cleanup commands exist")
    except Exception as exc:
        # Do not log exception strings/URLs: provider/database errors can contain secrets.
        code = getattr(getattr(exc, "orig", None), "sqlstate", None)
        print("STOP " + type(exc).__name__ + " SQLSTATE=" + str(code), flush=True)
        raise SystemExit(1) from None
