from contextlib import closing
from unittest.mock import Mock

import pytest

from app.core.exceptions import ImportFileError
from app.modules.feedback import local_ocr
from app.modules.feedback.file_extraction import ImportLimits, extract_direct
from tests.fixtures.document_builders import pdf

HEADER = "level\tblock_num\tpar_num\tline_num\tconf\ttext\n"


def test_tsv_groups_wrapped_lines_and_separate_paragraphs():
    text, low = local_ocr.parse_tsv(
        HEADER + "5\t1\t1\t1\t95\tTiếng Việt\n"
        "5\t1\t1\t2\t45\tcó dấu.\n5\t1\t2\t1\t98\tÝ kiến khác.\n",
        1000,
    )
    assert text == "Tiếng Việt\ncó dấu.\n\nÝ kiến khác."
    assert low


def test_pdf_text_does_not_initialize_local_ocr(monkeypatch):
    engine = Mock(side_effect=AssertionError("Unexpected OCR"))
    monkeypatch.setattr(local_ocr, "open_document", engine)
    result = extract_direct(pdf(["1. Usable text."]), "x.pdf", ImportLimits(pdf_ocr=True))
    assert result["rows"][0]["selected"]
    engine.assert_not_called()


def test_scanned_pages_keep_order_and_warn_on_blank_or_low_quality(monkeypatch):
    document = Mock()
    monkeypatch.setattr(local_ocr, "open_document", lambda _: (document, "tesseract"))
    recognize = Mock(side_effect=[("1. Phản hồi có dấu.", True), ("", False)])
    monkeypatch.setattr(local_ocr, "recognize_page", recognize)
    result = extract_direct(
        pdf(["1. Text control.", "", ""], scanned=True), "x.pdf", ImportLimits(pdf_ocr=True)
    )
    assert [call.args[2] for call in recognize.call_args_list] == [2, 3]
    native, scanned = result["rows"]
    assert native["selected"] and not scanned["selected"]
    assert scanned["location"]["page"] == 2
    assert scanned["fields"]["content"] == "Phản hồi có dấu."
    assert "PDF_OCR_LOW_QUALITY" in scanned["warnings"]
    assert "PDF_OCR_EMPTY_PAGE_3" in result["warnings"]
    document.close.assert_called_once()


def test_no_text_and_page_budget(monkeypatch):
    monkeypatch.setattr(local_ocr, "MAX_PAGES", 1)
    monkeypatch.setattr(local_ocr, "open_document", lambda _: (Mock(), "tesseract"))
    monkeypatch.setattr(local_ocr, "recognize_page", lambda *_: ("", False))
    for pages, reason in [([""], "OCR_NO_TEXT"), (["", ""], "OCR_PAGE_LIMIT")]:
        with pytest.raises(ImportFileError) as err:
            extract_direct(pdf(pages), "x.pdf", ImportLimits(pdf_ocr=True))
        assert err.value.details["reason"] == reason


def test_missing_tesseract(monkeypatch):
    monkeypatch.setattr(local_ocr.shutil, "which", lambda _: None)
    with pytest.raises(ImportFileError) as err:
        local_ocr.open_document(b"")
    assert err.value.details["reason"] == "OCR_UNAVAILABLE"


def test_pdfium_renders_without_temp_files():
    pdfium = pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")
    with closing(pdfium.PdfDocument(pdf([""], scanned=True))) as document:
        assert local_ocr.render_page(document, 1).startswith(b"\x89PNG")
