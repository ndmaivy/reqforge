"""Independent offline experiment plans; no DB connections or automatic paid execution."""

import asyncio
import hashlib
import json
import time

from app.ai.contradictions import DETECTION_VERSION, PROMPT_VERSION
from app.modules.feedback.contradiction_candidates import RETRIEVAL_VERSION, retrieve_pairs
from app.modules.feedback.hybrid_detection import rule_opposes
from evaluation.retrieval_audit import pools_for


def plan_experiment(rows, method, k):
    from evaluation.contradictions import digest, text_item

    if method not in {"llm_only", "hybrid"}:
        raise ValueError("Collection method must be llm_only or hybrid")
    if not rows or len({r["split"] for r in rows}) != 1:
        raise ValueError("One nonempty evaluation split is required")
    cases = {
        (r["pool_id"], *sorted(text_item(r[f"feedback_{s}"])["id"] for s in ("a", "b"))): r
        for r in rows
    }
    calls = []
    if method == "llm_only":
        calls = [
            {
                "call_id": r["id"],
                "a": r["feedback_a"],
                "b": r["feedback_b"],
                "sample_id": r["id"],
                "sample_sha256": digest(r),
            }
            for r in rows
        ]
    else:
        for pool, items in sorted(pools_for(rows).items()):
            for candidate in retrieve_pairs(list(items.values()), k):
                if rule_opposes(candidate.a, candidate.b):
                    continue
                row = cases.get((pool, candidate.a["id"], candidate.b["id"]))
                # Known labelled pairs preserve dataset A/B orientation; distractors stay canonical.
                a, b = (row["feedback_a"], row["feedback_b"]) if row else (candidate.a, candidate.b)
                fields = ("content", "context", "user_segment")
                calls.append(
                    {
                        "call_id": digest([pool, candidate.a["id"], candidate.b["id"]]),
                        "a": {f: a[f] for f in fields},
                        "b": {f: b[f] for f in fields},
                        "sample_id": row["id"] if row else None,
                        "sample_sha256": digest(row) if row else None,
                        "pool_id": pool,
                        "rank": candidate.rank,
                    }
                )
    return {
        "method": method,
        "retrieval_version": RETRIEVAL_VERSION,
        "k": k,
        "evaluation_ids": [r["id"] for r in rows],
        "calls": calls,
        "planned_calls": len(calls),
        "unlabelled_candidate_calls": sum(c["sample_id"] is None for c in calls),
        "maximum_http_attempts": len(calls) * 4,
        "maximum_output_tokens": len(calls) * 4 * 1800,
        "pricing_note": "Upper bound uses 2 structured attempts x 2 transport attempts. "
        "Prompt tokens, billing for failures and USD remain unknown.",
    }


def telemetry(calls, elapsed_ms, planning_ms):
    attempted = [c for c in calls.values() if c["attempted"]]
    values = {}
    for field in ("prompt_tokens", "completion_tokens", "provider_requests"):
        values[field] = (
            sum(c[field] for c in attempted)
            if all(c.get(field) is not None for c in attempted)
            else None
        )
    return {
        **values,
        "wall_latency_ms": elapsed_ms,
        "planning_latency_ms": planning_ms,
        "attempted_pair_calls": len(attempted),
        "not_attempted_budget": sum(not c["attempted"] for c in calls.values()),
        "unlabelled_attempted_calls": sum(c["sample_id"] is None for c in attempted),
        "failed_pair_calls": sum(bool(c["error_code"]) for c in attempted),
    }


async def collect_experiment(rows, args):
    from app.ai.client import StubAIClient, create_ai_client
    from app.core.config import Settings

    started = time.monotonic()
    method = "llm_only" if args.method == "all" else args.method
    plan = plan_experiment(rows, method, args.k)
    planning_ms = (time.monotonic() - started) * 1000
    if plan["planned_calls"] > args.max_pairs:
        raise ValueError("Planned calls (including unlabelled candidates) exceed --max-pairs")
    if any(
        len(call[side][field]) > 3000
        for call in plan["calls"]
        for side in ("a", "b")
        for field in ("content", "context", "user_segment")
    ):
        raise ValueError("Source exceeds text bound; no requests made")
    common = {
        "adapter": args.adapter,
        "method": method,
        "split": args.split,
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "evaluation_ids": plan["evaluation_ids"],
        "plan": plan,
    }
    if args.dry_run:
        args.output.write_text(
            json.dumps(
                {**common, "status": "DRY_RUN_NO_PROVIDER_CREATED", "predictions": {}, "calls": {}},
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    if args.adapter == "configured":
        if not (args.allow_paid and args.allow_external):
            raise ValueError("External collection needs --allow-paid and --allow-external")
        if any(row["label_status"] != "CONFIRMED" for row in rows):
            raise ValueError("Confirm the complete split before a paid experiment")
        settings = Settings(
            _env_file=None, database_url="sqlite+pysqlite:///:memory:", llm_max_retries=1
        )
        if settings.llm_provider.lower() == "stub":
            raise ValueError("Configure LLM_PROVIDER, LLM_MODEL and LLM_API_KEY explicitly")
        ai = create_ai_client(settings)
    else:
        ai = StubAIClient()
    predictions, calls = {}, {}
    deadline = started + args.total_timeout
    try:
        for call in plan["calls"]:
            call_started = time.monotonic()
            result = {
                "sample_sha256": call["sample_sha256"],
                "sample_id": call["sample_id"],
                "prompt_version": PROMPT_VERSION,
                "detection_version": DETECTION_VERSION,
                "model": ai.model_name,
                "judgment": None,
                "error_code": None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "provider_requests": None,
                "attempted": False,
            }
            if call_started >= deadline:
                result["error_code"] = "RUN_BUDGET_EXHAUSTED"
            else:
                result["attempted"] = True
                try:
                    completion = await asyncio.wait_for(
                        ai.classify_contradiction(
                            {
                                "a": call["a"],
                                "b": call["b"],
                            }
                        ),
                        min(args.timeout, deadline - call_started),
                    )
                    completion.judgment.verify_quotes(call["a"]["content"], call["b"]["content"])
                    result.update(completion.model_dump())
                except TimeoutError:
                    result["error_code"] = "DETECTION_TIMEOUT"
                except Exception:
                    result["error_code"] = "PROVIDER_OR_OUTPUT_FAILURE"
            result["latency_ms"] = round((time.monotonic() - call_started) * 1000, 3)
            calls[call["call_id"]] = result
            if call["sample_id"] is not None:
                predictions[call["sample_id"]] = result
            args.output.write_text(
                json.dumps(
                    {
                        **common,
                        "status": "COLLECTED"
                        if len(calls) == len(plan["calls"])
                        else "IN_PROGRESS",
                        "predictions": predictions,
                        "calls": calls,
                        "telemetry": telemetry(
                            calls, (time.monotonic() - started) * 1000, planning_ms
                        ),
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
        if not calls:
            args.output.write_text(
                json.dumps(
                    {
                        **common,
                        "status": "COLLECTED",
                        "predictions": {},
                        "calls": {},
                        "telemetry": telemetry(
                            {}, (time.monotonic() - started) * 1000, planning_ms
                        ),
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
    finally:
        await ai.close()
