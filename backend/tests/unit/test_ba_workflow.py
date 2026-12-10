from copy import deepcopy

import pytest
from openpyxl import load_workbook

from evaluation.ba_workflow import (
    FreezeConfig,
    adjudicate,
    candidate_report,
    compare_reviews,
    freeze,
    read_review,
    write_adjudication_template,
)
from evaluation.contradictions import DEFAULT_DATASET, read_dataset


@pytest.fixture
def cohort():
    rows = read_dataset(DEFAULT_DATASET)
    dev = [row for row in rows if row["split"] == "development"][:3]
    test = next(row for row in rows if row["split"] == "test")
    return dev, test


def review(path, rows, code, labels):
    write_adjudication_template(path, rows)
    book = load_workbook(path)
    sheet = book["development"]
    header = {cell.value: cell.column for cell in sheet[1]}
    for index, label in enumerate(labels, 2):
        for key, value in {
            "label": label,
            "reviewer": code,
            "review_confidence": "HIGH",
            "reviewed_at": "2026-12-03T14:00:00+07:00",
            "review_explanation": "Synthetic regression fixture, independent of dataset proposals.",
        }.items():
            sheet.cell(index, header[key], value)
    book.save(path)
    book.close()
    return path


def test_independent_xlsx_agreement_and_auditable_adjudication(cohort, tmp_path):
    dev, heldout = cohort
    first = ["CONTRADICTS", "NO_CONFLICT", "UNCERTAIN"]
    second = ["NO_CONFLICT", "NO_CONFLICT", "UNCERTAIN"]
    r1 = review(tmp_path / "r1.xlsx", dev, "R1", first)
    r2 = review(tmp_path / "r2.xlsx", dev, "R2", second)
    report = compare_reviews(dev, r1, r2)
    assert report["matrix_rows_r1_columns_r2"] == [[0, 1, 0], [0, 1, 0], [0, 0, 1]]
    assert report["cohen_kappa"]["value"] == 0.5
    assert report["disagreements"][0]["id"] == dev[0]["id"]
    final = review(tmp_path / "final.xlsx", dev, "ADJ", second)
    result = adjudicate([*dev, heldout], r1, r2, final)
    assert [row["label"] for row in result[:3]] == second
    assert result[-1] == heldout
    assert result[0]["review_provenance"]["independent_review_sha256"] == report["input_sha256"]


def test_rejects_changed_source_and_unconfirmed_or_held_out_candidates(cohort, tmp_path):
    dev, heldout = cohort
    path = review(tmp_path / "r1.xlsx", dev, "R1", ["UNCERTAIN"] * 3)
    book = load_workbook(path)
    sheet = book["development"]
    scope_column = next(cell.column for cell in sheet[1] if cell.value == "split")
    sheet.cell(2, scope_column, "test")
    book.save(path)
    book.close()
    with pytest.raises(ValueError, match="Source or split changed"):
        read_review(path, dev)
    for rows in (dev, [{**heldout, "label_status": "CONFIRMED", "label": "UNCERTAIN"}]):
        with pytest.raises(ValueError, match="confirmed development"):
            candidate_report(rows, 10)


def test_freeze_pins_dev_and_holdout_sources_but_accepts_later_test_review(cohort):
    dev, heldout = cohort
    rows = [{**row, "label_status": "CONFIRMED", "label": "CONTRADICTS"} for row in dev]
    config = FreezeConfig(
        retrieval="rule_plus_scope_diversity",
        k=10,
        model="fake-pin",
        provider="fixture",
        max_pairs=100,
        pair_timeout_seconds=10.0,
        total_timeout_seconds=60.0,
        input_usd_per_million=None,
        output_usd_per_million=None,
    )
    report = candidate_report(rows, 10)
    assert report["semantic_metrics"] is None
    assert set(report["methods"]) == {
        "runtime_v1",
        "scope_diversity_dev_v1",
        "rule_plus_scope_diversity",
    }
    old = freeze([*rows, heldout], config)
    assert old == freeze(
        [*rows, {**heldout, "label": "UNCERTAIN", "label_status": "CONFIRMED"}], config
    )
    edited = deepcopy(heldout)
    edited["feedback_a"]["content"] += " Changed."
    assert old["holdout_source_sha256"] != freeze([*rows, edited], config)["holdout_source_sha256"]
    assert (
        old["manifest_sha256"]
        != freeze([*rows, heldout], config.model_copy(update={"k": 5}))["manifest_sha256"]
    )
