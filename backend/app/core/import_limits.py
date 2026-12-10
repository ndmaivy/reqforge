"""Bound import bodies before multipart/JSON parsing; no temporary document retained."""

import asyncio

from starlette.responses import JSONResponse


class ImportBodyGuard:
    def __init__(self, app, file_bytes, json_bytes):
        self.app = app
        self.file_bytes = file_bytes + 262144  # bounded multipart header overhead
        self.json_bytes = json_bytes
        self.slots = asyncio.Semaphore(4)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        targeted = scope.get("method") == "POST" and any(
            path.endswith(suffix)
            for suffix in (
                "/feedback/import",
                "/feedback/import/preview",
                "/feedback/import/confirm",
                "/documents",
            )
        )
        if scope["type"] != "http" or not targeted:
            return await self.app(scope, receive, send)
        limit = self.json_bytes if path.endswith("/confirm") else self.file_bytes

        async def reject(status, code):
            return await JSONResponse(
                {
                    "error": {
                        "code": code,
                        "message": "Import request exceeds allowed capacity",
                        "details": {},
                    }
                },
                status_code=status,
            )(scope, receive, send)

        if self.slots.locked():
            return await reject(429, "IMPORT_BUSY")
        await self.slots.acquire()
        try:
            headers = dict(scope.get("headers", []))
            try:
                if int(headers.get(b"content-length", b"0")) > limit:
                    return await reject(413, "IMPORT_BODY_LIMIT")
            except ValueError:
                return await reject(400, "IMPORT_INVALID_LENGTH")
            body = bytearray()
            while True:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return
                if len(body) + len(event.get("body", b"")) > limit:
                    return await reject(413, "IMPORT_BODY_LIMIT")
                body.extend(event.get("body", b""))
                if not event.get("more_body", False):
                    break
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            return await self.app(scope, replay, send)
        finally:
            self.slots.release()
