from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")

from app.core.config import Settings
from app.db.base import Base
from app.db.session import create_db_engine
from app.main import create_app
from tests.postgres_safety import (
    CLEANUP_ENV,
    authorize_cleanup_target,
    cleanup_disposable_api_database,
    migration_head,
)


@pytest.fixture
def raw_client(tmp_path):
    test_database_url = os.getenv("TEST_DATABASE_URL")
    confirmation = os.getenv(CLEANUP_ENV)
    if test_database_url:
        authorize_cleanup_target(test_database_url, confirmation)
    database_path = tmp_path / "reqforge-test.db"
    settings = Settings(
        database_url=test_database_url or f"sqlite+pysqlite:///{database_path}",
        llm_provider="stub",
        jwt_secret_key="test-signing-secret-for-reqforge-auth",
        cors_origins=[],
        log_level="WARNING",
        analysis_worker_poll_seconds=0.05,
        analysis_max_attempts=1,
    )
    # Finish schema validation/cleanup before lifespan starts the Analysis Worker.
    setup_engine = create_db_engine(settings.database_url)
    try:
        if test_database_url:
            with setup_engine.begin() as connection:
                cleanup_disposable_api_database(
                    connection,
                    database_url=settings.database_url,
                    confirmation=confirmation,
                    expected_revision=migration_head(),
                    metadata=Base.metadata,
                )
        else:
            Base.metadata.create_all(setup_engine)
    finally:
        setup_engine.dispose()

    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(raw_client: TestClient) -> TestClient:
    response = raw_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": "test@example.com",
            "password": "test-password-123",
        },
    )
    assert response.status_code == 201
    raw_client.headers.update(
        {"Authorization": f"Bearer {response.json()['data']['access_token']}"}
    )
    return raw_client
