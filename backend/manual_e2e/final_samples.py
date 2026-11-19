"""Create synthetic local files only. No app startup, database, HTTP or AI calls."""

import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

DESTINATION = Path(__file__).resolve().parents[2] / "docs/manual_e2e/imp_con_file"
DEPENDENCIES = Path("/private/tmp/reqforge-final-manual-deps")
sys.path.insert(0, str(DEPENDENCIES))


def word(paragraphs, table=None):
    blocks = []
    for text, style in paragraphs:
        properties = f'<w:pStyle w:val="{style}"/>' if style else ""
        if style in {"Numbered", "Bulleted"}:
            number = "1" if style == "Numbered" else "2"
            properties += f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{number}"/></w:numPr>'
        runs = "<w:br/>".join(f"<w:t>{escape(line)}</w:t>" for line in text.split("\n"))
        blocks.append(f"<w:p><w:pPr>{properties}</w:pPr><w:r>{runs}</w:r></w:p>")
    if table:
        rows = []
        for values in table:
            cells = "".join(
                '<w:tc><w:tcPr><w:tcW w:w="4500" w:type="dxa"/></w:tcPr>'
                f"<w:p><w:r><w:t>{escape(value)}</w:t></w:r></w:p></w:tc>"
                for value in values
            )
            rows.append(f"<w:tr>{cells}</w:tr>")
        blocks.append("<w:tbl><w:tblPr/><w:tblGrid/>" + "".join(rows) + "</w:tbl>")
    document = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + "".join(blocks) + "<w:sectPr/></w:body></w:document>"
    )
    types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
        'officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
        'officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-'
        'officedocument.wordprocessingml.numbering+xml"/></Types>'
    )
    relationship = "http://schemas.openxmlformats.org/package/2006/relationships"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    styles = (
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/>'
        '<w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style></w:styles>'
    )
    numbering = (
        '<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
        '<w:abstractNum w:abstractNumId="2"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="2"/></w:num></w:numbering>'
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in {
            "[Content_Types].xml": types,
            "_rels/.rels": f'<Relationships xmlns="{relationship}"><Relationship Id="rId1" '
            f'Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>',
            "word/document.xml": document,
            "word/styles.xml": styles,
            "word/numbering.xml": numbering,
            "word/_rels/document.xml.rels": f'<Relationships xmlns="{relationship}">'
            f'<Relationship Id="rId1" Type="{office}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{office}/numbering" Target="numbering.xml"/>'
            "</Relationships>",
        }.items():
            archive.writestr(name, text.encode())
    return output.getvalue()


def text_pdf(pages):
    """Embed a subset of local open DejaVu font, including Vietnamese and ToUnicode."""
    import site

    from fontTools import subset
    from fontTools.ttLib import TTFont
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    font_path = next(
        path
        for root in site.getsitepackages()
        if (path := Path(root) / "matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf").is_file()
    )
    font = TTFont(font_path)
    characters = sorted({ord(char) for page in pages for line in page for char in line})
    options = subset.Options()
    options.drop_tables += ["FFTM"]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=characters)
    subsetter.subset(font)
    font_bytes = io.BytesIO()
    font.save(font_bytes)
    scale = 1000 / font["head"].unitsPerEm
    cmap = font.getBestCmap()
    writer = PdfWriter()

    def stream(content):
        value = DecodedStreamObject()
        value.set_data(content)
        return value

    def dictionary(**values):
        return DictionaryObject({NameObject("/" + key): value for key, value in values.items()})

    n = NumberObject
    font_file = stream(font_bytes.getvalue())
    font_file[NameObject("/Length1")] = n(len(font_bytes.getvalue()))
    descriptor = dictionary(
        Type=NameObject("/FontDescriptor"),
        FontName=NameObject("/RFTEST+DejaVuSans"),
        Flags=n(32),
        FontBBox=ArrayObject(
            [
                n(round(getattr(font["head"], key) * scale))
                for key in ("xMin", "yMin", "xMax", "yMax")
            ]
        ),
        ItalicAngle=n(0),
        Ascent=n(round(font["hhea"].ascent * scale)),
        Descent=n(round(font["hhea"].descent * scale)),
        CapHeight=n(730),
        StemV=n(80),
        FontFile2=writer._add_object(font_file.flate_encode()),
    )
    mapping = bytearray((max(characters) + 1) * 2)
    widths = ArrayObject()
    for code in characters:
        glyph = cmap[code]
        mapping[2 * code : 2 * code + 2] = font.getGlyphID(glyph).to_bytes(2, "big")
        widths.extend([n(code), ArrayObject([n(round(font["hmtx"][glyph][0] * scale))])])
    descendant = dictionary(
        Type=NameObject("/Font"),
        Subtype=NameObject("/CIDFontType2"),
        BaseFont=NameObject("/RFTEST+DejaVuSans"),
        CIDSystemInfo=dictionary(
            Registry=TextStringObject("Adobe"),
            Ordering=TextStringObject("Identity"),
            Supplement=n(0),
        ),
        FontDescriptor=writer._add_object(descriptor),
        CIDToGIDMap=writer._add_object(stream(bytes(mapping)).flate_encode()),
        DW=n(500),
        W=widths,
    )
    unicode_map = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
        "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
        "1 beginbfrange <0000> <FFFF> <0000> endbfrange\n"
        "endcmap CMapName currentdict /CMap defineresource pop end end"
    )
    font_object = dictionary(
        Type=NameObject("/Font"),
        Subtype=NameObject("/Type0"),
        BaseFont=NameObject("/RFTEST+DejaVuSans"),
        Encoding=NameObject("/Identity-H"),
        DescendantFonts=ArrayObject([writer._add_object(descendant)]),
        ToUnicode=writer._add_object(stream(unicode_map.encode())),
    )
    for lines in pages:
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = dictionary(
            Font=dictionary(F1=writer._add_object(font_object))
        )
        commands = ["BT /F1 11 Tf 40 780 Td 20 TL"]
        commands.extend("<" + line.encode("utf-16-be").hex() + "> Tj T*" for line in lines)
        commands.append("ET")
        page[NameObject("/Contents")] = writer._add_object(stream("\n".join(commands).encode()))
    output = io.BytesIO()
    writer.write(output)
    writer.close()
    font.close()
    return output.getvalue()


def main():
    from openpyxl import Workbook
    from PIL import Image, ImageDraw, ImageFont
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

    entries = {}
    descriptions = {}

    def add(name, data, purpose):
        entries[name] = data
        descriptions[name] = purpose

    def csv_file(name, contents, context, purpose):
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["content", "source", "user_segment", "context", "notes", "feedback_date"])
        for text in contents:
            writer.writerow(
                [
                    text,
                    name,
                    "TEST",
                    context,
                    "Dữ liệu giả lập, không nhạy cảm",
                    "2026-01-15T08:00:00Z",
                ]
            )
        add(name, output.getvalue().encode("utf-8-sig"), purpose)

    csv_file(
        "01_import_A.csv",
        [
            "Tôi cần tìm kiếm phản hồi theo nội dung.",
            "Hiển thị số lượng phản hồi trong mỗi Project.",
            "Cho phép sắp xếp phản hồi mới nhất trước.",
        ],
        "IMP-A",
        "3 dòng; giữ nguyên để kiểm tra History, Origin, lọc và Undo B độc lập",
    )
    csv_file(
        "02_import_B_undo.csv",
        ["Hiển thị hướng dẫn sử dụng ngắn gọn.", "Thêm chú thích cho nút tải file."],
        "IMP-B",
        "2 dòng; không Analyze/review, dành riêng Undo",
    )
    csv_file(
        "03_preview_edit_drop.csv",
        [
            "Tôi cần xem trước nội dung đã tải.",
            "SỬA DÒNG NÀY trong preview trước khi xác nhận.",
            "BỎ DÒNG NÀY, không đưa vào database.",
        ],
        "FILE-PREVIEW",
        "3 dòng; sửa dòng 2, bỏ dòng 3, xác nhận tạo 2 Feedback",
    )
    pair = ["Cho phép đăng nhập bằng Google.", "Không cho phép đăng nhập bằng Google."]
    for filename, context, purpose in [
        (
            "10_con_keep_A.csv",
            "CON-KEEP-A",
            "Giữ A, loại B; đọc UUID/vị trí panel, không suy từ thứ tự file",
        ),
        ("11_con_keep_B.csv", "CON-KEEP-B", "Giữ B, loại A trong Project riêng"),
        (
            "12_con_clarification.csv",
            "CON-CLARIFY",
            "Cần làm rõ; không loại bên nào; không Analyze trước",
        ),
        (
            "13_con_concurrent.csv",
            "CON-CONCURRENT",
            "Hai BA cùng panel/cặp, chỉ một quyết định thành công",
        ),
        (
            "14_dependency_analysis.csv",
            "CON-ANALYSIS",
            "Analyze trước; Undo/exclusion phải bị chặn dependency 409",
        ),
        (
            "15_dependency_validation_NEW.csv",
            "CON-VALIDATION",
            "Không Analyze; Validate Requirement thủ công để tạo dependency cho Feedback NEW",
        ),
        (
            "16_con_stale_edit.csv",
            "CON-STALE",
            "BA mở panel; người khác sửa Feedback rồi BA gửi token cũ",
        ),
    ]:
        csv_file(filename, pair, context, purpose)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Phản hồi TEST"
    sheet.append(["content", "source", "context"])
    for text in [
        "Tôi cần xem tổng số lần Import.",
        "Cho phép mở chi tiết file nguồn.",
        "Hiển thị cảnh báo trước khi hoàn tác.",
    ]:
        sheet.append([text, "XLSX TEST", "FILE-XLSX"])
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    add("20_feedback.xlsx", output.getvalue(), "3 Feedback riêng biệt trong active worksheet")
    add(
        "21_structured_vi.docx",
        word(
            [
                ("KHẢO SÁT PHẢN HỒI — DỮ LIỆU TEST", "Title"),
                ("Nhu cầu sử dụng", "Heading1"),
                ("Tôi cần đăng nhập bằng email.", "Numbered"),
                ("Cho phép lưu bản nháp phản hồi.", "Numbered"),
                ("Hiển thị cảnh báo khi thiếu nội dung.", "Bulleted"),
                (
                    "Tôi cần xem báo cáo hàng tháng.\nBáo cáo phải giữ nguyên dấu tiếng Việt.",
                    "Bulleted",
                ),
            ],
            [
                ["content", "context"],
                ["Cho phép tải danh sách phản hồi.", "DOCX-table"],
                ["Hiển thị số dòng trước khi nhập.", "DOCX-table"],
            ],
        ),
        "6 Feedback; Title/Heading bị bỏ; 2 đánh số + 2 bullet + 2 hàng bảng; "
        "xuống dòng không tách",
    )
    add(
        "22_ambiguous_vi.docx",
        word(
            [
                ("Tổng hợp góp ý tháng này", ""),
                ("Cần trang hướng dẫn dễ tìm.", ""),
                ("Một đoạn khác có thể là nhu cầu riêng.", ""),
            ],
            [["Ý kiến bên trái.", "Ý kiến bên phải."]],
        ),
        "Cảnh báo heading không style (mặc định bỏ chọn) và bảng không header; BA xem/sửa/bỏ",
    )
    text = text_pdf(
        [
            [
                "1. Tôi cần tìm Feedback theo tên file.",
                "2. Cho phép xem trước danh sách phản hồi.",
                "Nội dung xuống dòng này vẫn thuộc phản hồi số hai.",
            ],
            [
                "1. Hiển thị thời gian nhập file chính xác.",
                "2. Cho phép mở nguồn của từng phản hồi.",
            ],
        ]
    )
    add(
        "23_text_multi_page_vi.pdf",
        text,
        "PDF text 2 trang, 4 Feedback; trang 1 dòng tiếp nối thuộc mục 2",
    )
    add(
        "24_ambiguous_columns_vi.pdf",
        text_pdf(
            [
                [
                    "Bảng góp ý cần BA kiểm tra",
                    "1. Cần thông báo.       2. Cần báo cáo.",
                    "Nội dung cột trái.       Nội dung cột phải.",
                ]
            ]
        ),
        "PDF khoảng trắng/cột mơ hồ; không khẳng định số Feedback; cần review cảnh báo/thứ tự",
    )
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    image = Image.new("RGB", (1200, 350), "white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (35, 70),
        "SCAN TEST - Can OCR de trich xuat.\nKhong co text layer trong PDF.",
        fill="black",
        font=ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 32),
    )
    raster = DecodedStreamObject()
    raster.set_data(image.tobytes())
    raster.update(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(image.width),
                NameObject("/Height"): NumberObject(image.height),
                NameObject("/BitsPerComponent"): NumberObject(8),
                NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/XObject"): DictionaryObject(
                {NameObject("/Im1"): writer._add_object(raster.flate_encode())}
            )
        }
    )
    content = DecodedStreamObject()
    content.set_data(b"q 510 0 0 149 40 550 cm /Im1 Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = io.BytesIO()
    writer.write(output)
    writer.close()
    add(
        "25_scan_no_text.pdf",
        output.getvalue(),
        "Ảnh thật trong PDF, không text layer: cần OCR, không tạo batch",
    )
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(text)))
    writer.encrypt("synthetic-document-only")
    output = io.BytesIO()
    writer.write(output)
    writer.close()
    add(
        "26_encrypted.pdf",
        output.getvalue(),
        "PDF khóa, ứng dụng phải từ chối; không cần nhập password",
    )
    add(
        "27_corrupt.pdf",
        b"%PDF-1.7\nINTENTIONALLY INVALID SYNTHETIC TEST FILE\n",
        "File lỗi có chủ đích",
    )
    add("28_empty.pdf", b"", "File rỗng, phải từ chối")
    writer = PdfWriter()
    for _ in range(51):
        writer.add_blank_page(width=595, height=842)
    output = io.BytesIO()
    writer.write(output)
    writer.close()
    add("29_too_many_pages.pdf", output.getvalue(), "51 trang, vượt default 50 trang, phải từ chối")
    DESTINATION.mkdir(parents=True, exist_ok=True)
    assert not any((DESTINATION / name).exists() for name in [*entries, "samples_manifest.json"]), (
        "Refusing to overwrite existing Manual sample files"
    )
    manifest = []
    for name, data in entries.items():
        with (DESTINATION / name).open("xb") as file:
            file.write(data)
        manifest.append(
            {
                "filename": name,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "purpose": descriptions[name],
            }
        )
    (DESTINATION / "samples_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )
    print("CREATED_SYNTHETIC_LOCAL_FILES", len(manifest), "No database or business API used.")


if __name__ == "__main__":
    main()
