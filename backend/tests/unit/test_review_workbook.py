import csv

import pytest
from openpyxl import load_workbook

from evaluation.review_workbook import export_workbook


def test_workbook_keeps_all_blind_sources_blank_reviews_and_no_formulas(tmp_path):
    from evaluation.contradictions import DEFAULT_DATASET, read_dataset
    from evaluation.review_pack import source_fields, write_pack

    rows = read_dataset(DEFAULT_DATASET)
    # Exercise spreadsheet injection handling without touching the versioned dataset.
    rows[0]["feedback_a"]["content"] = '=HYPERLINK("https://invalid.example")'
    pack, output = tmp_path / "pack", tmp_path / "review.xlsx"
    write_pack(rows, DEFAULT_DATASET, pack)
    export_workbook(pack, output)
    book = load_workbook(output)
    assert book.sheetnames == ["development", "test"]
    by_id = {row["id"]: row for row in rows}
    for split, count in (("development", 168), ("test", 72)):
        sheet = book[split]
        assert sheet.max_row == count + 1 and sheet.freeze_panes == "D2"
        columns = [cell.value for cell in sheet[1]]
        assert "proposed_label" not in columns
        assert len(sheet.data_validations.dataValidation) == 2
        for cells in list(sheet)[1:]:
            record = dict(zip(columns, [cell.value for cell in cells], strict=True))
            expected = source_fields(by_id[record["id"]])
            for key, value in expected.items():
                assert (record[key] or "") == (value or "")
            assert all(
                record[key] is None
                for key in (
                    "label",
                    "reviewer",
                    "reviewed_at",
                    "review_explanation",
                    "review_confidence",
                )
            )
            assert all(cell.data_type != "f" for cell in cells)
    book.close()
    with pytest.raises(ValueError, match="overwrite"):
        export_workbook(pack, output)
    source = pack / "development_blind_review.csv"
    with source.open(encoding="utf-8-sig", newline="") as handle:
        records = list(csv.DictReader(handle))
    records[0]["label"] = "CONTRADICTS"
    with source.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    with pytest.raises(ValueError, match="blank"):
        export_workbook(pack, tmp_path / "refused.xlsx")
