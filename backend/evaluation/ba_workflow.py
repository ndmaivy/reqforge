"""Offline development annotation, candidate comparison and experiment freeze."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime
from importlib.metadata import version
from itertools import combinations
from pathlib import Path

from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, ConfigDict, Field

from app.ai.contradictions import DETECTION_VERSION, PROMPT_VERSION
from app.modules.feedback.contradiction_candidates import RETRIEVAL_VERSION
from app.modules.feedback.hybrid_detection import rule_opposes
from evaluation.accounting import fraction
from evaluation.contradictions import DEFAULT_DATASET, digest, read_dataset, text_item
from evaluation.retrieval_audit import EXPERIMENT_PARAMETERS, experiment_pairs, pools_for
from evaluation.review_pack import CONFIDENCE, SOURCE_COLUMNS, source_fields
from evaluation.review_workbook import REVIEW_COLUMNS

LABELS = ("CONTRADICTS", "NO_CONFLICT", "UNCERTAIN")
METHODS = ("runtime_v1", "scope_diversity_dev_v1", "rule_plus_scope_diversity")
COLUMNS = ("id", *sorted(SOURCE_COLUMNS), *sorted(REVIEW_COLUMNS))
ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "app/ai/client.py",
    "app/ai/contradictions.py",
    "app/modules/analysis/need_matching/semantics.py",
    "app/modules/feedback/contradictions.py",
    "app/modules/feedback/contradiction_candidates.py",
    "app/modules/feedback/hybrid_detection.py",
    "evaluation/accounting.py",
    "evaluation/ba_workflow.py",
    "evaluation/contradictions.py",
    "evaluation/experiments.py",
    "evaluation/retrieval_audit.py",
    "pyproject.toml",
)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path, content):
    with path.open("x", encoding="utf-8") as handle:
        handle.write(content)


def save_json(path, value):
    write_new(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def development(rows):
    return [row for row in rows if row["split"] == "development"]


def workbook_records(path):
    book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        rows = iter(book["development"].iter_rows())
        header = [cell.value for cell in next(rows, ())]
        if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
            raise ValueError("Expected the complete blind development worksheet header")
        result = []
        for cells in rows:
            if all(cell.value is None for cell in cells):
                continue
            if any(cell.data_type in {"f", "e"} for cell in cells):
                raise ValueError("Review cells must be literal text, not formulas or errors")
            values = ["" if cell.value is None else cell.value for cell in cells]
            if not all(isinstance(value, str) for value in values):
                raise ValueError("Keep worksheet values as text, including the ISO timestamp")
            result.append(dict(zip(header, values, strict=True)))
        return result
    finally:
        book.close()


def read_review(path, rows):
    if path.suffix.lower() == ".xlsx":
        records = workbook_records(path)
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            header = reader.fieldnames or []
            if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
                raise ValueError("Expected the complete blind development CSV header")
            records = list(reader)
    else:
        raise ValueError("Expected .xlsx or UTF-8 .csv")
    expected = {row["id"]: row for row in rows}
    reviews = {}
    for row in records:
        key = row["id"]
        if key not in expected or key in reviews or len(row) != len(COLUMNS):
            raise ValueError(f"Unknown, duplicate, out-of-split or malformed review row: {key}")
        if any(row[field] != value for field, value in source_fields(expected[key]).items()):
            raise ValueError(f"Source or split changed: {key}")
        if not all(isinstance(row[field], str) for field in REVIEW_COLUMNS):
            raise ValueError(f"Incomplete review columns: {key}")
        entry = {field: row[field].strip() for field in REVIEW_COLUMNS}
        if (
            entry["label"] not in LABELS
            or entry["review_confidence"] not in CONFIDENCE
            or not entry["reviewer"]
            or not entry["review_explanation"]
            or datetime.fromisoformat(entry["reviewed_at"]).utcoffset() is None
        ):
            raise ValueError(f"Complete label, reviewer, rationale, certainty and timezone: {key}")
        reviews[key] = entry
    if not expected or reviews.keys() != expected.keys():
        raise ValueError("Complete every development sample before submitting")
    if len({review["reviewer"] for review in reviews.values()}) != 1:
        raise ValueError("Use one consistent reviewer code per file")
    return reviews


def compare_reviews(rows, r1_path, r2_path):
    r1, r2 = (read_review(path, rows) for path in (r1_path, r2_path))
    reviewers = [next(iter(review.values()))["reviewer"] for review in (r1, r2)]
    if reviewers[0].casefold() == reviewers[1].casefold():
        raise ValueError("R1 and R2 must have distinct reviewer codes")
    cells = Counter((r1[key]["label"], r2[key]["label"]) for key in r1)
    matrix = [[cells[a, b] for b in LABELS] for a in LABELS]
    n = len(r1)
    observed = sum(matrix[i][i] for i in range(len(LABELS)))
    expected = sum(
        sum(row) * sum(col) for row, col in zip(matrix, zip(*matrix, strict=True), strict=True)
    )
    return {
        "split": "development",
        "reviewers": reviewers,
        "input_sha256": [file_hash(path) for path in (r1_path, r2_path)],
        "labels": LABELS,
        "matrix_rows_r1_columns_r2": matrix,
        "observed_agreement": fraction(observed, n),
        "chance_agreement": fraction(expected, n * n),
        "cohen_kappa": fraction(observed * n - expected, n * n - expected),
        "disagreements": [
            {"id": row["id"], **source_fields(row), "r1": r1[row["id"]], "r2": r2[row["id"]]}
            for row in rows
            if r1[row["id"]]["label"] != r2[row["id"]]["label"]
        ],
    }


def write_adjudication_template(path, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "development"
    sheet.append(COLUMNS)
    for row in rows:
        values = {"id": row["id"], **source_fields(row)}
        sheet.append([values.get(column, "") for column in COLUMNS])
    for cell_row in sheet:
        for cell in cell_row:
            cell.data_type = "s"
            cell.number_format = "@"
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions
    with path.open("xb") as handle:
        book.save(handle)
    book.close()


def adjudicate(rows, r1, r2, final):
    dev = development(rows)
    agreement = compare_reviews(dev, r1, r2)
    reviews = read_review(final, dev)
    if next(iter(reviews.values()))["reviewer"].casefold() in {
        code.casefold() for code in agreement["reviewers"]
    }:
        raise ValueError("Use a separate adjudication reviewer code")
    provenance = {
        "independent_review_sha256": agreement["input_sha256"],
        "adjudication_sha256": file_hash(final),
    }
    return [
        {
            **row,
            **reviews[row["id"]],
            "label_status": "CONFIRMED",
            "review_provenance": provenance,
        }
        if row["split"] == "development"
        else row
        for row in rows
    ]


def candidate_report(rows, k):
    if not rows or any(
        row["split"] != "development" or row["label_status"] != "CONFIRMED" for row in rows
    ):
        raise ValueError("Candidate comparison requires fully confirmed development labels")
    labels = {row["id"]: row["label"] for row in rows}
    if set(labels.values()) - set(LABELS):
        raise ValueError("Unknown confirmed BA label")
    keys = {
        row["id"]: (row["pool_id"], *sorted(text_item(row[f"feedback_{s}"])["id"] for s in "ab"))
        for row in rows
    }
    pools = pools_for(rows)
    universes = sum(len(pool) * (len(pool) - 1) // 2 for pool in pools.values())
    selected = {method: set() for method in METHODS}
    for pool, items in pools.items():
        for method in METHODS[:2]:
            selected[method].update(
                (pool, candidate.a["id"], candidate.b["id"])
                for candidate in experiment_pairs(list(items.values()), k, method)
            )
        selected[METHODS[2]].update(
            (pool, *sorted((a["id"], b["id"])))
            for a, b in combinations(items.values(), 2)
            if rule_opposes(a, b)
        )
    selected[METHODS[2]].update(selected[METHODS[1]])
    positives = {key for key, label in labels.items() if label == "CONTRADICTS"}
    reports = {}
    for method, candidates in selected.items():
        found = {key for key, pair in keys.items() if pair in candidates}
        reports[method] = {
            "candidate_pairs": len(candidates),
            "candidate_pool_coverage": fraction(len(candidates), universes),
            "labelled_candidate_coverage": fraction(len(found), len(rows)),
            "labelled_found_by_class": dict(Counter(labels[key] for key in found)),
            "unlabelled_candidates": len(candidates - set(keys.values())),
            "positive_recall": fraction(len(found & positives), len(positives)),
            "missed_positive_ids": sorted(positives - found),
            "found_sample_ids": sorted(found),
        }
    return {
        "split": "development",
        "truth": "BA_CONFIRMED",
        "semantic_metrics": None,
        "top_k_per_pool": k,
        "development_sha256": digest(rows),
        "retrieval_version": RETRIEVAL_VERSION,
        "scope_parameters": EXPERIMENT_PARAMETERS,
        "implementation_sha256": implementation_hashes(),
        "rule_union_note": "Union may exceed K. Its positive recall measures union coverage.",
        "methods": reports,
    }


def implementation_hashes():
    return {name: file_hash(ROOT / name) for name in SOURCES}


class FreezeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    retrieval: str
    k: int = Field(ge=1, le=40)
    model: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    max_pairs: int = Field(gt=0)
    pair_timeout_seconds: float = Field(gt=0, le=120)
    total_timeout_seconds: float = Field(gt=0)
    input_usd_per_million: float | None = Field(ge=0)
    output_usd_per_million: float | None = Field(ge=0)


def freeze(rows, config):
    report = candidate_report(development(rows), config.k)
    if config.retrieval not in METHODS or not config.model.strip() or not config.provider.strip():
        raise ValueError("Specify a supported retrieval, provider and model")
    annotation_fields = REVIEW_COLUMNS | {"label_status", "review_provenance"}
    holdout = [
        {k: v for k, v in row.items() if k not in annotation_fields}
        for row in rows
        if row["split"] == "test"
    ]
    if not holdout:
        raise ValueError("Freeze requires the original held-out cohort")
    manifest = {
        "config": config.model_dump(),
        "development_sha256": report["development_sha256"],
        "development_report_sha256": digest(report),
        "holdout_source_sha256": digest(holdout),
        "holdout_count": len(holdout),
        "prompt_version": PROMPT_VERSION,
        "detection_version": DETECTION_VERSION,
        "implementation_sha256": report["implementation_sha256"],
        "dependencies": {name: version(name) for name in ("pydantic", "openpyxl", "httpx")},
    }
    return {**manifest, "manifest_sha256": digest(manifest)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "adjudicate"):
        command = commands.add_parser(name)
        command.add_argument("--r1", type=Path, required=True)
        command.add_argument("--r2", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "adjudicate":
            command.add_argument("--final", type=Path, required=True)
    retrieval = commands.add_parser("retrieval")
    retrieval.add_argument("--k", type=int, choices=range(1, 41), default=10)
    retrieval.add_argument("--output", type=Path, required=True)
    frozen = commands.add_parser("freeze")
    frozen.add_argument("--config", type=Path, required=True)
    frozen.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    rows = read_dataset(args.dataset)
    if args.command == "compare":
        dev = development(rows)
        report = compare_reviews(dev, args.r1, args.r2)
        args.output.mkdir()
        save_json(args.output / "agreement.json", report)
        write_adjudication_template(args.output / "adjudication.xlsx", dev)
    elif args.command == "adjudicate":
        final = adjudicate(rows, args.r1, args.r2, args.final)
        write_new(args.output, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in final))
    elif args.command == "retrieval":
        save_json(args.output, candidate_report(development(rows), args.k))
    elif args.command == "freeze":
        config = FreezeConfig.model_validate_json(args.config.read_bytes())
        save_json(args.output, freeze(rows, config))
    else:
        manifest = json.loads(args.manifest.read_text())
        current = freeze(rows, FreezeConfig.model_validate(manifest["config"]))
        if manifest != current:
            raise ValueError("Freeze verification failed: input, configuration or source drift")
        print("Freeze verified")


if __name__ == "__main__":
    main()
