"""Launch only the existing Phase2 profile; verify its actual client in memory once."""

import hashlib
import json
import os
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path

import uvicorn

ROOT = Path("/private/tmp/reqforge-phase2-validation-20261209")
REAL_RUN = uvicorn.run


def run_verified(app, *args, **kwargs):
    assert kwargs.get("host") == "127.0.0.1" and kwargs.get("port") == 18010
    existing_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def verified_lifespan(application):
        async with existing_lifespan(application):
            from app.ai.client import StubAIClient
            from manual_e2e.phase2_validation import GUIDANCE_INPUT

            client = application.state.ai_client
            assert isinstance(client, StubAIClient)
            assert type(client).__name__ == "Phase2ValidationFixtureClient"
            assert client.model_name == "phase2-validation-controlled-fixture-v2"
            assert application.state.analysis_dispatcher.ai_client is client
            settings = application.state.settings
            assert settings.llm_provider == "stub" and settings.llm_api_key is None
            assert settings.database_url == "sqlite+pysqlite:///" + str(ROOT / "manual.sqlite3")
            context = {
                "requirement": {
                    "title": "[PHASE2:GUIDANCE] In-memory startup check",
                    "description": GUIDANCE_INPUT,
                },
                "needs": [],
                "feedback": [],
                "grouping_evidence": [{"feedback_id": "11111111-1111-4111-8111-111111111111"}],
                "validation_evidence_candidates": [
                    {"feedback_id": "22222222-2222-4222-8222-222222222222"},
                    {"feedback_id": "11111111-1111-4111-8111-111111111111"},
                ],
            }
            original_context = deepcopy(context)
            # Direct pure fixture call only: no dispatcher/service/session or persistence.
            output = await client.validate_requirement(context)
            assert context == original_context
            assert {str(item.feedback_id) for item in output.evidence_assessments} == {
                "11111111-1111-4111-8111-111111111111",
                "22222222-2222-4222-8222-222222222222",
            }
            assert len(output.evidence_assessments) == 2
            assert all(item.relation.value == "IRRELEVANT" for item in output.evidence_assessments)
            assert all(
                "does not assess semantic evidence" in item.rationale
                for item in output.evidence_assessments
            )
            assert output.issues[0].problematic_text == "nhanh chóng"
            assert output.issues[0].confidence is None
            assert "TEST FIXTURE" in output.intent_preservation
            source = Path(client.validate_requirement.__func__.__code__.co_filename)
            proof = {
                "pid": os.getpid(),
                "provider": type(client).__name__,
                "model": client.model_name,
                "same_client_in_dispatcher": True,
                "evidence_bugfix_runtime": "PASS",
                "probe_only_in_memory": True,
                "unique_assessment_count": 2,
                "relations": ["IRRELEVANT"],
                "input_unchanged": True,
                "manual_validation_run_created": False,
                "external_ai_calls": False,
                "loaded_method_source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            }
            target = ROOT / "restart-evidence-runtime-probe-20261210.json"
            target.write_text(json.dumps(proof, indent=2))
            target.chmod(0o600)
            print("PHASE2_EVIDENCE_RUNTIME_PROBE " + json.dumps(proof), flush=True)
            yield

    app.router.lifespan_context = verified_lifespan
    return REAL_RUN(app, *args, **kwargs)


def main():
    from manual_e2e.phase2_validation import serve

    uvicorn.run = run_verified
    serve()  # Existing guarded DB only; never prepare/seed/migrate.


if __name__ == "__main__":
    main()
