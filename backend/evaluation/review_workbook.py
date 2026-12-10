"""Readable blind BA worksheet; export each completed sheet as UTF-8 CSV for import."""

import argparse
import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from evaluation.review_pack import SOURCE_COLUMNS

REVIEW_COLUMNS = {"label", "reviewer", "reviewed_at", "review_explanation", "review_confidence"}


def export_workbook(pack: Path, output: Path):
    if output.exists():
        raise ValueError("Never overwrite a reviewer workbook")
    workbook = Workbook()
    workbook.remove(workbook.active)
    for split in ("development", "test"):
        with (pack / f"{split}_blind_review.csv").open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            columns = reader.fieldnames
            if set(columns or []) != {"id"} | SOURCE_COLUMNS | REVIEW_COLUMNS:
                raise ValueError("Only blind worksheet columns are allowed")
            rows = list(reader)
        if any(row["split"] != split or any(row[k] for k in REVIEW_COLUMNS) for row in rows):
            raise ValueError("Export only blank blind worksheets, never suggested/reviewed labels")
        sheet = workbook.create_sheet(split)
        sheet.append(columns)
        for row in rows:
            sheet.append([row[k] for k in columns])
        sheet.freeze_panes = "D2"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.sheet_view.zoomScale = 70
        for index, name in enumerate(columns, 1):
            letter = sheet.cell(1, index).column_letter
            width = 52 if name.startswith("feedback_") or name == "review_explanation" else 24
            if name == "id":
                width = 48
            sheet.column_dimensions[letter].width = width
            if name in {"label", "review_confidence"}:
                values = (
                    "CONTRADICTS,NO_CONFLICT,UNCERTAIN" if name == "label" else "LOW,MEDIUM,HIGH"
                )
                validation = DataValidation(
                    type="list", formula1='"' + values + '"', allow_blank=True
                )
                validation.errorTitle = "Invalid review value"
                validation.error = "Choose one of the listed values."
                validation.showErrorMessage = True
                validation.errorStyle = "stop"
                sheet.add_data_validation(validation)
                validation.add(f"{letter}2:{letter}{sheet.max_row}")
        for row in sheet:
            sheet.row_dimensions[row[0].row].height = 100 if row[0].row > 1 else 36
            for cell in row:
                # Feedback is text, including strings beginning '='; never spreadsheet formulas.
                cell.data_type = "s"
                cell.number_format = "@"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if cell.row == 1:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="24527A")
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    workbook.save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pack", type=Path, default=Path(__file__).parent / "annotation/con_v1_blind"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    export_workbook(args.pack, args.output)


if __name__ == "__main__":
    main()
