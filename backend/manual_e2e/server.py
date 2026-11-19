"""Run via python -m manual_e2e.server in a dedicated local TEST process."""

from __future__ import annotations

import json
import os
import secrets
from contextlib import asynccontextmanager
from unittest.mock import patch

import uvicorn

from app.core.config import Settings
from manual_e2e.fixture import ManualMatchingAI
from manual_e2e.safety import require_manual_url, verify_database


def build_app():
    url = require_manual_url(os.environ.get("DATABASE_URL"))
    report = verify_database(url)  # Before importing/starting the application/worker.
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
        database_url=url,
        app_env="manual-test",
        llm_provider="stub",
        llm_api_key=None,
        llm_model=None,
        jwt_secret_key=secrets.token_hex(32),
        cors_origins=["http://127.0.0.1:5174", "http://localhost:5174"],
        public_feedback_base_url="http://127.0.0.1:5174/feedback",
        **policy,
    )
    # app.main has a module-level create_app(). Prevent that import from reading .env.
    # This patch and the AI patch affect only this explicitly launched TEST process.
    with patch("app.core.config.get_settings", return_value=settings):
        from app.main import create_app

    app = create_app(settings)
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def manual_lifespan(app):
        verify_database(url)
        with patch("app.main.create_ai_client", return_value=ManualMatchingAI()):
            async with original_lifespan(app):
                yield

    app.router.lifespan_context = manual_lifespan
    print("Manual Gap 2 backend verified: " + json.dumps(report))
    print("AI adapter: controlled fixture; no real provider. No automatic seed/cleanup.")
    return app


if __name__ == "__main__":
    try:
        application = build_app()
    except Exception:
        # Driver exceptions can include connection details: do not print them or the URL.
        raise SystemExit("Manual TEST preflight failed; check target/schema/credentials") from None
    uvicorn.run(application, host="127.0.0.1", port=18000)
