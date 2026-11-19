"""Offline synthetic evaluation. This module never imports Settings, DB or an AI provider."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from uuid import UUID

from app.modules.analysis.need_matching.scoring import (
    ALGORITHM_VERSION,
    WEIGHTS,
    MatchingPolicy,
    NeedCandidate,
    _rounded,
    decide,
    rank_candidates,
)
from app.modules.analysis.need_matching.semantics import EXTRACTOR_VERSION, extract_frame

LABEL_TO_DECISION = {"MATCH": "MATCH", "NON_MATCH": "NO_MATCH", "AMBIGUOUS": "NEEDS_REVIEW"}


@dataclass(frozen=True)
class LabeledCase:
    identifier: str
    split: str
    label: str
    feedback: str
    needs: tuple[str, ...]
    expected_need_index: int | None

    def correct_match(self, decision, need_id):
        return (
            decision == "MATCH"
            and self.label == "MATCH"
            and need_id == UUID(int=self.expected_need_index + 1)
        )

    def ranking(self):
        return rank_candidates(
            extract_frame(self.feedback),
            [NeedCandidate(UUID(int=index), text) for index, text in enumerate(self.needs, 1)],
        )


def load_dataset(path: Path) -> tuple[dict, list[LabeledCase]]:
    data = json.loads(path.read_text())
    cases = [
        LabeledCase(
            row["id"],
            row["split"],
            row["label"],
            row["feedback"],
            tuple(row["needs"]),
            row["expected_need_index"],
        )
        for row in data["cases"]
    ]
    if len({case.identifier for case in cases}) != len(cases):
        raise ValueError("Dataset case identifiers must be unique")
    if any(
        case.label not in LABEL_TO_DECISION or case.split not in {"development", "held_out"}
        for case in cases
    ):
        raise ValueError("Unknown dataset label or split")
    for case in cases:
        if case.label == "MATCH":
            if type(case.expected_need_index) is not int or not 0 <= case.expected_need_index < len(
                case.needs
            ):
                raise ValueError("MATCH cases must identify the expected target")
        elif case.expected_need_index is not None:
            raise ValueError("Only MATCH cases can name an unambiguous target")
    return data, cases


def _ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def evaluate(cases: list[LabeledCase], policy: MatchingPolicy) -> dict:
    confusion = {label: dict.fromkeys(LABEL_TO_DECISION.values(), 0) for label in LABEL_TO_DECISION}
    predictions = []
    wrong_targets = 0
    for case in cases:
        ranking = case.ranking()
        decision, need_id, reason = decide(ranking, policy)
        confusion[case.label][decision] += 1
        wrong_targets += (
            case.label == "MATCH"
            and decision == "MATCH"
            and not case.correct_match(decision, need_id)
        )
        predictions.append(
            {
                "id": case.identifier,
                "label": case.label,
                "decision": decision,
                "expected_need_index": case.expected_need_index,
                "proposed_need_id": str(need_id) if need_id else None,
                "reason": reason,
                "ranking": [pair.snapshot() for pair in ranking],
            }
        )
    tp = confusion["MATCH"]["MATCH"] - wrong_targets
    false_merges = confusion["NON_MATCH"]["MATCH"] + confusion["AMBIGUOUS"]["MATCH"] + wrong_targets
    actual_matches = sum(confusion["MATCH"].values())
    actual_non_matches = sum(confusion["NON_MATCH"].values())
    correct = sum(confusion[label][decision] for label, decision in LABEL_TO_DECISION.items())
    correct -= wrong_targets
    return {
        "count": len(cases),
        "labels": dict(Counter(case.label for case in cases)),
        "confusion_matrix": confusion,
        "match_precision": _ratio(tp, tp + false_merges),
        "match_recall": _ratio(tp, actual_matches),
        "false_merges": false_merges,
        "wrong_target_matches": wrong_targets,
        "false_merge_rate_on_non_match": _ratio(
            confusion["NON_MATCH"]["MATCH"], actual_non_matches
        ),
        "false_splits": confusion["MATCH"]["NO_MATCH"],
        "false_split_rate": _ratio(confusion["MATCH"]["NO_MATCH"], actual_matches),
        "deferred_matches": confusion["MATCH"]["NEEDS_REVIEW"],
        "deferred_match_rate": _ratio(confusion["MATCH"]["NEEDS_REVIEW"], actual_matches),
        "decisive_recommendation_coverage": _ratio(
            sum(row["MATCH"] + row["NO_MATCH"] for row in confusion.values()), len(cases)
        ),
        "three_way_accuracy": _ratio(correct, len(cases)),
        "predictions": predictions,
    }


def calibrate(cases: list[LabeledCase], *, candidate_limit: int) -> MatchingPolicy:
    if not cases or any(case.split != "development" for case in cases):
        raise ValueError("Calibration accepts only non-empty development data")
    if {case.label for case in cases} != set(LABEL_TO_DECISION):
        raise ValueError("Calibration requires all three labels")
    prepared = [(case, case.ranking()) for case in cases]
    # Candidate cutpoints are observed scores/gaps and range boundaries, not handpicked .7/.8/.9.
    scores = {Decimal(0), Decimal(1)}
    margins = {Decimal(0)}
    for _, ranking in prepared:
        scores.update(pair.score for pair in ranking)
        viable = [pair for pair in ranking if not pair.exclusions]
        if len(viable) > 1:
            margins.add(_rounded(Fraction(viable[0].score) - Fraction(viable[1].score)))
    data_id = hashlib.sha256(
        json.dumps(
            [
                (case.identifier, case.label, case.feedback, case.needs, case.expected_need_index)
                for case in sorted(cases, key=lambda case: case.identifier)
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    best = None
    for match in sorted(scores):
        for review in sorted(score for score in scores if score < match):
            for margin in sorted(margins):
                policy = MatchingPolicy(
                    match, review, margin, candidate_limit, "synthetic_development:" + data_id
                )
                errors = tp = correct = splits = 0
                for case, ranking in prepared:
                    predicted, need_id, _ = decide(ranking, policy)
                    correct_match = case.correct_match(predicted, need_id)
                    errors += predicted == "MATCH" and not correct_match
                    tp += correct_match
                    correct += (
                        correct_match
                        if predicted == "MATCH"
                        else predicted == LABEL_TO_DECISION[case.label]
                    )
                    splits += predicted == "NO_MATCH" and case.label == "MATCH"
                # False merges first; then recall/three-way accuracy, conservative cutoffs,
                # and the smallest margin needed. This is NOT real-world calibration.
                key = (-errors, tp, correct, -splits, match, review, -Fraction(margin))
                if best is None or key > best[0]:
                    best = (key, policy)
    return best[1]


def build_report(path: Path) -> dict:
    data, cases = load_dataset(path)
    development = [case for case in cases if case.split == "development"]
    held_out = [case for case in cases if case.split == "held_out"]
    policy = calibrate(
        development, candidate_limit=max(1, max(len(case.needs) for case in development))
    )
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "dataset_version": data["dataset_version"],
        "provenance": data["provenance"],
        "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "weights": {key: str(float(weight)) for key, weight in WEIGHTS.items()},
        "policy": policy.snapshot(),
        "calibration_status": "EXPERIMENTAL_SYNTHETIC_ONLY_NOT_USER_CALIBRATED",
        "selection_objective": "min false merges; max TP; max accuracy; min false splits; "
        "higher cutoffs; smallest necessary margin",
        "development": evaluate(development, policy),
        "held_out": evaluate(held_out, policy),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = build_report(args.dataset)
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
