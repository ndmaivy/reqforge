"""Bounded raster-only viewer; untrusted PDF parsing never executes in the API process."""

import json
import multiprocessing
import subprocess
import sys
import time
from threading import BoundedSemaphore

from app.core.exceptions import ImportFileError, RateLimitExceeded

SLOTS = BoundedSemaphore(2)


def _worker(sender, content, page):
    try:
        import resource

        from app.modules.feedback.source_geometry import render_page

        resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
        if sys.platform != "darwin":
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        sender.send_bytes(b"0" + render_page(content, page))
    except ImportFileError as exc:
        sender.send_bytes(b"1" + json.dumps([exc.message, exc.details]).encode())
    except Exception:
        sender.send_bytes(b'1["Source page cannot be rendered",{"reason":"RENDER_UNAVAILABLE"}]')
    finally:
        sender.close()


def render_isolated(content, page):
    if not SLOTS.acquire(blocking=False):
        raise RateLimitExceeded("Source renderer is busy")
    process = None
    try:
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_worker, args=(sender, content, page), daemon=True)
        process.start()
        sender.close()
        deadline = time.monotonic() + 12
        while not receiver.poll(0.03):
            if time.monotonic() >= deadline:
                raise ImportFileError("Source renderer timed out", {"reason": "RENDER_TIMEOUT"})
            if sys.platform == "darwin" and process.is_alive():
                probe = subprocess.run(
                    ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if not probe.returncode and probe.stdout.strip():
                    if int(probe.stdout.strip()) > 512 * 1024:
                        raise ImportFileError(
                            "Source renderer memory limit", {"reason": "RENDER_LIMIT"}
                        )
                elif process.is_alive():
                    raise ImportFileError(
                        "Cannot verify renderer budget", {"reason": "RENDER_LIMIT"}
                    )
        result = receiver.recv_bytes(20 * 1024 * 1024)
        if result[:1] != b"0":
            raise ImportFileError(*json.loads(result[1:]))
        return result[1:]
    except (EOFError, OSError) as exc:
        raise ImportFileError("Source renderer failed safely", {"reason": "RENDER_FAILED"}) from exc
    finally:
        if process is not None:
            receiver.close()
            process.join(timeout=0.5)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            process.close()
        SLOTS.release()
