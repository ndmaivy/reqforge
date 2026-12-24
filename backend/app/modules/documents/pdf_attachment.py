"""Validate an attachment's PDF structure, never extract Feedback or run OCR."""

import io
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from app.core.exceptions import ImportFileError, RateLimitExceeded

SLOTS = BoundedSemaphore(2)


def invalid(message, reason="INVALID_FILE"):
    raise ImportFileError(message, {"reason": reason})


def inspect_pdf(content, max_bytes, max_pages):
    from pypdf import PdfReader, apply_configuration

    if not content or len(content) > max_bytes:
        invalid("PDF is empty or exceeds the attachment size limit", "FILE_SIZE")
    if not content.startswith(b"%PDF-"):
        invalid("File does not have a valid PDF header")
    with apply_configuration(
        maximum_declared_stream_length=2 * 1024 * 1024,
        zlib_maximum_output_length=2 * 1024 * 1024,
        stream_decoding_work_maximum_length=30 * 1024 * 1024,
        array_maximum_element_count=10000,
        dictionary_maximum_element_count=10000,
    ):
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            invalid("Password-protected PDFs cannot be attached", "PDF_ENCRYPTED")
        root = reader.root_object
        names = root.get("/Names", {})
        names = names.get_object() if hasattr(names, "get_object") else names
        if (
            root.get("/OpenAction")
            or root.get("/AA")
            or root.get("/AF")
            or names.get("/JavaScript")
            or names.get("/EmbeddedFiles")
        ):
            invalid("Active PDF content/embedded files are unsupported", "ACTIVE_CONTENT")
        if not 1 <= len(reader.pages) <= max_pages:
            invalid("PDF has no pages or exceeds the page limit", "PAGE_LIMIT")
        for page in reader.pages:
            if page.get("/AA") or page.get("/AF"):
                invalid("Active page content is unsupported", "ACTIVE_CONTENT")
            for annotation in page.get("/Annots", []):
                annotation = annotation.get_object()
                if annotation.get("/AA") or annotation.get("/FS"):
                    invalid("Active annotations are unsupported", "ACTIVE_CONTENT")
                action = annotation.get("/A")
                if action:
                    action = action.get_object()
                    safe_uri = action.get("/S") == "/URI" and str(
                        action.get("/URI", "")
                    ).lower().startswith(("https://", "http://"))
                    if action.get("/S") != "/GoTo" and not safe_uri:
                        invalid("Active annotation action is unsupported", "ACTIVE_CONTENT")
        # No get_contents()/extract_text()/render/OCR: scan and text PDFs are valid.
        return {"pages": len(reader.pages)}


def _worker(max_bytes, max_pages):
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
    try:
        result = inspect_pdf(sys.stdin.buffer.read(max_bytes + 1), max_bytes, max_pages)
        print(json.dumps({"result": result}))
    except ImportFileError as exc:
        print(json.dumps({"error": {"message": exc.message, "details": exc.details}}))
    except Exception:
        print(
            json.dumps(
                {
                    "error": {
                        "message": "PDF structure is invalid or unsupported",
                        "details": {"reason": "INVALID_FILE"},
                    }
                }
            )
        )


def validate_attachment(content, *, max_bytes, max_pages):
    if not content or len(content) > max_bytes:
        invalid("PDF is empty or exceeds the attachment size limit", "FILE_SIZE")
    if not SLOTS.acquire(blocking=False):
        raise RateLimitExceeded("PDF attachment validator is busy")
    process, pool = None, None
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", __name__, str(max_bytes), str(max_pages)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        pool = ThreadPoolExecutor(max_workers=1)
        exchange = pool.submit(process.communicate, content)
        deadline = time.monotonic() + 12
        while not exchange.done():
            if time.monotonic() >= deadline:
                invalid("PDF safety validation timed out", "ATTACHMENT_LIMIT")
            if sys.platform == "darwin" and process.poll() is None:
                try:
                    rss = subprocess.run(
                        ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                        capture_output=True,
                        text=True,
                        timeout=2,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    invalid("PDF safety validator unavailable", "ATTACHMENT_UNAVAILABLE")
                if rss.returncode == 0 and rss.stdout.strip():
                    if int(rss.stdout.strip()) > 512 * 1024:
                        invalid("PDF safety validation memory limit", "ATTACHMENT_LIMIT")
                elif process.poll() is None:
                    invalid("Cannot verify PDF safety budget", "ATTACHMENT_UNAVAILABLE")
            time.sleep(0.03)
        output, _ = exchange.result()
        if process.returncode != 0:
            invalid("PDF safety validator exited before a result", "ATTACHMENT_UNAVAILABLE")
        result = json.loads(output)
        if "error" in result:
            raise ImportFileError(result["error"]["message"], result["error"]["details"])
        return result["result"]
    except (OSError, ValueError) as exc:
        raise ImportFileError(
            "PDF safety validation unavailable", {"reason": "ATTACHMENT_UNAVAILABLE"}
        ) from exc
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
        if pool is not None:
            pool.shutdown(wait=True)
        SLOTS.release()


if __name__ == "__main__":
    _worker(int(sys.argv[1]), int(sys.argv[2]))
