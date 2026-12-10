"""Local, page-bounded OCR inside the isolated document worker."""

import csv
import io
import math
import os
import shutil
import subprocess
import unicodedata
from contextlib import closing
from itertools import groupby

from app.core.exceptions import ImportFileError

OCR_VERSION = "feedback_pdf_tesseract_v1"
MAX_PAGES = 10
MAX_PIXELS = 12_000_000
SCALE = 300 / 72
LANGUAGES = {"vie", "eng"}


def run_tesseract(command, *, image=None, timeout=12):
    try:
        result = subprocess.run(
            command,
            input=image,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ImportFileError("Local OCR timed out", {"reason": "OCR_TIMEOUT"}) from exc
    except OSError as exc:
        raise ImportFileError("Tesseract cannot be started", {"reason": "OCR_UNAVAILABLE"}) from exc
    return result


def open_document(content):
    binary = shutil.which("tesseract")
    if not binary:
        raise ImportFileError("Install Tesseract 5 for local OCR", {"reason": "OCR_UNAVAILABLE"})
    try:
        import pypdfium2
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        raise ImportFileError(
            "Install the local-ocr Python extra", {"reason": "OCR_UNAVAILABLE"}
        ) from exc
    languages = run_tesseract([binary, "--list-langs"], timeout=5)
    if languages.returncode or not LANGUAGES <= set(languages.stdout.decode().splitlines()):
        raise ImportFileError(
            "Install Tesseract language data for vie and eng", {"reason": "OCR_LANGUAGES"}
        )
    try:
        return pypdfium2.PdfDocument(content), binary
    except pypdfium2.PdfiumError as exc:
        raise ImportFileError("PDF cannot be rendered for OCR", {"reason": "OCR_FAILED"}) from exc


def render_page(document, number):
    try:
        with closing(document[number - 1]) as page:
            width, height = page.get_size()
            if (
                not all(math.isfinite(size) and size > 0 for size in (width, height))
                or math.ceil(width * SCALE) * math.ceil(height * SCALE) > MAX_PIXELS
            ):
                raise ImportFileError(
                    "OCR page exceeds raster limit", {"reason": "OCR_PIXEL_LIMIT"}
                )
            with closing(page.render(scale=SCALE, grayscale=True, may_draw_forms=False)) as bitmap:
                output = io.BytesIO()
                with bitmap.to_pil() as image:
                    image.save(output, format="PNG")
                return output.getvalue()
    except (RuntimeError, IndexError) as exc:
        raise ImportFileError("PDF page cannot be rendered", {"reason": "OCR_FAILED"}) from exc


def parse_tsv(tsv, max_chars):
    words = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    keys = ("block_num", "par_num", "line_num")
    paragraphs = []
    length = 0
    low_quality = False
    recognized = (row for row in words if row.get("level") == "5" and row.get("text", "").strip())
    for _, paragraph in groupby(recognized, lambda row: (row["block_num"], row["par_num"])):
        lines = []
        for _, line in groupby(paragraph, lambda row: tuple(row[key] for key in keys)):
            tokens = []
            for word in line:
                token = unicodedata.normalize("NFC", word["text"].strip())
                length += len(token) + 1
                if length > max_chars:
                    raise ImportFileError("OCR text exceeds import limit", {"reason": "TEXT_LIMIT"})
                tokens.append(token)
                low_quality |= float(word["conf"]) < 60
            lines.append(" ".join(tokens))
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs), low_quality


def recognize_page(document, binary, number, max_chars):
    image = render_page(document, number)
    result = run_tesseract(
        [binary, "stdin", "stdout", "-l", "vie+eng", "--oem", "1", "--psm", "3", "tsv"],
        image=image,
    )
    if result.returncode:
        reason = "OCR_LANGUAGES" if b"traineddata" in result.stderr else "OCR_FAILED"
        raise ImportFileError("Local OCR could not read the page", {"reason": reason})
    try:
        text, low_quality = parse_tsv(result.stdout.decode(), max_chars)
    except (KeyError, ValueError, csv.Error) as exc:
        raise ImportFileError("Invalid local OCR output", {"reason": "OCR_FAILED"}) from exc
    from PIL import Image

    with Image.open(io.BytesIO(image)) as rendered:
        width, height = rendered.size
    words = []
    try:
        for word in csv.DictReader(io.StringIO(result.stdout.decode()), delimiter="\t"):
            if word.get("level") == "5" and word.get("text", "").strip():
                words.append({
                    "text": word["text"],
                    "box": [int(word[key]) for key in ("left", "top", "width", "height")],
                })
    except (KeyError, ValueError):
        words = []  # The text is still reviewable; never manufacture coordinates.
    return text, low_quality, {"words": words, "width": width, "height": height}
