"""Isolated Phase2 SQLite Manual profile. No seed, migration or paid provider."""

import json
import os
import socket
from pathlib import Path

PRIVATE = Path("/private/tmp/reqforge-phase2-validation-20261209")
DATABASE = PRIVATE / "manual.sqlite3"
STATE = PRIVATE / "manual-state.json"
PURPOSE = "reqforge-phase2-validation-guidance"
GUIDANCE_INPUT = "Hệ thống phải gửi thông báo nhanh chóng cho người dùng."
PLACEHOLDERS = ("[sự kiện kích hoạt]", "[đối tượng nhận]", "[X giây theo nguồn]")
PROPOSED = (
    "Khi [sự kiện kích hoạt], hệ thống phải gửi thông báo đến [đối tượng nhận] "
    "trong tối đa [X giây theo nguồn]."
)
FIXTURE_NOTICE = "CONTROLLED TEST FIXTURE — không phải đánh giá LLM thật"


def free(port):
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", port))


def prepare():
    import secrets
    from uuid import uuid4

    from sqlalchemy import create_engine

    import app.db.models  # noqa: F401
    from app.db.base import Base

    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if DATABASE.exists() or STATE.exists():
        raise RuntimeError("Existing Manual data must be preserved; use serve, never recreate")
    for port in (18010, 5184):
        free(port)
    engine = create_engine("sqlite+pysqlite:///" + str(DATABASE))
    Base.metadata.create_all(engine)
    engine.dispose()
    STATE.write_text(
        json.dumps(
            {
                "purpose": PURPOSE,
                "instance": str(uuid4()),
                "database": str(DATABASE),
                "inode": DATABASE.stat().st_ino,
            }
        )
    )
    STATE.chmod(0o600)
    secret = PRIVATE / "jwt-secret"
    secret.write_text(secrets.token_urlsafe(48))
    secret.chmod(0o600)
    print("Prepared NEW SQLite Manual schema from current ORM; no Alembic/seed; no protected DB")


def fixture_client():
    from app.ai.client import StubAIClient
    from app.ai.schemas.requirement_validation import RequirementValidationOutput

    class Phase2ValidationFixtureClient(StubAIClient):
        model_name = "phase2-validation-controlled-fixture-v2"

        async def validate_requirement(self, context):
            req = context["requirement"]
            guidance = req["title"].startswith("[PHASE2:GUIDANCE]")
            missing = req["title"].startswith("[PHASE2:NO-SUGGESTION]")
            high = req["title"].startswith("[PHASE2:HIGH]")
            if not (guidance or missing or high):
                return await super().validate_requirement(context)
            # Preserve the ordinary stub's complete, deduplicated evidence allowlist.
            # IRRELEVANT explicitly means this test adapter does not assess semantics.
            base_output = await super().validate_requirement(
                {"needs": [], "feedback": [], **context}
            )
            description = req["description"].strip()
            unresolved = next((value for value in PLACEHOLDERS if value in description), None)
            if guidance and "nhanh chóng" not in description and not unresolved:
                # Outside the controlled ambiguity/template, only the ordinary stub's
                # length check applies. This does not verify BA's sources or semantics.
                output = base_output
                output.intent_preservation = FIXTURE_NOTICE + "; fallback chỉ kiểm tra độ dài"
                output.evidence_strength = "TEST_ONLY"
                for issue in output.issues:
                    issue.confidence = None
                return output
            return RequirementValidationOutput(
                intent_preservation=FIXTURE_NOTICE,
                evidence_strength="TEST_ONLY",
                evidence_assessments=base_output.evidence_assessments,
                review_priority="HIGH",
                issues=[
                    {
                        "type": "MISSING_INFORMATION",
                        "severity": "MEDIUM" if missing else "HIGH",
                        "problematic_text": "nhanh chóng"
                        if "nhanh chóng" in description
                        else unresolved or description,
                        "reason": (
                            "TEST FIXTURE: chưa có tiêu chí đo lường thời gian gửi "
                            "và điều kiện kích hoạt."
                        ),
                        "suggestion": None
                        if missing
                        else (
                            "BA đối chiếu nguồn để xác nhận sự kiện kích hoạt, "
                            "đối tượng nhận và thời gian tối đa."
                        ),
                        "suggested_change": None
                        if missing
                        else (
                            "TEST FIXTURE: giữ nguyên chức năng GỬI thông báo. "
                            "BA cần thay placeholder bằng thông tin được nguồn xác nhận; "
                            "không dùng mẫu này như yêu cầu đã được chấp thuận."
                        ),
                        "suggested_requirement": None if missing else PROPOSED,
                        "confidence": None,
                    }
                ],
            )

    return Phase2ValidationFixtureClient()


def serve():
    from contextlib import asynccontextmanager

    import uvicorn
    from sqlalchemy import create_engine, inspect

    if PRIVATE.resolve() != PRIVATE or DATABASE.resolve() != DATABASE:
        raise RuntimeError("Unexpected Manual path")
    saved = json.loads(STATE.read_text())
    if (
        saved["purpose"] != PURPOSE
        or saved["database"] != str(DATABASE)
        or DATABASE.stat().st_ino != saved["inode"]
    ):
        raise RuntimeError("Manual identity mismatch; no changes performed")
    free(18010)
    url = "sqlite+pysqlite:///" + str(DATABASE)
    os.environ.update(DATABASE_URL=url, LLM_PROVIDER="stub")
    os.chdir(PRIVATE)  # Never read repository .env or production credentials.
    from app.core.config import Settings
    from app.main import create_app

    engine = create_engine(url)
    with engine.connect() as connection:
        if not {"requirements", "requirement_versions", "analysis_runs"} <= set(
            inspect(connection).get_table_names()
        ):
            raise RuntimeError("Incomplete Manual schema; no auto-migration")
    engine.dispose()
    settings = Settings(
        _env_file=None,
        database_url=url,
        llm_provider="stub",
        llm_api_key=None,
        jwt_secret_key=(PRIVATE / "jwt-secret").read_text(),
        cors_origins=["http://127.0.0.1:5184"],
        app_env="test",
        contradiction_llm_enabled=False,
        contradiction_allow_external=False,
    )
    app = create_app(settings)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with original(application):
            client = fixture_client()
            application.state.ai_client = client
            application.state.analysis_dispatcher.ai_client = client
            yield
            await client.close()

    app.router.lifespan_context = lifespan

    @app.get("/__phase2__/identity")
    def identity():
        return {
            "purpose": PURPOSE,
            "instance": saved["instance"],
            "database": str(DATABASE),
            "schema": "current ORM, disposable SQLite; no Alembic migration",
            "provider": type(app.state.ai_client).__name__,
            "model": app.state.ai_client.model_name,
            "external_ai_calls": False,
            "automatic_seed": False,
            "backend_port": 18010,
            "frontend_port": 5184,
        }

    uvicorn.run(app, host="127.0.0.1", port=18010, log_level="info")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "serve"])
    options = parser.parse_args()
    prepare() if options.command == "prepare" else serve()
