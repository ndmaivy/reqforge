"""Guarded Phase-1 Manual server: existing NEW isolated database only; never migrate/seed.

The environment/secret file is provisioned outside the repository. This runner refuses
all old Manual/production targets and requires local OCR components for the scan demo.
"""

import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path("/private/tmp/reqforge-sources-20261208")


def main():
    import shutil
    import subprocess

    import uvicorn

    from app.core.config import Settings

    url = make_url(os.environ["DATABASE_URL"])
    if (
        os.environ.get("REQFORGE_SOURCE_MANUAL") != "PHASE1_NEW_MANUAL_ONLY"
        or url.database != "reqforge_sources_manual_test"
        or url.username != "sources_test"
        or url.host not in {"127.0.0.1", "host.docker.internal"}
        or url.port != 55453
        or os.environ.get("LLM_PROVIDER") != "stub"
    ):
        raise RuntimeError("Refusing non-Phase-1 Manual target")
    engine = create_engine(url)
    with engine.connect() as connection:
        if connection.scalar(text("SELECT current_database()")) != url.database:
            raise RuntimeError("Unexpected actual database")
        if connection.scalar(text("SELECT version_num FROM alembic_version")) != "20261208_0019":
            raise RuntimeError(
                "Manual database requires preverified revision 0019; no auto-migration"
            )
    engine.dispose()
    if not shutil.which("tesseract"):
        raise RuntimeError("Local Tesseract is required for the OCR Manual profile")
    languages = subprocess.run(
        ["tesseract", "--list-langs"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    if not {"vie", "eng"} <= set(languages):
        raise RuntimeError("vie/eng language data is missing")
    settings = Settings(
        _env_file=None,
        database_url=url.render_as_string(hide_password=False),
        llm_provider="stub",
        llm_api_key=None,
        llm_model=None,
        jwt_secret_key=os.environ["JWT_SECRET_KEY"],
        app_env="test",
        cors_origins=["http://127.0.0.1:5183"],
        import_pdf_ocr_enabled=True,
        contradiction_llm_enabled=False,
        contradiction_allow_external=False,
    )
    from app.main import create_app

    app = create_app(settings)

    # Capture code objects loaded by THIS server, not a later exec interpreter or
    # a bind-mounted file that may have changed while the server kept running.
    import hashlib
    import marshal
    from datetime import UTC, datetime

    from app.modules.feedback import import_preview

    runtime = {
        "pid": os.getpid(),
        "loaded_at": datetime.now(UTC).isoformat(),
        "module_file": import_preview.__file__,
        "source_sha256_at_startup": hashlib.sha256(
            Path(import_preview.__file__).read_bytes()
        ).hexdigest(),
        "rows_digest_version": import_preview.ROWS_DIGEST_VERSION,
        "preview_code_sha256": hashlib.sha256(
            marshal.dumps(import_preview.ImportPreviewService.preview.__code__)
        ).hexdigest(),
        "confirm_code_sha256": hashlib.sha256(
            marshal.dumps(import_preview.ImportPreviewService.confirm.__code__)
        ).hexdigest(),
    }

    @app.get("/manual-identity")
    def identity():
        return {
            "profile": "source-documents-phase1",
            "database": url.database,
            "postgres_port": url.port,
            "revision": "20261208_0019",
            "provider": "StubAIClient",
            "ocr": "local-tesseract-vie-eng",
            "automatic_seed": False,
            "import_preview_runtime": runtime,
            "protected_database": False,
        }

    uvicorn.run(
        app,
        host="0.0.0.0" if url.host == "host.docker.internal" else "127.0.0.1",
        port=18009,
        log_level="info",
    )


if __name__ == "__main__":
    main()
