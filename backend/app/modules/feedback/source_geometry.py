"""Conservative page-local geometry. Ambiguity is a result, never a guessed match."""

import io
import re
import unicodedata
from contextlib import closing

GEOMETRY_VERSION = "source_geometry_v1"


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def unavailable(reason):
    return {"version": GEOMETRY_VERSION, "trusted": False, "reason": reason, "rects": []}


def valid_rect(rect):
    import math

    return (
        len(rect) == 4
        and all(math.isfinite(x) for x in rect)
        and 0 <= rect[0] < rect[2] <= 1
        and 0 <= rect[1] < rect[3] <= 1
    )


def text_geometry(content, rows):
    try:
        return _text_geometry(content, rows)
    except Exception:
        # Extraction may succeed even when coordinates cannot be established.
        # A geometry failure must never fabricate a location or lose reviewable text.
        return [unavailable("PDF_GEOMETRY_UNAVAILABLE") for _ in rows]


def _text_geometry(content, rows):
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return [unavailable("PDF_RENDERER_UNAVAILABLE") for _ in rows]
    results = []
    with closing(pdfium.PdfDocument(content)) as document:
        for row in rows:
            number = row["location"]["page"]
            with closing(document[number - 1]) as page:
                # PDF crop/rotation transforms can differ from extraction coordinates.
                # Keep the page navigable instead of publishing unverified rectangles.
                if page.get_rotation() or page.get_bbox() != page.get_mediabox():
                    results.append(unavailable("PAGE_TRANSFORM_REQUIRES_REVIEW"))
                    continue
                left, bottom, right, top = page.get_bbox()
                width, height = right - left, top - bottom
                quote = normalized(row["fields"]["content"])
                with closing(page.get_textpage()) as textpage:
                    matches = []
                    with closing(textpage.search(quote, match_case=True)) as search:
                        while (hit := search.get_next()) is not None:
                            matches.append(hit)
                            if len(matches) > 1:
                                break
                    if len(matches) != 1:
                        results.append(unavailable("TEXT_NOT_UNIQUE_ON_PAGE"))
                        continue
                    start, count = matches[0]
                    if normalized(textpage.get_text_range(start, count)) != quote:
                        results.append(unavailable("TEXT_MAPPING_UNVERIFIED"))
                        continue
                    rects = []
                    for index in range(textpage.count_rects(start, count)):
                        x0, y0, x1, y1 = textpage.get_rect(index)
                        rects.append(
                            [
                                (x0 - left) / width,
                                (top - y1) / height,
                                (x1 - left) / width,
                                (top - y0) / height,
                            ]
                        )
                    if not rects or len(rects) > 500 or not all(map(valid_rect, rects)):
                        results.append(unavailable("INVALID_TEXT_GEOMETRY"))
                        continue
                    results.append(
                        {
                            "version": GEOMETRY_VERSION,
                            "trusted": True,
                            "rects": rects,
                            "method": "PDFIUM_TEXT",
                            "width": width,
                            "height": height,
                            "rotation": 0,
                        }
                    )
    return results


def ocr_geometry(words, quote, width, height, *, low_quality=False):
    if not words or width <= 0 or height <= 0 or low_quality:
        return unavailable("OCR_GEOMETRY_UNVERIFIED")
    joined = " ".join(normalized(w["text"]) for w in words)
    needle = normalized(quote)
    hits = list(re.finditer(re.escape(needle), joined)) if needle else []
    if len(hits) != 1:
        return unavailable("OCR_TEXT_NOT_UNIQUE_ON_PAGE")
    hit = hits[0]
    cursor, rects = 0, []
    for word in words:
        end = cursor + len(normalized(word["text"]))
        if cursor < hit.end() and end > hit.start():
            # A fragment inside a word is not a verified word-level anchor.
            if cursor < hit.start() or end > hit.end():
                return unavailable("OCR_PARTIAL_WORD")
            x, y, w, h = word["box"]
            rects.append([x / width, y / height, (x + w) / width, (y + h) / height])
        cursor = end + 1
    if not rects or len(rects) > 500 or not all(map(valid_rect, rects)):
        return unavailable("INVALID_OCR_GEOMETRY")
    return {
        "version": GEOMETRY_VERSION,
        "trusted": True,
        "rects": rects,
        "method": "TESSERACT_TSV",
        "width": width,
        "height": height,
        "rotation": 0,
        "render_dpi": 300,
    }


def render_page(content, number):
    import pypdfium2 as pdfium

    from app.core.exceptions import ImportFileError

    with closing(pdfium.PdfDocument(content)) as document:
        if not 1 <= number <= len(document):
            raise ImportFileError("Page does not exist", {"reason": "INVALID_PAGE"})
        with closing(document[number - 1]) as page:
            width, height = page.get_size()
            scale = min(1.5, 1800 / max(width, height))
            if min(width, height) <= 0 or width * height * scale**2 > 4_000_000:
                raise ImportFileError("Page exceeds render limit", {"reason": "PAGE_LIMIT"})
            with closing(page.render(scale=scale, may_draw_forms=False)) as bitmap:
                output = io.BytesIO()
                with bitmap.to_pil() as image:
                    image.save(output, format="PNG")
                return output.getvalue()
