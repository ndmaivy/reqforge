import asyncio
import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai.contradictions import ContradictionCompletion, ContradictionJudgment
from evaluation.contradictions import (
    DEFAULT_DATASET,
    evaluate,
    import_reviews,
    main,
    metrics,
    read_dataset,
)
from evaluation.experiments import collect_experiment
from evaluation.retrieval_audit import audit_retrieval, experiment_pairs, write_audit
from evaluation.review_pack import write_pack


def development():
    return [r for r in read_dataset(DEFAULT_DATASET) if r["split"] == "development"]


def args(tmp_path, **changes):
    values = dict(
        method="llm_only",
        k=10,
        max_pairs=200,
        dataset=DEFAULT_DATASET,
        adapter="stub",
        split="development",
        dry_run=False,
        allow_paid=False,
        allow_external=False,
        timeout=1,
        total_timeout=30,
        output=tmp_path / "cache.json",
    )
    return SimpleNamespace(**(values | changes))


def test_complete_168_140_reconciliation_and_every_denominator():
    report, records = evaluate(development(), provisional=True)
    cohort = report["sample_accounting"]
    assert cohort["selected_samples"] == 168
    assert cohort["truth_counts"] == {"CONTRADICTS": 56, "NO_CONFLICT": 84, "UNCERTAIN": 28}
    assert cohort["binary_eligible"] == 140
    excluded = cohort["binary_excluded"]
    assert len(excluded) == len({r["id"] for r in excluded}) == 28
    assert all("-insufficient_information-" in r["id"] for r in excluded)
    assert cohort["unknown_truth_labels"] == 0
    assert cohort["missing_human_labels"] == 168
    assert not cohort["official_annotation_eligible"]
    rule = report["summary"]["rule"]
    assert rule["fractions"]["precision"] == {"numerator": 6, "denominator": 6, "value": 1}
    assert rule["fractions"]["recall"]["denominator"] == 56
    assert rule["fractions"]["f1"]["numerator"] == 12
    assert rule["fractions"]["f1"]["denominator"] == 62
    assert rule["fractions"]["accuracy"]["numerator"] == 90
    assert rule["fractions"]["accuracy"]["denominator"] == 140
    assert rule["fractions"]["binary_coverage"]["denominator"] == 140
    assert rule["fractions"]["decision_coverage_all_samples"]["denominator"] == 168
    assert rule["abstain"] == 50 + 84 + 28
    assert rule["abstention_reasons"]["skipped"] == rule["errors"] == 0
    assert report["candidate_recall_fraction"] == {"numerator": 28, "denominator": 56}
    assert len([r for r in records if r["method"] == "rule"]) == 168


@pytest.mark.parametrize(
    "truth,prediction", [("UNKNOWN", "ABSTAIN"), (None, "NO_CONFLICT"), ("NO_CONFLICT", "UNKNOWN")]
)
def test_unknown_never_silently_turns_into_true_negative(truth, prediction):
    with pytest.raises(ValueError, match="Unknown"):
        metrics([{"truth": truth, "prediction": prediction}])


def test_missing_experiment_is_not_model_uncertainty_or_provider_failure():
    report, _ = evaluate(development(), provisional=True)
    llm = report["summary"]["llm_only"]
    assert llm["experiment_status"] == "NOT_RUN"
    assert llm["abstain"] is None and llm["precision"] is None and llm["fractions"] is None
    assert llm["errors"] == 0
    assert llm["abstention_reasons"]["model_uncertain"] == 0
    assert llm["abstention_reasons"]["missing_predictions"] == 168


def test_blind_review_pack_keeps_all_sources_and_never_fills_labels(tmp_path):
    original = DEFAULT_DATASET.read_bytes()
    rows = read_dataset(DEFAULT_DATASET)
    destination = tmp_path / "review"
    write_pack(rows, DEFAULT_DATASET, destination)
    for split, count in [("development", 168), ("test", 72)]:
        with (destination / f"{split}_blind_review.csv").open(encoding="utf-8-sig") as f:
            exported = list(csv.DictReader(f))
        assert len(exported) == count
        for row in exported:
            source = next(r for r in rows if r["id"] == row["id"])
            assert row["feedback_a"] == source["feedback_a"]["content"]
            assert row["context_b"] == source["feedback_b"]["context"]
            assert row["group"] == source["group"] and row["split"] == source["split"]
            assert "proposed_label" not in row
            assert row["label"] == row["reviewer"] == row["review_confidence"] == ""
    assert original == DEFAULT_DATASET.read_bytes()
    with pytest.raises(ValueError, match="overwrite"):
        write_pack(rows, DEFAULT_DATASET, destination)


def test_confidence_and_reason_import_without_changing_source_or_test_assignment(tmp_path):
    rows = read_dataset(DEFAULT_DATASET)
    destination = tmp_path / "review"
    write_pack(rows, DEFAULT_DATASET, destination)
    path = destination / "development_blind_review.csv"
    with path.open(encoding="utf-8-sig") as f:
        review = list(csv.DictReader(f))
    review[0].update(
        label="UNCERTAIN",
        reviewer="Human fixture only",
        reviewed_at="2026-11-30T11:00:00+07:00",
        review_explanation="Scope remains unresolved",
        review_confidence="HIGH",
    )

    def write():
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(review[0]))
            writer.writeheader()
            writer.writerows(review)

    write()
    out = tmp_path / "reviewed.jsonl"
    import_reviews(DEFAULT_DATASET, path, out)
    reviewed = read_dataset(out)
    assert reviewed[0]["label"] == "UNCERTAIN" and reviewed[0]["review_confidence"] == "HIGH"
    assert {r["id"]: r["split"] for r in rows} == {r["id"]: r["split"] for r in reviewed}
    with pytest.raises(ValueError, match="overwrite"):
        import_reviews(DEFAULT_DATASET, path, out)
    review[0]["split"] = "test"
    write()
    with pytest.raises(ValueError, match="changed source"):
        import_reviews(DEFAULT_DATASET, path, tmp_path / "bad.jsonl")
    review[0]["split"], review[0]["review_confidence"] = "development", "0.99"
    write()
    with pytest.raises(ValueError, match="confidence"):
        import_reviews(DEFAULT_DATASET, path, tmp_path / "bad.jsonl")


def test_retrieval_audit_measures_misses_and_experiments_without_runtime_change():
    runtime = Path("app/modules/feedback/contradiction_candidates.py")
    before = hashlib.sha256(runtime.read_bytes()).hexdigest()
    report, missed = audit_retrieval(development())
    assert len(missed) == 28 and {r["group"] for r in missed} == {"indirect"}
    assert report["missing_context_count"] == report["different_context_count"] == 0
    assert report["experiments"]["runtime_v1@10"]["numerator"] == 28
    assert report["experiments"]["scope_diversity_dev_v1@10"]["denominator"] == 56
    assert report["runtime_changed"] is False
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == before


def test_retrieval_test_split_is_rejected_before_scoring(tmp_path, monkeypatch):
    rows = [deepcopy(development()[0])]
    rows[0]["split"] = "test"

    def forbidden(*args, **kwargs):
        raise AssertionError("Must not evaluate test to improve retrieval")

    monkeypatch.setattr("evaluation.contradictions.evaluate", forbidden)
    with pytest.raises(ValueError, match="development-only"):
        write_audit(rows, DEFAULT_DATASET, tmp_path / "audit", True)
    with pytest.raises(ValueError, match="development-only"):
        audit_retrieval(rows)


def test_experimental_retrieval_is_canonical_bounded_and_independent_of_input_order():
    from evaluation.retrieval_audit import pools_for

    items = list(next(iter(pools_for(development()).values())).values())
    for variant in ("runtime_v1", "content_only", "scope_diversity_dev_v1"):
        a = experiment_pairs(items, 10, variant)
        assert len(a) <= 10
        assert a == experiment_pairs(list(reversed(items)), 10, variant)
        assert len({(c.a["id"], c.b["id"]) for c in a}) == len(a)
        assert all(c.a["id"] < c.b["id"] for c in a)


def test_dry_run_does_not_construct_provider_and_budgets_all_candidate_calls(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No real provider construction")

    monkeypatch.setattr("app.ai.client.create_ai_client", forbidden)
    rows = development()
    settings = args(tmp_path, method="hybrid", adapter="configured", dry_run=True)
    asyncio.run(collect_experiment(rows, settings))
    result = json.loads(settings.output.read_text())
    assert result["status"] == "DRY_RUN_NO_PROVIDER_CREATED"
    assert result["plan"]["unlabelled_candidate_calls"] > 0
    assert result["plan"]["planned_calls"] == len(result["plan"]["calls"])
    assert result["predictions"] == {}
    settings.max_pairs = 1
    with pytest.raises(ValueError, match="including unlabelled"):
        asyncio.run(collect_experiment(rows, settings))


def test_paid_collection_requires_optins_and_complete_human_annotation(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No paid provider construction")

    monkeypatch.setattr("app.ai.client.create_ai_client", forbidden)
    settings = args(tmp_path, adapter="configured")
    with pytest.raises(ValueError, match="allow-paid"):
        asyncio.run(collect_experiment(development(), settings))
    settings.allow_paid = settings.allow_external = True
    with pytest.raises(ValueError, match="Confirm the complete split"):
        asyncio.run(collect_experiment(development(), settings))


def test_independent_method_cohorts_and_accounting_include_unlabelled_candidates(
    tmp_path, monkeypatch
):
    class Fake:
        model_name = "fixture-only-not-real-model"

        async def classify_contradiction(self, context):
            return ContradictionCompletion(
                judgment=ContradictionJudgment(
                    relation="UNCERTAIN",
                    explanation="Deterministic plumbing test only",
                    opposition="",
                    evidence_a=[context["a"]["content"]],
                    evidence_b=[context["b"]["content"]],
                    assumptions=[],
                ),
                prompt_tokens=5,
                completion_tokens=3,
                provider_requests=1,
            )

        async def close(self):
            pass

    monkeypatch.setattr("app.ai.client.StubAIClient", Fake)
    rows = development()
    caches = {}
    for method in ("llm_only", "hybrid"):
        settings = args(tmp_path, method=method, output=tmp_path / f"{method}.json")
        asyncio.run(collect_experiment(rows, settings))
        caches[method] = json.loads(settings.output.read_text())
    assert caches["llm_only"]["evaluation_ids"] == caches["hybrid"]["evaluation_ids"]
    report, records = evaluate(
        rows,
        caches["llm_only"]["predictions"],
        provisional=True,
        hybrid_predictions=caches["hybrid"]["predictions"],
        metadata=caches,
        input_rate=1,
        output_rate=2,
    )
    for method in ("rule", "llm_only", "hybrid"):
        assert {r["id"] for r in records if r["method"] == method} == set(report["evaluation_ids"])
    hybrid = report["summary"]["hybrid"]
    assert hybrid["experiment_status"] == "STUB_PLUMBING_ONLY"
    assert hybrid["independently_timed"]
    total = len(caches["hybrid"]["calls"])
    assert hybrid["prompt_tokens"] == 5 * total
    assert hybrid["completion_tokens"] == 3 * total
    assert hybrid["estimated_usd"] == pytest.approx(11 * total / 1_000_000)
    assert hybrid["telemetry_all_calls"]["unlabelled_attempted_calls"] > 0
    assert hybrid["telemetry_all_calls"]["attempted_pair_calls"] == total
    assert report["summary"]["llm_only"]["abstain"] == 168
    assert report["summary"]["llm_only"]["errors"] == 0


def test_rule_can_be_evaluated_alone_and_reused_llm_cache_is_not_independently_timed():
    report, records = evaluate(development(), provisional=True, methods=["rule"])
    assert set(report["summary"]) == {"rule"} and len(records) == 168
    assert report["summary"]["rule"]["experiment_status"] == "RULE_EXECUTED"


def test_cli_rejects_nan_and_dry_run_is_not_an_experiment(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "evaluation",
            "evaluate",
            "--input-usd-per-million",
            "nan",
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    with pytest.raises(SystemExit):
        main()
    settings = args(tmp_path, dry_run=True)
    asyncio.run(collect_experiment(development(), settings))
    monkeypatch.setattr(
        "sys.argv",
        [
            "evaluation",
            "evaluate",
            "--allow-provisional",
            "--predictions",
            str(settings.output),
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    with pytest.raises(SystemExit):
        main()


def test_budget_skips_are_distinct_from_model_uncertain_and_provider_errors(tmp_path):
    settings = args(tmp_path, total_timeout=0.000001)
    asyncio.run(collect_experiment(development(), settings))
    cache = json.loads(settings.output.read_text())
    assert cache["telemetry"]["attempted_pair_calls"] == 0
    report, _ = evaluate(
        development(),
        cache["predictions"],
        provisional=True,
        methods=["llm_only"],
        metadata={"llm_only": cache},
    )
    result = report["summary"]["llm_only"]
    assert result["abstention_reasons"]["skipped"] == 168
    assert result["abstention_reasons"]["model_uncertain"] == result["errors"] == 0


def test_cli_independent_cache_roundtrip_and_frozen_retrieval_plan(tmp_path, monkeypatch):
    rows = development()[:2]
    dataset = tmp_path / "cohort.jsonl"
    dataset.write_text("".join(json.dumps(row) + "\n" for row in rows))
    caches = {}
    for method in ("llm_only", "hybrid"):
        out = tmp_path / f"{method}.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "evaluation",
                "collect",
                "--method",
                method,
                "--dataset",
                str(dataset),
                "--output",
                str(out),
            ],
        )
        main()
        caches[method] = out
    out = tmp_path / "compare.json"
    argv = [
        "evaluation",
        "evaluate",
        "--allow-provisional",
        "--dataset",
        str(dataset),
        "--predictions",
        str(caches["llm_only"]),
        "--hybrid-predictions",
        str(caches["hybrid"]),
        "--output",
        str(out),
    ]
    monkeypatch.setattr("sys.argv", argv)
    main()
    result = json.loads(out.read_text())
    assert result["samples"] == 2
    assert all(result["summary"][m]["independently_timed"] for m in ("llm_only", "hybrid"))
    assert result["summary"]["hybrid"]["experiment_status"] == "STUB_PLUMBING_ONLY"
    assert out.with_suffix(".csv").exists()
    monkeypatch.setattr("sys.argv", argv[:-1] + [str(tmp_path / "wrong-k.json"), "--k", "1"])
    with pytest.raises(SystemExit):
        main()


def test_cli_never_overwrites_json_with_csv_or_existing_csv_evidence(tmp_path, monkeypatch):
    out = tmp_path / "evidence.json"
    csv_path = out.with_suffix(".csv")
    csv_path.write_text("existing evidence")
    monkeypatch.setattr(
        "sys.argv", ["evaluation", "evaluate", "--allow-provisional", "--output", str(out)]
    )
    with pytest.raises(SystemExit):
        main()
    assert csv_path.read_text() == "existing evidence"
    monkeypatch.setattr(
        "sys.argv",
        [
            "evaluation",
            "evaluate",
            "--allow-provisional",
            "--output",
            str(tmp_path / "not-json.csv"),
        ],
    )
    with pytest.raises(SystemExit):
        main()
