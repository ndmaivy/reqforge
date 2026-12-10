from unittest.mock import patch

import pytest

from app.modules.feedback.file_extraction import ImportLimits, extract_direct
from app.modules.feedback.source_geometry import ocr_geometry, text_geometry, valid_rect
from tests.fixtures.document_builders import pdf


def test_text_rectangles_have_valid_page_coordinates_and_not_cross_page():
    content = pdf(["1. First feedback.", "1. First feedback."])
    rows = extract_direct(content, "x.pdf")["rows"]
    assert len(rows) == 2
    assert all(row["geometry"]["trusted"] for row in rows)
    assert rows[0]["geometry"]["rects"] == rows[1]["geometry"]["rects"]
    assert all(valid_rect(r) for row in rows for r in row["geometry"]["rects"])


def test_duplicate_on_same_page_and_rotated_pdf_are_conservative():
    import io

    from pypdf import PdfReader, PdfWriter

    content = pdf(["1. Repeated feedback.\n2. Repeated feedback."])
    assert all(not row["geometry"]["trusted"] for row in extract_direct(content, "x.pdf")["rows"])
    reader = PdfReader(io.BytesIO(pdf(["1. A feedback."])))
    reader.pages[0].rotate(90)
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    stream = io.BytesIO()
    writer.write(stream)
    result = text_geometry(
        stream.getvalue(), [{"location": {"page": 1}, "fields": {"content": "A feedback."}}]
    )
    assert result[0]["reason"] == "PAGE_TRANSFORM_REQUIRES_REVIEW"


def test_ocr_boxes_and_render_transform_preserve_true_position():
    words = [
        {"text": "1.", "box": [10, 20, 10, 10]},
        {"text": "Thông", "box": [30, 20, 40, 10]},
        {"text": "báo.", "box": [80, 20, 30, 10]},
    ]
    result = ocr_geometry(words, "Thông báo.", 200, 100)
    assert result["trusted"] and result["render_dpi"] == 300
    assert result["rects"] == [[0.15, 0.2, 0.35, 0.3], [0.4, 0.2, 0.55, 0.3]]
    assert not ocr_geometry(words + words, "Thông báo.", 200, 100)["trusted"]
    assert not ocr_geometry(words, "Thông báo.", 200, 100, low_quality=True)["trusted"]
    assert not ocr_geometry(words, "báo", 200, 100)["trusted"]
    assert not ocr_geometry(words, "Thông báo.", 0, 100)["trusted"]


def test_scanned_pdf_row_keeps_tsv_geometry_before_human_edit():
    from unittest.mock import Mock

    with (
        patch("app.modules.feedback.local_ocr.open_document", return_value=(Mock(), "tesseract")),
        patch(
            "app.modules.feedback.local_ocr.recognize_page",
            return_value=(
                "1. Thông báo.",
                False,
                {
                    "width": 200,
                    "height": 100,
                    "words": [
                        {"text": "1.", "box": [10, 20, 10, 10]},
                        {"text": "Thông", "box": [30, 20, 40, 10]},
                        {"text": "báo.", "box": [80, 20, 30, 10]},
                    ],
                },
            ),
        ),
    ):
        row = extract_direct(pdf([""], scanned=True), "scan.pdf", ImportLimits(pdf_ocr=True))[
            "rows"
        ][0]
    assert not row["selected"] and row["geometry"]["trusted"]
    assert row["fields"]["content"] == "Thông báo."


@pytest.mark.parametrize(
    "rect", [[0, 0, 1, 1], [-1, 0, 1, 1], [0, 0, 0, 1], [0, 0, float("nan"), 1]]
)
def test_rectangles_fail_closed(rect):
    assert valid_rect(rect) == (rect == [0, 0, 1, 1])


def test_real_embedded_vietnamese_font_preserves_quote_and_geometry():
    from pathlib import Path

    path = (
        Path(__file__).parents[3] / "docs/manual_e2e_samples/source_documents_phase1/01_text_vi.pdf"
    )
    result = extract_direct(path.read_bytes(), path.name)
    assert len(result["rows"]) == 3
    assert result["rows"][0]["fields"]["content"] == "Tôi muốn đăng nhập bằng tài khoản Google."
    assert all(row["geometry"]["trusted"] for row in result["rows"])


def test_geometry_engine_failure_keeps_text_reviewable_without_guessing():
    rows = [{"fields": {"content": "A quote."}, "location": {"page": 1}}]
    with patch("app.modules.feedback.source_geometry._text_geometry", side_effect=RuntimeError):
        result = text_geometry(b"%PDF-test", rows)
    assert result == [
        {
            "version": "source_geometry_v1",
            "trusted": False,
            "reason": "PDF_GEOMETRY_UNAVAILABLE",
            "rects": [],
        }
    ]
