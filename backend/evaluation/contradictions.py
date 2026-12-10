"""Reproducible offline comparison. Evaluating cached outputs never calls an LLM."""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from app.ai.contradictions import DETECTION_VERSION, PROMPT_VERSION, ContradictionJudgment
from app.modules.feedback.contradiction_candidates import RETRIEVAL_VERSION, retrieve_pairs
from app.modules.feedback.contradictions import ALGORITHM_VERSION
from app.modules.feedback.hybrid_detection import rule_opposes
from evaluation.accounting import PREDICTIONS, TRUTHS, metric_accounting, population
from evaluation.review_pack import CONFIDENCE, SOURCE_COLUMNS, source_fields, write_pack

LABELS = {"CONTRADICTS", "NO_CONFLICT", "UNCERTAIN"}
DEFAULT_DATASET = Path(__file__).parent / "datasets/con_v1/contradictions_v1.jsonl"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def read_dataset(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate sample IDs")
    families = defaultdict(set)
    pairs = {}
    for row in rows:
        if row["split"] not in {"development", "test"}:
            raise ValueError("Unknown split")
        families[row["family_id"]].add(row["split"])
        families[("pool", row["pool_id"])].add(row["split"])
        if row["source_kind"] not in {"synthetic", "real"}:
            raise ValueError("Source kind must distinguish synthetic and real")
        key = tuple(sorted(digest(row[f"feedback_{s}"]) for s in ("a", "b")))
        if key in pairs and pairs[key] != row["split"]:
            raise ValueError("Pair leakage across splits")
        pairs[key] = row["split"]
        if row["proposed_label"] not in LABELS:
            raise ValueError("Invalid proposed label")
        if row["label_status"] == "CONFIRMED":
            if row["label"] not in LABELS or not all(
                row.get(k) and row[k].strip()
                for k in ("reviewer", "reviewed_at", "review_explanation")
            ):
                raise ValueError("Confirmed labels require named reviewer, time and rationale")
            if datetime.fromisoformat(row["reviewed_at"]).tzinfo is None:
                raise ValueError("Review timestamp requires timezone")
        if row.get("review_confidence") not in CONFIDENCE | {None, ""}:
            raise ValueError("Annotation confidence must be LOW, MEDIUM or HIGH")
    if any(len(splits) != 1 for splits in families.values()):
        raise ValueError("Family leakage across splits")
    return rows


def text_item(text):
    return {"id": digest(text), **text, "updated_at": None}


def retrieval_ranks(rows, k):
    pools = defaultdict(dict)
    for row in rows:
        for side in ("a", "b"):
            item = text_item(row[f"feedback_{side}"])
            pools[row["pool_id"]][item["id"]] = item
    ranks = {}
    for pool, by_id in pools.items():
        if len(by_id) > 200:
            raise ValueError(
                "Evaluation pool exceeds runtime bound; define realistic project pools"
            )
        for candidate in retrieve_pairs(list(by_id.values()), k):
            ranks[pool, candidate.a["id"], candidate.b["id"]] = candidate.rank
    return {
        row["id"]: ranks.get(
            (row["pool_id"], *sorted(text_item(row[f"feedback_{s}"])["id"] for s in ("a", "b")))
        )
        for row in rows
    }


def metrics(records):
    """Operational warning metrics: abstention = no warning. Also expose selective metrics."""
    c = Counter()
    selective = Counter()
    for row in records:
        truth, prediction = row["truth"], row["prediction"]
        if truth not in TRUTHS or prediction not in PREDICTIONS:
            raise ValueError("Unknown truth or prediction; cannot silently count it as negative")
        abstained = prediction not in {"CONTRADICTS", "NO_CONFLICT"}
        c["abstain"] += abstained and prediction != "MISSING"
        c["errors"] += bool(row.get("error_code"))
        if truth == "UNCERTAIN":
            c["gold_uncertain_excluded"] += 1
            c["warnings_on_gold_uncertain"] += prediction == "CONTRADICTS"
            continue
        positive = truth == "CONTRADICTS"
        warned = prediction == "CONTRADICTS"
        cell = "TP" if positive and warned else "FN" if positive else "FP" if warned else "TN"
        c[cell] += 1
        if not abstained:
            selective[cell] += 1
        c["missed_before_classifier"] += positive and bool(row.get("missed_before_classifier"))

    def summarize(count):
        tp, fp, tn, fn = (count[x] for x in ("TP", "FP", "TN", "FN"))
        return {
            "TP": tp,
            "FP": fp,
            "TN": tn,
            "FN": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "accuracy": (tp + tn) / (tp + fp + tn + fn) if tp + fp + tn + fn else None,
            "confusion_matrix": [[tn, fp], [fn, tp]],
        }

    binary = sum(c[x] for x in ("TP", "FP", "TN", "FN"))
    decided = sum(selective[x] for x in ("TP", "FP", "TN", "FN"))
    return {
        **summarize(c),
        **{
            k: c[k]
            for k in (
                "abstain",
                "errors",
                "gold_uncertain_excluded",
                "warnings_on_gold_uncertain",
                "missed_before_classifier",
            )
        },
        "binary_coverage": decided / binary if binary else None,
        "selective_decided_only": summarize(selective),
        **metric_accounting(records, c["TP"], c["FP"], c["TN"], c["FN"], decided),
        "selective_denominators": metric_accounting(
            [
                r
                for r in records
                if r["truth"] != "UNCERTAIN" and r["prediction"] in {"CONTRADICTS", "NO_CONFLICT"}
            ],
            selective["TP"],
            selective["FP"],
            selective["TN"],
            selective["FN"],
            decided,
        )["fractions"],
    }


def evaluate(
    rows,
    predictions=None,
    k=10,
    provisional=False,
    input_rate=None,
    output_rate=None,
    methods=None,
    hybrid_predictions=None,
    metadata=None,
):
    if not rows:
        raise ValueError("No samples")
    if not provisional and any(row["label_status"] != "CONFIRMED" for row in rows):
        raise ValueError("All samples in the selected split need human confirmation")
    if provisional and any(row["split"] == "test" for row in rows):
        raise ValueError("Provisional smoke reports are development-only; keep final test sealed")
    cached = predictions or {}
    methods = tuple(methods or ("rule", "llm_only", "hybrid"))
    if not methods or set(methods) - {"rule", "llm_only", "hybrid"}:
        raise ValueError("Unknown evaluation method")
    metadata = metadata or {}
    selected_population = population(rows, provisional)
    ranks = retrieval_ranks(rows, k)
    records = []
    for row in rows:
        started = time.perf_counter()
        rule = rule_opposes(row["feedback_a"], row["feedback_b"])
        rule_latency = (time.perf_counter() - started) * 1000
        for prediction in [cached.get(row["id"]), (hybrid_predictions or {}).get(row["id"])]:
            if prediction is None:
                continue
            if prediction.get("sample_sha256") != digest(row):
                raise ValueError("Cached output does not match the dataset sample")
            if prediction.get("prompt_version") != PROMPT_VERSION:
                raise ValueError("Cached output has an incompatible prompt version")
            if prediction.get("detection_version") != DETECTION_VERSION:
                raise ValueError("Cached output has an incompatible detection version")
            for field in ("latency_ms", "prompt_tokens", "completion_tokens"):
                value = prediction.get(field)
                if value is not None and (
                    type(value) not in {int, float}
                    or not math.isfinite(value)
                    or value < 0
                    or (field != "latency_ms" and type(value) is not int)
                ):
                    raise ValueError("Invalid cached latency or token usage")
            if prediction.get("judgment") is not None:
                ContradictionJudgment.model_validate(prediction["judgment"]).verify_quotes(
                    row["feedback_a"]["content"], row["feedback_b"]["content"]
                )
        truth = row["proposed_label"] if provisional else row["label"]
        for method in methods:
            cache = (
                hybrid_predictions
                if method == "hybrid" and hybrid_predictions is not None
                else cached
            )
            prediction = (cache or {}).get(row["id"])
            llm = (
                prediction["judgment"]["relation"]
                if prediction and prediction.get("judgment")
                else "SKIPPED"
                if prediction and prediction.get("attempted") is False
                else "ABSTAIN"
                if prediction
                else "MISSING"
            )
            uses_llm = method == "llm_only" or (
                method == "hybrid" and not rule and ranks[row["id"]] is not None
            )
            selected = ranks[row["id"]] is not None
            answer = (
                ("CONTRADICTS" if rule else "ABSTAIN")
                if method == "rule"
                else llm
                if method == "llm_only"
                else "CONTRADICTS"
                if rule
                else llm
                if selected
                else "NOT_RETRIEVED"
            )
            error = (
                (prediction.get("error_code") if prediction else "MISSING_PREDICTION")
                if uses_llm
                else None
            )
            records.append(
                {
                    "id": row["id"],
                    "group": row["group"],
                    "method": method,
                    "truth": truth,
                    "prediction": answer,
                    "candidate_rank": ranks[row["id"]],
                    "missed_before_classifier": method == "hybrid" and not rule and not selected,
                    "error_code": error,
                    "uses_llm": uses_llm,
                    "attempted": prediction.get("attempted", True)
                    if uses_llm and prediction
                    else False,
                    "label_source": "proposed_label" if provisional else "human_confirmed",
                    "binary_eligible": truth != "UNCERTAIN",
                    "binary_exclusion_reason": "GOLD_UNCERTAIN_NOT_BINARY"
                    if truth == "UNCERTAIN"
                    else "",
                    "latency_ms": prediction.get("latency_ms")
                    if uses_llm and prediction
                    else None
                    if uses_llm
                    else rule_latency
                    if method == "rule"
                    else 0,
                    "prompt_tokens": prediction.get("prompt_tokens")
                    if uses_llm and prediction
                    else None
                    if uses_llm
                    else 0,
                    "completion_tokens": prediction.get("completion_tokens")
                    if uses_llm and prediction
                    else None
                    if uses_llm
                    else 0,
                }
            )
    summary = {}
    for method in methods:
        subset = [r for r in records if r["method"] == method]
        summary[method] = metrics(subset)
        summary[method]["groups"] = {
            g: metrics([r for r in subset if r["group"] == g])
            for g in sorted({r["group"] for r in subset})
        }
        for field in ("latency_ms", "prompt_tokens", "completion_tokens"):
            summary[method][field] = (
                sum(r[field] for r in subset) if all(r[field] is not None for r in subset) else None
            )
        inp, out = summary[method]["prompt_tokens"], summary[method]["completion_tokens"]
        summary[method]["estimated_usd"] = (
            (inp * input_rate + out * output_rate) / 1_000_000
            if None not in (inp, out, input_rate, output_rate)
            else None
        )
        summary[method]["experiment_status"] = (
            "CACHED_PROVIDER_OUTPUTS"
            if cached
            else ("BASELINE_ONLY_NO_LLM_EXPERIMENT" if method == "rule" else "NOT_RUN")
        )
        if method == "rule":
            summary[method]["experiment_status"] = "RULE_EXECUTED"
        missing = [r["id"] for r in subset if r["error_code"] == "MISSING_PREDICTION"]
        method_cache = (
            hybrid_predictions if method == "hybrid" and hybrid_predictions is not None else cached
        )
        meta = metadata.get(method)
        measured = meta is not None and meta.get("status") == "COLLECTED"
        if method != "rule" and ((not method_cache and not measured) or missing):
            summary[method]["experiment_status"] = "INCOMPLETE_CACHE" if method_cache else "NOT_RUN"
            summary[method]["missing_prediction_ids"] = missing
            # Missing experiments must not acquire apparently measured precision/recall.
            for name in (
                "TP",
                "FP",
                "TN",
                "FN",
                "precision",
                "recall",
                "f1",
                "accuracy",
                "confusion_matrix",
                "selective_decided_only",
                "binary_coverage",
            ):
                summary[method][name] = None
            summary[method]["groups"] = None
            summary[method]["fractions"] = None
            summary[method]["selective_denominators"] = None
            summary[method]["abstain"] = None
            summary[method]["unavailability_reason"] = (
                "No complete experiment; not a measured abstention rate"
            )
        summary[method]["independently_timed"] = measured
        if measured:
            usage = meta["telemetry"]
            summary[method]["labelled_pair_latency_sum_ms"] = summary[method]["latency_ms"]
            summary[method]["latency_ms"] = usage["wall_latency_ms"]
            for field in ("prompt_tokens", "completion_tokens"):
                summary[method][field] = usage[field]
            summary[method]["telemetry_all_calls"] = usage
            inp, out = usage["prompt_tokens"], usage["completion_tokens"]
            summary[method]["estimated_usd"] = (
                (inp * input_rate + out * output_rate) / 1_000_000
                if None not in (inp, out, input_rate, output_rate)
                else None
            )
            if not missing:
                summary[method]["experiment_status"] = (
                    "STUB_PLUMBING_ONLY"
                    if meta["adapter"] == "stub"
                    else "CONFIGURED_PROVIDER_CACHE"
                )
        elif method == "hybrid" and method_cache and not missing:
            summary[method]["experiment_status"] = "REUSED_CACHE_NOT_INDEPENDENTLY_TIMED"
    positives = [
        r for r in rows if (r["proposed_label"] if provisional else r["label"]) == "CONTRADICTS"
    ]
    report = {
        "rule_version": ALGORITHM_VERSION,
        "dataset_versions": sorted({row["version"] for row in rows}),
        "models": sorted(
            {
                entry.get("model") or "UNREPORTED"
                for cache in (cached, hybrid_predictions or {})
                for entry in cache.values()
            }
        ),
        "implementation_sha256": {
            name: hashlib.sha256((Path(__file__).parents[1] / name).read_bytes()).hexdigest()
            for name in (
                "app/modules/feedback/contradictions.py",
                "app/modules/feedback/contradiction_candidates.py",
                "app/modules/feedback/hybrid_detection.py",
                "app/ai/contradictions.py",
                "app/ai/client.py",
                "evaluation/contradictions.py",
                "evaluation/accounting.py",
                "evaluation/experiments.py",
                "evaluation/retrieval_audit.py",
                "evaluation/review_pack.py",
            )
        },
        "provisional_not_ground_truth": provisional,
        "samples": len(rows),
        "evaluation_ids": [r["id"] for r in rows],
        "evaluation_ids_sha256": digest(sorted(r["id"] for r in rows)),
        "methods": list(methods),
        "sample_accounting": selected_population,
        "human_confirmed": sum(r["label_status"] == "CONFIRMED" for r in rows),
        "independent_annotation_claimed": False,
        "source_counts": dict(Counter(r["source_kind"] for r in rows)),
        "candidate_limit": k,
        "retrieval_version": RETRIEVAL_VERSION,
        "prompt_version": PROMPT_VERSION,
        "detection_version": DETECTION_VERSION,
        "candidate_recall_at_k": sum(ranks[r["id"]] is not None for r in positives) / len(positives)
        if positives
        else None,
        "candidate_recall_fraction": {
            "numerator": sum(ranks[r["id"]] is not None for r in positives),
            "denominator": len(positives),
        },
        "retrieval_missed_positive_ids": [r["id"] for r in positives if ranks[r["id"]] is None],
        "metric_policy": (
            "UNCERTAIN/errors = no warning operationally; gold UNCERTAIN excluded from "
            "binary matrix; selective scores exclude abstentions. Missing cache entries "
            "make experiment metrics unavailable."
        ),
        "matrix_order": (
            "rows true [NO_CONFLICT,CONTRADICTS]; columns predicted [NO_CONFLICT,CONTRADICTS]"
        ),
        "latency_policy": (
            "Independent caches use measured offline wall time and all candidate calls, "
            "including unlabelled candidates. Reusing LLM-only cache for Hybrid is explicitly "
            "not independently timed. Timings exclude production DB/browser/network UI."
        ),
        "summary": summary,
    }
    return report, records


def import_reviews(dataset, review_file, output):
    if output.resolve() == dataset.resolve():
        raise ValueError("Write reviewed annotations to a new versioned file")
    if output.exists():
        raise ValueError("Review output exists; do not overwrite annotations")
    rows = read_dataset(dataset)
    by_id = {r["id"]: r for r in rows}
    seen = set()
    with review_file.open(newline="", encoding="utf-8-sig") as handle:
        for review in csv.DictReader(handle):
            if review["id"] in seen or review["id"] not in by_id:
                raise ValueError("Duplicate or unknown review sample")
            seen.add(review["id"])
            expected = source_fields(by_id[review["id"]])
            for column in SOURCE_COLUMNS & review.keys():
                if review[column] != expected[column]:
                    raise ValueError(f"Review changed source/split/group: {column}")
            if not review["label"].strip():
                continue
            row = by_id[review["id"]]
            row.update(
                label=review["label"].strip(),
                label_status="CONFIRMED",
                **{k: review[k].strip() for k in ("reviewer", "reviewed_at", "review_explanation")},
            )
            confidence = (review.get("review_confidence") or "").strip()
            if confidence and confidence not in CONFIDENCE:
                raise ValueError("Invalid human review confidence")
            row["review_confidence"] = confidence or None
    # Validate all incoming annotations before writing; preserve the original dataset.
    if output.resolve() == dataset.resolve():
        raise ValueError("Write reviewed annotations to a new versioned file")
    content = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    for r in rows:
        if r["label_status"] == "CONFIRMED" and (
            r["label"] not in LABELS
            or not all(r.get(k) for k in ("reviewer", "reviewed_at", "review_explanation"))
            or datetime.fromisoformat(r["reviewed_at"]).tzinfo is None
        ):
            raise ValueError("Invalid human review")
    output.write_text(content)


async def collect(rows, args):
    from evaluation.experiments import collect_experiment

    await collect_experiment(rows, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["evaluate", "review-import", "review-pack", "audit", "collect"]
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--split", choices=["development", "test"], default="development")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--hybrid-predictions", type=Path)
    parser.add_argument("--method", choices=["all", "rule", "llm_only", "hybrid"], default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-provisional", action="store_true")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--input-usd-per-million", type=float)
    parser.add_argument("--output-usd-per-million", type=float)
    parser.add_argument("--adapter", choices=["stub", "configured"], default="stub")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--allow-external", action="store_true")
    parser.add_argument("--max-pairs", type=int, default=40)
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--total-timeout", type=float, default=600)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; preserve experiment evidence with a new path")
    if args.command in {"evaluate", "collect"} and args.output.suffix != ".json":
        parser.error("Evaluation and collection output must have a .json extension")
    if args.command == "evaluate" and args.output.with_suffix(".csv").exists():
        parser.error("CSV sidecar already exists; preserve experiment evidence")
    if (
        not 1 <= args.k <= 40
        or not 0 < args.timeout <= 120
        or args.total_timeout <= 0
        or not math.isfinite(args.total_timeout)
        or args.max_pairs < 0
    ):
        parser.error("K must be 1..40 and timeout 0..120 seconds")
    if any(
        rate is not None and (rate < 0 or not math.isfinite(rate))
        for rate in (args.input_usd_per_million, args.output_usd_per_million)
    ):
        parser.error("Pricing must be nonnegative")
    rows = read_dataset(args.dataset)
    if args.command == "review-pack":
        write_pack(rows, args.dataset, args.output)
        return
    if args.command == "review-import":
        if args.reviews is None:
            parser.error("review-import requires --reviews")
        import_reviews(args.dataset, args.reviews, args.output)
        return
    selected = [r for r in rows if r["split"] == args.split]
    if args.command == "audit":
        from evaluation.retrieval_audit import write_audit

        write_audit(selected, args.dataset, args.output, args.allow_provisional)
        return
    if args.command == "collect":
        if args.method == "rule":
            parser.error("Rule evaluation does not need provider collection")
        asyncio.run(collect(selected, args))
        return

    def load_cache(path, expected_method):
        if path is None:
            return None, None
        cache = json.loads(path.read_text())
        if (
            cache["dataset_sha256"] != hashlib.sha256(args.dataset.read_bytes()).hexdigest()
            or cache["split"] != args.split
        ):
            parser.error("Prediction cache belongs to a different dataset or split")
        if cache.get("method", "llm_only") != expected_method:
            parser.error("Cache method mismatch; keep independent experiments separate")
        if "status" in cache and cache["status"] != "COLLECTED":
            parser.error("Dry-run or interrupted cache is not a completed experiment")
        if "evaluation_ids" in cache and (
            set(cache["evaluation_ids"]) != {r["id"] for r in selected}
            or len(cache["evaluation_ids"]) != len(selected)
        ):
            parser.error("Cache evaluation IDs differ from the selected split")
        if (
            expected_method == "hybrid"
            and "plan" in cache
            and (
                cache["plan"]["k"] != args.k
                or cache["plan"]["retrieval_version"] != RETRIEVAL_VERSION
            )
        ):
            parser.error("Hybrid cache retrieval plan does not match frozen K/version")
        return cache["predictions"], cache if "telemetry" in cache else None

    predictions, llm_meta = load_cache(args.predictions, "llm_only")
    hybrid_predictions, hybrid_meta = load_cache(args.hybrid_predictions, "hybrid")
    report, records = evaluate(
        selected,
        predictions,
        args.k,
        args.allow_provisional,
        args.input_usd_per_million,
        args.output_usd_per_million,
        methods=None if args.method == "all" else [args.method],
        hybrid_predictions=hybrid_predictions,
        metadata={
            name: meta
            for name, meta in (("llm_only", llm_meta), ("hybrid", hybrid_meta))
            if meta is not None
        },
    )
    report.update(
        dataset_sha256=hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        split=args.split,
        dataset_path=str(args.dataset),
        prediction_cache_sha256=hashlib.sha256(args.predictions.read_bytes()).hexdigest()
        if args.predictions
        else None,
        hybrid_cache_sha256=hashlib.sha256(args.hybrid_predictions.read_bytes()).hexdigest()
        if args.hybrid_predictions
        else None,
    )
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    csv_path = args.output.with_suffix(".csv")
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    print(
        json.dumps(
            {
                "report": str(args.output),
                "csv": str(csv_path),
                "provisional": args.allow_provisional,
                "samples": len(selected),
            }
        )
    )


if __name__ == "__main__":
    main()
