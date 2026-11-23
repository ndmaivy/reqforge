from dataclasses import replace

import pytest

from app.core.exceptions import ImportFileError
from app.modules.feedback.file_extraction import ImportLimits, extract_direct, extract_isolated
from tests.fixtures.document_builders import docx, paragraph


def test_docx_headings_lists_table_and_vietnamese_keep_body_order():
    body = paragraph("Tiêu đề tài liệu", '<w:pStyle w:val="Title"/>')
    body += paragraph(
        "Tôi muốn đăng nhập bằng Google.",
        '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>',
    )
    body += paragraph("Không cho phép đăng nhập bằng Google.", '<w:pStyle w:val="ListBullet"/>')
    body += (
        "<w:tbl><w:tr><w:tc>"
        + paragraph("Phản hồi")
        + "</w:tc><w:tc>"
        + paragraph("context")
        + "</w:tc></w:tr><w:tr><w:tc>"
        + paragraph("Hiển thị thông báo.")
        + paragraph("Tiếp tục cùng một phản hồi.")
        + "</w:tc><w:tc>"
        + paragraph("Việt Nam")
        + "</w:tc></w:tr></w:tbl>"
    )
    body += paragraph("Yêu cầu xuất báo cáo.")
    result = extract_direct(docx(body), "vi.docx")
    rows = result["rows"]
    assert [row["fields"]["content"] for row in rows] == [
        "Tôi muốn đăng nhập bằng Google.",
        "Không cho phép đăng nhập bằng Google.",
        "Hiển thị thông báo.\nTiếp tục cùng một phản hồi.",
        "Yêu cầu xuất báo cáo.",
    ]
    assert rows[2]["fields"]["context"] == "Việt Nam"
    assert rows[2]["location"] == {"format": "DOCX", "table": 1, "row": 2}
    assert rows[-1]["location"]["paragraph"] == 4
    assert "DOCX_BOUNDARIES_REVIEW" in result["warnings"]


def test_custom_heading_styles_are_not_feedback_and_uncertain_title_is_unselected():
    styles = '<w:style w:styleId="Custom"><w:basedOn w:val="Heading1"/></w:style>'
    data = docx(
        paragraph("Heading", '<w:pStyle w:val="Custom"/>')
        + paragraph("Tên khảo sát")
        + paragraph("Phản hồi có dấu."),
        styles,
    )
    rows = extract_direct(data, "x.docx")["rows"]
    assert len(rows) == 2 and rows[0]["selected"] is False
    assert rows[0]["warnings"] == ["POSSIBLE_HEADING"]


def test_docx_line_break_is_not_split_into_two_feedbacks():
    body = "<w:p><w:r><w:t>Yêu cầu đầu</w:t><w:br/><w:t>phần tiếp theo.</w:t></w:r></w:p>"
    rows = extract_direct(docx(body), "x.docx")["rows"]
    assert len(rows) == 1 and rows[0]["fields"]["content"] == "Yêu cầu đầu\nphần tiếp theo."


def test_ambiguous_table_does_not_merge_independent_cells_without_warning():
    body = (
        "<w:tbl><w:tr><w:tc>"
        + paragraph("Ý kiến A.")
        + "</w:tc><w:tc>"
        + paragraph("Ý kiến B.")
        + "</w:tc></w:tr></w:tbl>"
    )
    rows = extract_direct(docx(body), "x.docx")["rows"]
    assert len(rows) == 2 and all("TABLE_CELLS_REVIEW" in row["warnings"] for row in rows)
    assert [r["location"]["column"] for r in rows] == [1, 2]


@pytest.mark.parametrize(
    "data,filename", [(b"bad", "x.docx"), (b"", "x.docx"), (b"bad", "x.docm"), (docx(""), "x.docx")]
)
def test_bad_empty_and_unsupported_documents(data, filename):
    with pytest.raises(ImportFileError):
        extract_direct(data, filename)


@pytest.mark.parametrize(
    "name", ["word/vbaProject.bin", "word/embeddings/oleObject.bin", "../evil.xml"]
)
def test_office_active_content_and_unsafe_paths_are_rejected(name):
    with pytest.raises(ImportFileError):
        extract_direct(docx(paragraph("Hello world."), extras={name: b"ignored"}), "x.docx")


def test_office_limits_and_xml_entities_fail_closed():
    content = docx(paragraph("A feedback.") + paragraph("Another feedback."))
    for limits in [
        replace(ImportLimits(), max_rows=1),
        replace(ImportLimits(), max_chars=3),
        replace(ImportLimits(), expanded_bytes=5),
        replace(ImportLimits(), max_bytes=5),
    ]:
        with pytest.raises(ImportFileError):
            extract_direct(content, "x.docx", limits)
    xml = b'<!DOCTYPE x [<!ENTITY x "unsafe">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>&x;</w:body></w:document>'
    with pytest.raises(ImportFileError):
        extract_direct(docx("", extras={"word/document.xml": xml}), "x.docx")


def test_real_isolated_parser_returns_candidates_without_database_or_files():
    result = extract_isolated(docx(paragraph("Phản hồi có dấu.")), "safe.docx", ImportLimits())
    assert result["rows"][0]["fields"]["content"] == "Phản hồi có dấu."


def test_pdf_lists_wraps_pages_and_source_positions():
    from tests.fixtures.document_builders import pdf

    content = pdf(
        [
            "1. Allow Google login.\nContinue the same feedback.\n2. Disallow Google login.",
            "1. Enable notifications.\n2. Disable notifications.",
        ]
    )
    result = extract_direct(content, "feedback.pdf")
    rows = result["rows"]
    assert len(rows) == 4
    assert "Continue the same feedback." in rows[0]["fields"]["content"]
    assert rows[2]["location"]["page"] == 2
    assert all("1." not in row["fields"]["content"] for row in rows)
    assert "PDF_READING_ORDER_REVIEW" in result["warnings"]


def test_pdf_plain_lines_are_one_paragraph_and_simple_table_has_content_header():
    from tests.fixtures.document_builders import pdf

    result = extract_direct(pdf(["One feedback spanning\nmultiple physical lines."]), "text.pdf")
    assert len(result["rows"]) == 1
    result = extract_direct(
        pdf(["content | context\nAllow login. | Customer\nDisable login. | Customer"]), "table.pdf"
    )
    assert len(result["rows"]) == 2
    assert result["rows"][0]["fields"]["content"] == "Allow login."
    assert "PDF_TABLE_REVIEW" in result["warnings"]


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("scan", "PDF_OCR_REQUIRED"),
        ("encrypted", "PDF_ENCRYPTED"),
        ("empty", "PDF_NO_TEXT"),
        ("bad", "INVALID_FILE"),
        ("active", "ACTIVE_CONTENT"),
        ("pages", "PAGE_LIMIT"),
    ],
)
def test_pdf_failures_are_explicit_and_do_not_attempt_ocr(kind, reason):
    from tests.fixtures.document_builders import pdf

    content = (
        b"broken"
        if kind == "bad"
        else pdf(
            ["" if kind in {"empty", "scan"} else "A feedback."] * (2 if kind == "pages" else 1),
            encrypted=kind == "encrypted",
            scanned=kind == "scan",
            javascript=kind == "active",
        )
    )
    with pytest.raises(ImportFileError) as error:
        extract_direct(content, "file.pdf", replace(ImportLimits(), max_pages=1))
    assert error.value.details["reason"] == reason


def test_mixed_pdf_scan_warns_on_skipped_page_and_unknown_layout_warns():
    from tests.fixtures.document_builders import pdf

    result = extract_direct(pdf(["1. Allow login.", ""], scanned=True), "mixed.pdf")
    assert len(result["rows"]) == 1 and "PDF_OCR_PAGE_2" in result["warnings"]
    from app.modules.feedback.file_extraction import pdf_blocks

    rows, warnings = pdf_blocks("Left column.     Right column.\nNext line.", 1)
    assert len(rows) == 1 and "PDF_COLUMNS_REVIEW" in warnings


def test_pdf_unicode_text_uses_its_actual_to_unicode_map():
    from tests.fixtures.document_builders import unicode_pdf

    text = "Tôi muốn đăng nhập bằng tài khoản Google."
    rows = extract_direct(unicode_pdf(text), "vietnamese.pdf")["rows"]
    assert rows[0]["fields"]["content"] == text


def test_ambiguous_pdf_columns_and_narrative_are_never_selected_implicitly():
    from app.modules.feedback.file_extraction import pdf_blocks

    rows, warnings = pdf_blocks(
        "Document title\n\n1. Left request.     2. Right request.\nMore left.     More right.", 3
    )
    assert len(rows) == 2 and not any(row["selected"] for row in rows)
    assert "PDF_COLUMNS_PAGE_3" in warnings
    assert all("PDF_BOUNDARIES_REVIEW" not in row["warnings"] for row in rows)
    assert "Right request" in rows[1]["fields"]["content"]  # Retain text, do not fabricate order.
    plain, hints = pdf_blocks("Narrative text that may not be a feedback.", 1)
    assert not plain[0]["selected"] and "PDF_PARAGRAPHS_REVIEW" in hints


def test_actual_manual_pdf_samples_keep_numbered_feedback_but_require_column_review():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[3] / "docs/manual_e2e/imp_con_file"
    structured = extract_direct((folder / "23_text_multi_page_vi.pdf").read_bytes(), "sample.pdf")
    assert len(structured["rows"]) == 4 and all(row["selected"] for row in structured["rows"])
    assert [row["location"]["page"] for row in structured["rows"]] == [1, 1, 2, 2]
    assert "Nội dung xuống dòng" in structured["rows"][1]["fields"]["content"]
    assert structured["warnings"].count("PDF_BOUNDARIES_REVIEW") == 1
    columns = extract_direct((folder / "24_ambiguous_columns_vi.pdf").read_bytes(), "columns.pdf")
    assert len(columns["rows"]) == 2 and not any(row["selected"] for row in columns["rows"])
    assert "PDF_COLUMNS_PAGE_1" in columns["warnings"]


def test_legacy_parent_parser_version_remains_reproducible_until_authorized_restart():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[3] / "docs/manual_e2e/imp_con_file"
    content = (folder / "24_ambiguous_columns_vi.pdf").read_bytes()
    legacy = extract_direct(content, "columns.pdf", version="feedback_document_v1")
    current = extract_direct(content, "columns.pdf")
    assert legacy["version"] == "feedback_document_v1"
    assert len(legacy["rows"]) == 2 and sum(row["selected"] for row in legacy["rows"]) == 1
    assert legacy["warnings"] == ["PDF_READING_ORDER_REVIEW", "PDF_COLUMNS_REVIEW"]
    assert all("PDF_BOUNDARIES_REVIEW" in row["warnings"] for row in legacy["rows"])
    assert current["version"] == "feedback_document_v2"
    assert not any(row["selected"] for row in current["rows"])


def test_spawned_parser_honors_missing_legacy_parent_marker_and_new_parent_marker():
    import json
    import multiprocessing
    from dataclasses import asdict

    from app.modules.feedback.file_extraction import _worker
    from tests.fixtures.document_builders import pdf

    content = pdf(["1. Left request.     2. Right request."])
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker, args=(sender, content, "old.pdf", asdict(ImportLimits()))
    )
    process.start()
    sender.close()
    try:
        assert receiver.poll(10)
        result = json.loads(receiver.recv_bytes(8 * 1024 * 1024))["result"]
        assert result["version"] == "feedback_document_v1" and result["rows"][0]["selected"]
    finally:
        receiver.close()
        process.join(2)
        if process.is_alive():
            process.terminate()
            process.join(2)
        process.close()
    result = extract_isolated(content, "new.pdf", ImportLimits())
    assert result["version"] == "feedback_document_v2" and not result["rows"][0]["selected"]
