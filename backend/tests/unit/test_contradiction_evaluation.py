import csv
import json
from copy import deepcopy
from io import StringIO
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.ai.contradictions import DETECTION_VERSION, PROMPT_VERSION
from evaluation.build_contradiction_dataset import build
from evaluation.contradictions import (
    DEFAULT_DATASET,
    digest,
    evaluate,
    import_reviews,
    metrics,
    read_dataset,
)
from tests.unit.test_hybrid_contradictions import judgment


def sample_rows():
    return deepcopy([r for r in read_dataset(DEFAULT_DATASET) if r["split"] == "development"])


def test_dataset_size_provenance_pending_labels_required_examples_and_split_separation(tmp_path):
    build(tmp_path)
    assert (tmp_path / "contradictions_v1.jsonl").read_bytes() == DEFAULT_DATASET.read_bytes()
    rows = read_dataset(DEFAULT_DATASET)
    assert len(rows) == 240 and len({r["id"] for r in rows}) == 240
    assert all(
        r["source_kind"] == "synthetic" and r["label"] is None and r["reviewer"] is None
        for r in rows
    )
    assert {r["family_id"] for r in rows if r["split"] == "development"}.isdisjoint(
        {r["family_id"] for r in rows if r["split"] == "test"}
    )
    content = DEFAULT_DATASET.read_text()
    for text in (
        "Cho phép đăng nhập bằng Google",
        "Không cho phép đăng nhập bằng Google",
        "Cho phép thông báo",
        "Không cho phép thông báo",
        "Bắt buộc OTP",
        "Đăng nhập không cần OTP",
        "Mặc định tắt thông báo",
        "Cho phép bật thông báo",
    ):
        assert text in content


def test_human_confirmation_gate_and_final_test_no_provisional_scores():
    with pytest.raises(ValueError, match="human confirmation"):
        evaluate(sample_rows())
    test = [r for r in read_dataset(DEFAULT_DATASET) if r["split"] == "test"]
    with pytest.raises(ValueError, match="test sealed"):
        evaluate(test, provisional=True)


def test_metrics_known_oracle_abstention_errors_and_gold_uncertain():
    pairs = [
        ("CONTRADICTS", "CONTRADICTS"),
        ("CONTRADICTS", "NO_CONFLICT"),
        ("NO_CONFLICT", "CONTRADICTS"),
        ("NO_CONFLICT", "NO_CONFLICT"),
        ("CONTRADICTS", "UNCERTAIN"),
        ("NO_CONFLICT", "ABSTAIN"),
        ("UNCERTAIN", "CONTRADICTS"),
    ]
    result = metrics(
        [
            {
                "truth": a,
                "prediction": b,
                "missed_before_classifier": i == 1,
                "error_code": "failure" if i == 5 else None,
            }
            for i, (a, b) in enumerate(pairs)
        ]
    )
    assert (result["TP"], result["FP"], result["TN"], result["FN"]) == (1, 1, 2, 2)
    assert result["precision"] == 0.5 and result["recall"] == pytest.approx(1 / 3)
    assert result["f1"] == pytest.approx(0.4) and result["accuracy"] == 0.5
    assert result["confusion_matrix"] == [[2, 1], [2, 1]]
    assert result["abstain"] == 2 and result["binary_coverage"] == pytest.approx(4 / 6)
    assert result["gold_uncertain_excluded"] == result["warnings_on_gold_uncertain"] == 1
    assert result["missed_before_classifier"] == result["errors"] == 1
    assert metrics([])["precision"] is None and metrics([])["accuracy"] is None


def test_shared_test_ids_metrics_groups_retrieval_misses_and_no_fake_llm_experiment():
    rows = sample_rows()
    report, records = evaluate(rows, k=1, provisional=True)
    assert report["provisional_not_ground_truth"]
    assert report["candidate_recall_at_k"] < 1
    assert report["retrieval_missed_positive_ids"]
    ids = {
        m: {r["id"] for r in records if r["method"] == m} for m in ("rule", "llm_only", "hybrid")
    }
    assert ids["rule"] == ids["llm_only"] == ids["hybrid"]
    assert report["summary"]["llm_only"]["experiment_status"] == "NOT_RUN"
    assert report["summary"]["llm_only"]["prompt_tokens"] is None
    assert report["summary"]["rule"]["estimated_usd"] is None
    assert report["summary"]["rule"]["abstain"] > 0
    assert report["summary"]["rule"]["binary_coverage"] < 1
    assert report["summary"]["hybrid"]["missed_before_classifier"] > 0


def test_confirmed_label_cache_source_binding_and_measured_usage_only():
    row = sample_rows()[0]
    row.update(
        label=row["proposed_label"],
        label_status="CONFIRMED",
        reviewer="BA-test-only",
        reviewed_at="2026-11-30T09:00:00+07:00",
        review_explanation="Test fixture only",
    )
    cached = {
        row["id"]: {
            "sample_sha256": digest(row),
            "prompt_version": PROMPT_VERSION,
            "detection_version": DETECTION_VERSION,
            "judgment": judgment(
                row["feedback_a"]["content"], row["feedback_b"]["content"]
            ).model_dump(),
            "latency_ms": 12.5,
            "prompt_tokens": 100,
            "completion_tokens": 50,
        }
    }
    report, _ = evaluate([row], cached, input_rate=1, output_rate=2)
    assert report["summary"]["llm_only"]["TP"] == 1
    assert report["summary"]["llm_only"]["estimated_usd"] == 0.0002
    assert report["summary"]["llm_only"]["latency_ms"] == 12.5
    assert report["candidate_recall_at_k"] == 1
    cached[row["id"]]["sample_sha256"] = "changed"
    with pytest.raises(ValueError, match="dataset sample"):
        evaluate([row], cached)


def test_review_import_requires_human_fields_and_preserves_original(tmp_path):
    source = tmp_path / "source.jsonl"
    source.write_text(DEFAULT_DATASET.read_text())
    csv_path = tmp_path / "review.csv"
    row = sample_rows()[0]
    review = {
        "id": row["id"],
        "label": "NO_CONFLICT",
        "reviewer": "BA person",
        "reviewed_at": "2026-11-30T10:00:00+07:00",
        "review_explanation": "Reviewed scope",
    }
    with csv_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(review))
        writer.writeheader()
        writer.writerow(review)
    output = tmp_path / "reviewed-v1.jsonl"
    import_reviews(source, csv_path, output)
    reviewed = read_dataset(output)
    assert next(r for r in reviewed if r["id"] == row["id"])["label"] == "NO_CONFLICT"
    assert source.read_bytes() == DEFAULT_DATASET.read_bytes()
    with pytest.raises(ValueError, match="new versioned"):
        import_reviews(source, csv_path, source)
    csv_path.write_text(csv_path.read_text().replace("BA person", ""))
    with pytest.raises(ValueError, match="human review"):
        import_reviews(source, csv_path, tmp_path / "invalid.jsonl")


def test_leakage_and_unverified_labels_are_rejected(tmp_path):
    rows = sample_rows()[:2]
    rows[1]["split"] = "test"
    path = tmp_path / "leakage.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    with pytest.raises(ValueError, match="leakage"):
        read_dataset(path)
    rows[1]["split"] = "development"
    rows[0]["label_status"] = "CONFIRMED"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    with pytest.raises(ValueError, match="reviewer"):
        read_dataset(path)


def test_migration_adds_only_observation_table_and_refuses_history_loss():
    from importlib.util import module_from_spec, spec_from_file_location
    from types import SimpleNamespace
    from unittest.mock import patch

    spec = spec_from_file_location(
        "hybrid_migration",
        Path(__file__).parents[2] / "alembic/versions/20261130_0018_feedback_detection.py",
    )
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    buf = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buf}
    )
    with Operations.context(context):
        migration.upgrade()
    sql = buf.getvalue()
    assert "CREATE TABLE feedback_detection_runs" in sql and "JSONB" in sql
    assert "uq_detection_key" in sql and "ck_detection_status" in sql
    assert "ALTER TABLE feedback " not in sql and "UPDATE " not in sql
    with (
        Operations.context(context),
        patch.object(migration.op, "get_bind", return_value=SimpleNamespace(scalar=lambda _: 1)),
        pytest.raises(RuntimeError, match="nonempty"),
    ):
        migration.downgrade()
