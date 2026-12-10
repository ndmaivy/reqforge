"""Bounded, deterministic document candidates. Local processing without network or LLM."""

import csv
import io
import json
import re
import unicodedata
import zipfile
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

from app.core.exceptions import ImportFileError
from app.modules.feedback import local_ocr

EXTRACTION_VERSION = "feedback_document_v2"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LIST = re.compile(r"^\s*(?:\d{1,5}[.)]|[•●○▪‣*\-])\s+(.+)$")


@dataclass(frozen=True)
class ImportLimits:
    max_bytes: int = 5 * 1024 * 1024
    max_rows: int = 500
    max_chars: int = 300_000
    max_pages: int = 50
    expanded_bytes: int = 30 * 1024 * 1024
    timeout_seconds: int = 20
    pdf_ocr: bool = False


def fail(reason, message):
    raise ImportFileError(message, {"reason": reason})


def label(value):
    text = unicodedata.normalize("NFKD", str(value)).casefold().replace("đ", "d")
    return re.sub(r"[^\w]+", "_", "".join(c for c in text if not unicodedata.combining(c))).strip(
        "_"
    )


def checked_zip(content, limits):
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
        infos = archive.infolist()
        if len(infos) > 2000 or sum(i.file_size for i in infos) > limits.expanded_bytes:
            fail("ARCHIVE_LIMIT", "Expanded Office document exceeds the import limit")
        names = [i.filename for i in infos]
        if len(set(names)) != len(names):
            fail("INVALID_FILE", "Duplicate archive entries are unsupported")
        for info in infos:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts or info.flag_bits & 1:
                fail("INVALID_FILE", "Unsafe Office archive")
            if any(
                part in info.filename.lower() for part in ("vbaproject", "activex/", "embeddings/")
            ):
                fail("ACTIVE_CONTENT", "Macros and embedded objects are unsupported")
        return archive
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise ImportFileError("Invalid Office document", {"reason": "INVALID_FILE"}) from exc


def xml(archive, name):
    from defusedxml.ElementTree import fromstring

    return fromstring(
        archive.read(name), forbid_dtd=True, forbid_entities=True, forbid_external=True
    )


def paragraph_text(node):
    return "".join(
        item.text or "" if item.tag == W + "t" else "\n" if item.tag == W + "br" else "\t"
        for item in node.iter()
        if item.tag in {W + "t", W + "br", W + "tab"}
    ).strip()


def extract_docx(content, limits):
    rows, warnings = [], ["DOCX_BOUNDARIES_REVIEW"]
    with checked_zip(content, limits) as archive:
        if (
            "word/document.xml" not in archive.namelist()
            or "[Content_Types].xml" not in archive.namelist()
        ):
            fail("INVALID_FILE", "This is not a DOCX document")
        types = xml(archive, "[Content_Types].xml")
        if not any("wordprocessingml.document.main+xml" in str(n.attrib) for n in types):
            fail("INVALID_FILE", "The Word document type is unsupported")
        styles = {}
        if "word/styles.xml" in archive.namelist():
            for style in xml(archive, "word/styles.xml").findall(W + "style"):
                styles[style.get(W + "styleId")] = style

        def style_chain(identifier):
            seen = set()
            while identifier and identifier not in seen and len(seen) < 20:
                seen.add(identifier)
                node = styles.get(identifier)
                if node is None:
                    break
                name = node.find(W + "name")
                if name is not None:
                    seen.add(name.get(W + "val", ""))
                if node.find(".//" + W + "outlineLvl") is not None:
                    seen.add("Heading")
                base = node.find(W + "basedOn")
                identifier = base.get(W + "val") if base is not None else None
            return {label(item) for item in seen}

        body = xml(archive, "word/document.xml").find(W + "body")
        if body is None:
            fail("INVALID_FILE", "Word document has no body")
        paragraph, table = 0, 0
        for block in body:
            if block.tag == W + "p":
                paragraph += 1
                text = paragraph_text(block)
                if not text:
                    continue
                style = block.find("./" + W + "pPr/" + W + "pStyle")
                chain = style_chain(style.get(W + "val", "") if style is not None else "")
                if (
                    any(
                        value in {"title", "subtitle", "tieu_de"} or value.startswith("heading")
                        for value in chain
                    )
                    or block.find("./" + W + "pPr/" + W + "outlineLvl") is not None
                ):
                    continue
                numbered = block.find("./" + W + "pPr/" + W + "numPr") is not None or any(
                    "list" in s for s in chain
                )
                probable_title = (
                    not rows
                    and not numbered
                    and len(text) <= 160
                    and not text.endswith((".", "!", "?"))
                )
                rows.append(
                    candidate(
                        text,
                        {"format": "DOCX", "paragraph": paragraph},
                        ["POSSIBLE_HEADING"] if probable_title else [],
                    )
                )
                if probable_title:
                    rows[-1]["selected"] = False
            elif block.tag == W + "tbl":
                table += 1
                matrix = [
                    [
                        "\n".join(paragraph_text(p) for p in cell.findall(W + "p")).strip()
                        for cell in row.findall(W + "tc")
                    ]
                    for row in block.findall(W + "tr")
                ]
                rows.extend(table_candidates(matrix, {"format": "DOCX", "table": table}))
            if len(rows) > limits.max_rows:
                fail("ROW_LIMIT", "Too many extracted feedback candidates")
    return rows, warnings


def candidate(text, location, warnings=None, fields=None):
    return {
        "id": "",
        "fields": {"content": text, **(fields or {})},
        "location": location,
        "warnings": warnings or [],
        "selected": True,
    }


def table_candidates(matrix, location):
    if not matrix:
        return []
    aliases = {
        "content": "content",
        "feedback": "content",
        "phan_hoi": "content",
        "noi_dung": "content",
        "source": "source",
        "context": "context",
        "notes": "notes",
        "user_segment": "user_segment",
        "feedback_date": "feedback_date",
    }
    headers = [aliases.get(label(v)) for v in matrix[0]]
    rows = []
    if headers.count("content") == 1:
        for number, values in enumerate(matrix[1:], 2):
            data = {key: value for key, value in zip(headers, values, strict=False) if key}
            if any(values):
                rows.append(
                    candidate(data.pop("content", ""), {**location, "row": number}, fields=data)
                )
    else:
        for number, values in enumerate(matrix, 1):
            for column, text in enumerate(values, 1):
                if text.strip():
                    rows.append(
                        candidate(
                            text,
                            {**location, "row": number, "column": column},
                            ["TABLE_CELLS_REVIEW"],
                        )
                    )
    return rows


def extract_tabular(content, suffix, limits):
    if suffix == ".csv":
        try:
            reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
            if not reader.fieldnames or "content" not in reader.fieldnames:
                fail("MISSING_CONTENT_COLUMN", "Import file must contain a 'content' column")
            rows = []
            for number, row in enumerate(reader, 2):
                if any(str(value or "").strip() for value in row.values()):
                    rows.append(
                        candidate(
                            row.get("content"),
                            {"format": "CSV", "row": number},
                            fields={
                                key: row.get(key)
                                for key in (
                                    "source",
                                    "context",
                                    "notes",
                                    "user_segment",
                                    "feedback_date",
                                )
                            },
                        )
                    )
                if len(rows) > limits.max_rows:
                    fail("ROW_LIMIT", "Too many import rows")
            return rows, []
        except (UnicodeError, csv.Error) as exc:
            raise ImportFileError("CSV must be valid UTF-8", {"reason": "INVALID_FILE"}) from exc
    from openpyxl import load_workbook

    with checked_zip(content, limits):
        pass
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        if sheet is None or (sheet.max_column or 0) > 64:
            fail("COLUMN_LIMIT", "Empty or overly wide worksheet")
        iterator = sheet.iter_rows(values_only=True)
        headers = [str(v).strip() if v is not None else "" for v in next(iterator, [])]
        if "content" not in headers:
            fail("MISSING_CONTENT_COLUMN", "Import file must contain a 'content' column")
        rows = []
        for number, values in enumerate(iterator, 2):
            if number > limits.max_rows + 2:
                fail("ROW_LIMIT", "Worksheet exceeds the row limit")
            if any(v is not None and str(v).strip() for v in values):
                data = dict(zip(headers, values, strict=False))
                if hasattr(data.get("feedback_date"), "isoformat"):
                    data["feedback_date"] = data["feedback_date"].isoformat()
                rows.append(
                    candidate(
                        data.get("content"),
                        {"format": "XLSX", "sheet": sheet.title, "row": number},
                        fields={
                            key: data.get(key)
                            for key in (
                                "source",
                                "context",
                                "notes",
                                "user_segment",
                                "feedback_date",
                            )
                        },
                    )
                )
        return rows, []
    finally:
        workbook.close()


def extract_direct(content, filename, limits=None, *, version=EXTRACTION_VERSION):
    limits = limits or ImportLimits()
    if version not in {"feedback_document_v1", EXTRACTION_VERSION}:
        fail("INVALID_FILE", "Unsupported extraction version")
    if not content or len(content) > limits.max_bytes:
        fail("FILE_SIZE", "Import is empty or exceeds the size limit")
    suffix = PurePosixPath(filename).suffix.lower()
    try:
        if suffix in {".csv", ".xlsx"}:
            rows, warnings = extract_tabular(content, suffix, limits)
        elif suffix == ".docx":
            rows, warnings = extract_docx(content, limits)
        elif suffix == ".pdf":
            rows, warnings = extract_pdf(content, limits, legacy=version == "feedback_document_v1")
            if any("PDF_OCR_REVIEW" in row["warnings"] for row in rows):
                version = local_ocr.OCR_VERSION
        else:
            fail("UNSUPPORTED_FORMAT", "Only CSV, XLSX, DOCX and PDF are supported")
        if not rows:
            fail("NO_FEEDBACK", "No feedback candidates found")
        if len(rows) > limits.max_rows:
            fail("ROW_LIMIT", "Too many feedback candidates")
        total = 0
        for number, row in enumerate(rows, 1):
            row["id"] = str(number)
            total += sum(len(str(v or "")) for v in row["fields"].values())
        if total > limits.max_chars:
            fail("TEXT_LIMIT", "Extracted document text exceeds the limit")
        return {
            "rows": rows,
            "warnings": list(dict.fromkeys(warnings)),
            "version": version,
        }
    except ImportFileError:
        raise
    except Exception as exc:
        raise ImportFileError("The document could not be read", {"reason": "INVALID_FILE"}) from exc


def pdf_blocks(text, page_number, *, legacy=False):
    lines = text.splitlines()
    nonempty = [line for line in lines if line.strip()]
    warnings = []
    if any(re.search(r"\S {3,}\S", line) for line in nonempty):
        warnings.append("PDF_COLUMNS_REVIEW")
    if nonempty:
        matrix = [re.split(r"\s*\|\s*|\t+| {3,}", line.strip()) for line in nonempty]
        keys = [label(value) for value in matrix[0]]
        if (
            any(key in {"content", "feedback", "phan_hoi", "noi_dung"} for key in keys)
            and len(keys) > 1
            and all(len(row) == len(keys) for row in matrix)
        ):
            return table_candidates(matrix, {"format": "PDF", "page": page_number, "table": 1}), (
                (warnings if legacy else []) + ["PDF_TABLE_REVIEW"]
            )
    rows, pending, first, last = [], [], 0, 0
    numbered = False
    unstructured = False

    def flush():
        nonlocal unstructured
        if pending:
            rows.append(
                candidate(
                    "\n".join(pending),
                    {
                        "format": "PDF",
                        "page": page_number,
                        "line_start": first,
                        "line_end": last,
                    },
                    ["PDF_BOUNDARIES_REVIEW"] if legacy else [],
                )
            )
            if not numbered and not legacy:
                rows[-1]["selected"] = False
                unstructured = True
            pending.clear()

    for number, line in enumerate(lines, 1):
        match = LIST.match(line)
        if not line.strip():
            flush()
        elif match:
            flush()
            pending.append(match.group(1))
            numbered = True
            first = last = number
        else:
            if not pending:
                first = number
                numbered = False
            pending.append(line.strip())
            last = number
    flush()
    if (
        rows
        and len(rows[0]["fields"]["content"]) <= 160
        and not rows[0]["fields"]["content"].endswith((".", "!", "?"))
        and not LIST.match(nonempty[0])
    ):
        rows[0]["warnings"].append("POSSIBLE_HEADING")
        rows[0]["selected"] = False
    if unstructured:
        warnings.append("PDF_PARAGRAPHS_REVIEW")
    if "PDF_COLUMNS_REVIEW" in warnings and not legacy:
        # Layout text alone cannot establish reliable column reading order. Retain text,
        # require explicit selection, and never claim to reconstruct multi-column semantics.
        warnings.append(f"PDF_COLUMNS_PAGE_{page_number}")
        for row in rows:
            row["selected"] = False
    return rows, warnings


def extract_pdf(content, limits, *, legacy=False):
    from contextlib import ExitStack

    from pypdf import PdfReader, apply_configuration

    if not content.startswith(b"%PDF-"):
        fail("INVALID_FILE", "Invalid PDF header")
    budget = min(limits.expanded_bytes, 2 * 1024 * 1024)
    with (
        ExitStack() as stack,
        apply_configuration(
            maximum_declared_stream_length=budget,
            zlib_maximum_output_length=budget,
            lzw_maximum_output_length=budget,
            run_length_maximum_output_length=budget,
            array_based_stream_maximum_output_length=budget,
            stream_decoding_work_maximum_length=limits.expanded_bytes,
            array_maximum_element_count=10000,
            dictionary_maximum_element_count=10000,
        ),
    ):
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            fail("PDF_ENCRYPTED", "Password-protected PDFs are unsupported")
        root = reader.root_object
        names = root.get("/Names", {})
        names = names.get_object() if hasattr(names, "get_object") else names
        if (
            root.get("/OpenAction")
            or root.get("/AA")
            or names.get("/JavaScript")
            or names.get("/EmbeddedFiles")
        ):
            fail("ACTIVE_CONTENT", "Active PDF content and attachments are unsupported")
        if len(reader.pages) > limits.max_pages:
            fail("PAGE_LIMIT", "PDF exceeds the page limit")
        rows, warnings, scanned, decoded = (
            [],
            ["PDF_READING_ORDER_REVIEW"] + ([] if legacy else ["PDF_BOUNDARIES_REVIEW"]),
            False,
            0,
        )
        ocr_document = None
        ocr_count = 0
        for number, page in enumerate(reader.pages, 1):
            stream = page.get_contents()
            if stream is not None:
                decoded += len(stream.get_data())
                if decoded > limits.expanded_bytes:
                    fail("TEXT_LIMIT", "PDF content streams exceed the import limit")
            text = page.extract_text(extraction_mode="layout") or ""
            if len(text) > limits.max_chars:
                fail("TEXT_LIMIT", "PDF text exceeds the limit")
            if limits.pdf_ocr and not any(char.isalnum() for char in text):
                ocr_count += 1
                if ocr_count > local_ocr.MAX_PAGES:
                    fail("OCR_PAGE_LIMIT", "PDF exceeds the local OCR page limit")
                if ocr_document is None:
                    ocr_document, binary = local_ocr.open_document(content)
                    stack.callback(ocr_document.close)
                recognized = local_ocr.recognize_page(
                    ocr_document, binary, number, limits.max_chars
                )
                text, low_quality = recognized[:2]
                geometry_data = recognized[2] if len(recognized) > 2 else {}
                if not any(char.isalnum() for char in text):
                    warnings.append(f"PDF_OCR_EMPTY_PAGE_{number}")
                    continue
                page_rows, page_warnings = pdf_blocks(text, number)
                for row in page_rows:
                    from app.modules.feedback.source_geometry import ocr_geometry

                    row["geometry"] = ocr_geometry(
                        geometry_data.get("words", []), row["fields"]["content"],
                        geometry_data.get("width", 0), geometry_data.get("height", 0),
                        low_quality=low_quality,
                    )
                    row["selected"] = False
                    row["warnings"].append("PDF_OCR_REVIEW")
                    if low_quality:
                        row["warnings"].append("PDF_OCR_LOW_QUALITY")
                rows.extend(page_rows)
                warnings.extend(page_warnings)
            elif not text.strip():
                resources = page.get("/Resources", {})
                resources = (
                    resources.get_object() if hasattr(resources, "get_object") else resources
                )
                images = resources.get("/XObject", {})
                images = images.get_object() if hasattr(images, "get_object") else images
                image_only = any(
                    value.get_object().get("/Subtype") == "/Image" for value in images.values()
                )
                scanned |= image_only
                warnings.append(
                    ("PDF_OCR_PAGE_" if image_only else "PDF_EMPTY_PAGE_") + str(number)
                )
                continue
            else:
                page_rows, page_warnings = pdf_blocks(text, number, legacy=legacy)
                if not legacy:
                    from app.modules.feedback.source_geometry import text_geometry

                    for row, geometry in zip(
                        page_rows, text_geometry(content, page_rows), strict=True
                    ):
                        row["geometry"] = geometry
                rows.extend(page_rows)
                warnings.extend(page_warnings)
            if (
                len(rows) > limits.max_rows
                or sum(len(row["fields"]["content"]) for row in rows) > limits.max_chars
            ):
                fail("TEXT_LIMIT", "PDF has too much extracted text")
        if not rows:
            if ocr_count:
                fail("OCR_NO_TEXT", "Local OCR found no readable text")
            fail(
                "PDF_OCR_REQUIRED" if scanned else "PDF_NO_TEXT",
                "PDF needs OCR; image extraction is unsupported"
                if scanned
                else "PDF contains no extractable text",
            )
        return rows, warnings


def _worker(sender, content, filename, options):
    try:
        import os
        import resource
        import sys

        if options.get("pdf_ocr"):
            os.setsid()

        limit = resource.RLIMIT_DATA if sys.platform == "darwin" else resource.RLIMIT_AS
        try:
            resource.setrlimit(limit, (512 * 1024 * 1024, 512 * 1024 * 1024))
        except ValueError:
            if sys.platform != "darwin":
                raise
            # Darwin may reject RLIMIT_DATA; the parent enforces RSS via /bin/ps.

        resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
        # Existing running Manual servers may still spawn this updated module. Missing
        # version means the old v1 parent: preserve its parser behavior and provenance.
        version = options.pop("extraction_version", "feedback_document_v1")
        sender.send_bytes(
            json.dumps(
                {
                    "result": extract_direct(
                        content, filename, ImportLimits(**options), version=version
                    )
                }
            ).encode()
        )
    except ImportFileError as exc:
        sender.send_bytes(
            json.dumps({"error": {"message": exc.message, "details": exc.details}}).encode()
        )
    except BaseException:
        sender.send_bytes(
            json.dumps(
                {
                    "error": {
                        "message": "Document extraction failed safely",
                        "details": {"reason": "EXTRACTION_LIMIT"},
                    }
                }
            ).encode()
        )
    finally:
        sender.close()


def _extract_isolated_impl(content, filename, limits):
    """A disposable parser process bounds CPU/memory/wall time; no document files on disk."""
    import multiprocessing
    import os
    import signal
    import subprocess
    import sys
    import time

    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(
            sender,
            content,
            filename,
            {**asdict(limits), "extraction_version": EXTRACTION_VERSION},
        ),
        daemon=True,
    )
    process.start()
    sender.close()
    try:
        deadline = time.monotonic() + limits.timeout_seconds
        while not receiver.poll(0.03):
            if time.monotonic() >= deadline:
                fail("EXTRACTION_LIMIT", "Document extraction exceeded the time/resource limit")
            if sys.platform == "darwin" and process.is_alive():
                probe = subprocess.run(
                    ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if probe.returncode or not probe.stdout.strip():
                    if not process.is_alive():
                        continue
                    fail("EXTRACTION_LIMIT", "Cannot verify parser memory budget")
                if int(probe.stdout.strip()) > 512 * 1024:
                    fail("EXTRACTION_LIMIT", "Parser memory budget exceeded")
        try:
            message = json.loads(receiver.recv_bytes(8 * 1024 * 1024))
        except EOFError:
            fail("EXTRACTION_LIMIT", "Document exceeded parser resource limits")
        if "error" in message:
            error = message["error"]
            raise ImportFileError(error["message"], error["details"])
        return message["result"]
    finally:
        receiver.close()
        process.join(timeout=1)
        if process.is_alive():
            if limits.pdf_ocr:
                try:
                    if os.getpgid(process.pid) == process.pid:
                        os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.terminate()
        process.join(timeout=2)
        if process.is_alive():
            process.kill()
            process.join(timeout=2)
        process.close()


from threading import BoundedSemaphore  # noqa: E402

_PARSER_SLOTS = BoundedSemaphore(2)


def extract_isolated(content, filename, limits):
    from app.core.exceptions import RateLimitExceeded

    if not _PARSER_SLOTS.acquire(blocking=False):
        raise RateLimitExceeded("Document parser is busy")
    try:
        return _extract_isolated_impl(content, filename, limits)
    finally:
        _PARSER_SLOTS.release()
