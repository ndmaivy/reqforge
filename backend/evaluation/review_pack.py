"""Blind annotation worksheets from existing samples; never invent human labels."""

import csv
import hashlib
import json
from pathlib import Path

CONFIDENCE = {"LOW", "MEDIUM", "HIGH"}
SOURCE_COLUMNS = {
    "split",
    "group",
    "feedback_a",
    "context_a",
    "user_segment_a",
    "feedback_b",
    "context_b",
    "user_segment_b",
}


def source_fields(row):
    fields = {"split": row["split"], "group": row["group"]}
    for side in ("a", "b"):
        fields[f"feedback_{side}"] = row[f"feedback_{side}"]["content"]
        fields[f"context_{side}"] = row[f"feedback_{side}"]["context"]
        fields[f"user_segment_{side}"] = row[f"feedback_{side}"]["user_segment"]
    return fields


def write_pack(rows, dataset: Path, destination: Path):
    if destination.exists():
        raise ValueError("Review pack destination exists; do not overwrite annotations")
    destination.mkdir(parents=True)
    columns = [
        "id",
        "split",
        "group",
        "feedback_a",
        "context_a",
        "user_segment_a",
        "feedback_b",
        "context_b",
        "user_segment_b",
        "label",
        "reviewer",
        "reviewed_at",
        "review_explanation",
        "review_confidence",
    ]
    for split in ("development", "test"):
        with (destination / f"{split}_blind_review.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                if row["split"] == split:
                    writer.writerow({"id": row["id"], **source_fields(row)})
    (destination / "manifest.json").write_text(
        json.dumps(
            {
                "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
                "samples": len(rows),
                "split_counts": {
                    s: sum(r["split"] == s for r in rows) for s in ("development", "test")
                },
                "proposal_labels_visible": False,
                "labels_filled": 0,
                "instructions": (
                    "See docs/contradiction_annotation_guide.md. Keep test independent."
                ),
                "source_ids_and_splits": {r["id"]: r["split"] for r in rows},
            },
            indent=2,
            ensure_ascii=False,
        )
    )
