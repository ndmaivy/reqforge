"""Explicit populations, fractions and abstention reasons for warning evaluation."""

from collections import Counter

TRUTHS = {"CONTRADICTS", "NO_CONFLICT", "UNCERTAIN"}
PREDICTIONS = TRUTHS | {"ABSTAIN", "NOT_RETRIEVED", "SKIPPED", "MISSING"}


def fraction(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def population(rows, provisional):
    label_key = "proposed_label" if provisional else "label"
    counts = Counter(row[label_key] for row in rows)
    if set(counts) - TRUTHS:
        raise ValueError("Unknown truth labels cannot silently enter the binary matrix")
    excluded = [
        {
            "id": r["id"],
            "group": r["group"],
            "truth": r[label_key],
            "reason": "GOLD_UNCERTAIN_NOT_BINARY",
            "label_status": r["label_status"],
        }
        for r in rows
        if r[label_key] == "UNCERTAIN"
    ]
    return {
        "selected_samples": len(rows),
        "truth_source": label_key,
        "truth_counts": {label: counts[label] for label in sorted(TRUTHS)},
        "binary_eligible": counts["CONTRADICTS"] + counts["NO_CONFLICT"],
        "binary_excluded": excluded,
        "unknown_truth_labels": 0,
        "missing_human_labels": sum(r.get("label") is None for r in rows),
        "human_confirmed": sum(r["label_status"] == "CONFIRMED" for r in rows),
        "official_annotation_eligible": all(r["label_status"] == "CONFIRMED" for r in rows),
        "annotation_confidence_counts": dict(
            Counter(r.get("review_confidence") or "NOT_RECORDED" for r in rows)
        ),
    }


def metric_accounting(records, tp, fp, tn, fn, decided):
    for row in records:
        if row["truth"] not in TRUTHS or row["prediction"] not in PREDICTIONS:
            raise ValueError("Unknown truth or prediction; do not silently treat it as negative")
    binary = tp + fp + tn + fn
    groups = Counter(row["prediction"] for row in records)
    missing = [row.get("id") for row in records if row.get("error_code") == "MISSING_PREDICTION"]
    actual_errors = [
        row.get("id")
        for row in records
        if row.get("error_code") not in {None, "MISSING_PREDICTION"}
        and row.get("attempted", True) is not False
    ]
    uncertain_ids = [row.get("id") for row in records if row["truth"] == "UNCERTAIN"]
    return {
        "population": {
            "selected": len(records),
            "binary": binary,
            "gold_uncertain": len(uncertain_ids),
            "unknown": 0,
            "prediction_counts": dict(groups),
        },
        "binary_excluded_ids": uncertain_ids,
        "fractions": {
            "precision": fraction(tp, tp + fp),
            "recall": fraction(tp, tp + fn),
            "f1": fraction(2 * tp, 2 * tp + fp + fn),
            "accuracy": fraction(tp + tn, binary),
            "binary_coverage": fraction(decided, binary),
            "decision_coverage_all_samples": fraction(
                sum(r["prediction"] in {"CONTRADICTS", "NO_CONFLICT"} for r in records),
                len(records),
            ),
            "gold_uncertain_share": fraction(len(uncertain_ids), len(records)),
        },
        "abstention_reasons": {
            "model_uncertain": groups["UNCERTAIN"],
            "rule_or_provider_abstain": groups["ABSTAIN"],
            "not_retrieved": groups["NOT_RETRIEVED"],
            "skipped": groups["SKIPPED"],
            "missing_predictions": len(missing),
            "attempted_errors": len(actual_errors),
            "note": "Reasons overlap (an error can produce ABSTAIN); do not sum them.",
        },
        "errors": len(actual_errors),
        "missing_prediction_ids": missing,
    }
