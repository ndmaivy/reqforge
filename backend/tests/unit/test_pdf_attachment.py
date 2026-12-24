import io
from unittest.mock import patch

import pytest

from app.core.exceptions import ImportFileError
from app.modules.documents.pdf_attachment import inspect_pdf
from tests.fixtures.document_builders import pdf


def test_attachment_validation_never_extracts_or_decodes_content_streams():
    raw = pdf(["This is not a Feedback list.", "Another source page."])
    with (
        patch("pypdf._page.PageObject.extract_text", side_effect=AssertionError("No extraction")),
        patch("pypdf._page.PageObject.get_contents", side_effect=AssertionError("No decoding")),
    ):
        assert inspect_pdf(raw, 10_000_000, 50) == {"pages": 2}


def test_attachment_page_limit_remains_enforced_without_ocr():
    with pytest.raises(ImportFileError) as caught:
        inspect_pdf(pdf(["Page one.", "Page two."]), 10_000_000, 1)
    assert caught.value.details["reason"] == "PAGE_LIMIT"


def test_safe_pdf_links_are_not_misclassified_as_active_scripts():
    from pypdf import PdfWriter
    from pypdf.annotations import Link

    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_annotation(0, Link(rect=(0, 0, 10, 10), url="https://example.test/source"))
    stream = io.BytesIO()
    writer.write(stream)
    assert inspect_pdf(stream.getvalue(), 10_000_000, 50)["pages"] == 1
