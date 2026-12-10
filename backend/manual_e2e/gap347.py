"""Opt-in disposable SQLite environment. Never addresses a PostgreSQL database."""

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path("/private/tmp/reqforge-gap347-20261201")
DEPENDENCIES = Path("/private/tmp/reqforge-gap347-deps")
STATE = PRIVATE / "state.json"
DB = PRIVATE / "gap347.sqlite3"
sys.path[:0] = [str(DEPENDENCIES), str(ROOT)]


def state():
    value = json.loads(STATE.read_text())
    from manual_e2e.gap347_scenarios import PURPOSE

    assert value["purpose"] == PURPOSE and value["database"] == str(DB)
    assert PRIVATE.resolve() == PRIVATE and DB.resolve() == DB
    assert DB.is_file() and DB.stat().st_ino == value["database_inode"]
    assert 18006 <= value["api_port"] < 18100 and 5180 <= value["web_port"] < 5200
    return value


def safe_env():
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PG", "LLM_", "OPENAI_", "JWT_", "VITE_", "CONTRADICTION_"))
        and k
        not in {
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "REQFORGE_ALLOW_TEST_DB_CLEANUP",
            "REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL",
        }
    }
    environment["PYTHONPATH"] = str(DEPENDENCIES) + os.pathsep + str(ROOT)
    return environment


def free(port):
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def prepare():
    assert not PRIVATE.exists(), "Existing fixture data must be retained; use launch/check"
    assert DEPENDENCIES.is_dir(), "Install parser dependencies in the isolated TEST directory"
    ports = next(
        ((18006 + i, 5180 + i) for i in range(10) if free(18006 + i) and free(5180 + i)), None
    )
    assert ports is not None, "No isolated ports available"
    from sqlalchemy import create_engine

    import app.db.models  # noqa: F401
    from app.db.base import Base
    from manual_e2e.gap347_scenarios import PURPOSE

    PRIVATE.mkdir(mode=0o700)
    engine = create_engine("sqlite+pysqlite:///" + str(DB))
    assert not DB.exists()
    Base.metadata.create_all(engine)
    engine.dispose()
    (PRIVATE / "jwt-secret").write_text(secrets.token_urlsafe(48))
    (PRIVATE / "jwt-secret").chmod(0o600)
    STATE.write_text(
        json.dumps(
            {
                "purpose": PURPOSE,
                "instance": str(uuid4()),
                "database": str(DB),
                "database_inode": DB.stat().st_ino,
                "api_port": ports[0],
                "web_port": ports[1],
            }
        )
    )
    print("Prepared only private SQLite fixture; no migration or PostgreSQL connection.")


def serve():
    saved = state()
    assert free(saved["api_port"]), "Fixture API port is occupied"
    environment = safe_env()
    os.environ.clear()
    os.environ.update(environment)
    from app.core.config import Settings
    from manual_e2e.gap347_scenarios import PURPOSE, Gap347FixtureClient

    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///" + str(DB),
        app_env="gap347-disposable-fixture",
        llm_provider="stub",
        llm_api_key=None,
        jwt_secret_key=(PRIVATE / "jwt-secret").read_text(),
        cors_origins=[f"http://127.0.0.1:{saved['web_port']}"],
        contradiction_llm_enabled=False,
        contradiction_allow_external=False,
        analysis_worker_poll_seconds=0.1,
        log_level="WARNING",
    )
    with patch("app.core.config.get_settings", return_value=settings):
        from app.main import create_app

        app = create_app(settings)

    @app.get("/__gap347__/identity", include_in_schema=False)
    def identity():
        state()
        assert str(app.state.engine.url.database) == str(DB)
        assert type(app.state.ai_client) is Gap347FixtureClient
        return {
            "purpose": PURPOSE,
            "instance": saved["instance"],
            "database_kind": "private-sqlite",
            "database_path": str(DB),
            "schema": "current ORM; no Alembic migration performed",
            "provider_class": type(app.state.ai_client).__name__,
            "model": app.state.ai_client.model_name,
            "external_ai_calls": False,
            "api_port": saved["api_port"],
            "web_port": saved["web_port"],
        }

    import uvicorn

    with patch("app.main.create_ai_client", return_value=Gap347FixtureClient()):
        uvicorn.run(app, host="127.0.0.1", port=saved["api_port"], log_level="warning")


def request(path):
    import httpx

    saved = state()
    response = httpx.get(f"http://127.0.0.1:{saved['api_port']}" + path, timeout=3)
    response.raise_for_status()
    return response.json()


def web():
    saved = state()
    identity = request("/__gap347__/identity")
    assert identity["instance"] == saved["instance"]
    assert free(saved["web_port"])
    frontend = ROOT.parent / "frontend"
    configuration = PRIVATE / "vite.config.mjs"
    configuration.write_text(
        "import base from "
        + json.dumps(str(frontend / "vite.config.ts"))
        + ";\nexport default {...base,envFile:false,cacheDir:"
        + json.dumps(str(PRIVATE / "vite-cache"))
        + ",server:{host:'127.0.0.1',port:"
        + str(saved["web_port"])
        + ",strictPort:true}};\n"
    )
    environment = safe_env()
    environment["VITE_API_BASE_URL"] = f"http://127.0.0.1:{saved['api_port']}"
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
            str(saved["web_port"]),
            "--strictPort",
        ],
        environment,
    )


def started(pid):
    return subprocess.check_output(["ps", "-p", str(pid), "-o", "lstart="], text=True).strip()


def launch():
    saved = state()
    environment = safe_env()
    for action in ("serve", "web"):
        port = saved["api_port" if action == "serve" else "web_port"]
        if not free(port):
            assert started(saved[action + "_pid"]) == saved[action + "_started"]
            assert request("/__gap347__/identity")["instance"] == saved["instance"]
            continue
        with (PRIVATE / (action + ".log")).open("ab") as log:
            child = subprocess.Popen(
                [sys.executable, "-m", "manual_e2e.gap347", action],
                cwd=ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        saved[action + "_pid"] = child.pid
        saved[action + "_started"] = started(child.pid)
        STATE.write_text(json.dumps(saved))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            assert child.poll() is None, "Fixture process exited; inspect private log"
            try:
                if action == "serve":
                    assert request("/__gap347__/identity")["instance"] == saved["instance"]
                else:
                    import httpx

                    assert httpx.get(f"http://127.0.0.1:{port}/login", timeout=2).status_code == 200
                break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Fixture service not ready; retained without restart/cleanup")
    print(
        json.dumps(
            {
                "frontend": f"http://127.0.0.1:{saved['web_port']}/login",
                "backend": f"http://127.0.0.1:{saved['api_port']}",
            }
        )
    )


def seed():
    saved = state()
    assert request("/__gap347__/identity")["instance"] == saved["instance"]
    receipt = PRIVATE / "scenarios.json"
    if receipt.exists():
        print("Existing fixture scenarios retained; no business requests sent.")
        return
    assert not (PRIVATE / "seed-started").exists(), (
        "Interrupted seed: inspect existing data, do not replay"
    )
    (PRIVATE / "seed-started").write_text(
        "API-only seed started; never reset or replay partial state"
    )
    import httpx

    from manual_e2e.gap347_scenarios import data, seed_scenarios

    with httpx.Client(base_url=f"http://127.0.0.1:{saved['api_port']}", timeout=10) as client:
        credentials = {
            "email": "gap347-owner@example.test",
            "password": secrets.token_urlsafe(20),
            "full_name": "GAP347 TEST Owner",
        }
        login_file = PRIVATE / "login.json"
        with os.fdopen(os.open(login_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(credentials, f)
        account = data(client.post("/api/v1/auth/register", json=credentials), 201)
        client.headers["Authorization"] = "Bearer " + account["access_token"]
        scenarios = seed_scenarios(client, saved["instance"])
        receipt.write_text(json.dumps(scenarios, indent=2))
    print("API-only TEST scenarios ready. Credentials kept in private login.json; no token saved.")


def check():
    saved = state()
    identity = request("/__gap347__/identity")
    assert identity["instance"] == saved["instance"]
    assert request("/health")["status"] == "ok" and request("/ready")["status"] == "ready"
    import httpx

    javascript = httpx.get(
        f"http://127.0.0.1:{saved['web_port']}/src/services/api.ts", timeout=3
    ).text
    assert f"http://127.0.0.1:{saved['api_port']}" in javascript
    assert "http://127.0.0.1:18003" not in javascript and "http://127.0.0.1:18004" not in javascript
    print(json.dumps(identity))


def stop():
    saved = state()
    for action, key in (("web", "web_port"), ("serve", "api_port")):
        if free(saved[key]):
            continue
        pid = saved[action + "_pid"]
        assert started(pid) == saved[action + "_started"]
        owners = subprocess.check_output(
            ["lsof", "-nP", f"-iTCP:{saved[key]}", "-sTCP:LISTEN", "-t"], text=True
        ).split()
        assert set(owners) == {str(pid)}
        os.kill(pid, signal.SIGTERM)
    print("Stopped only disposable Gap347 services; SQLite fixture data retained.")


if __name__ == "__main__":
    try:
        actions = {
            "prepare": prepare,
            "serve": serve,
            "web": web,
            "launch": launch,
            "seed": seed,
            "check": check,
            "stop-services": stop,
        }
        actions[sys.argv[1]]()
    except Exception as exc:
        print("STOP " + type(exc).__name__ + "; data retained; no protected environment changed")
        raise SystemExit(1) from None
