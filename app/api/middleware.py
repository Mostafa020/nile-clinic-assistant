"""Stop too-big uploads while they arrive.

FastAPI receives the whole upload before the route runs, so a check in the route is too late.
We reject an honest Content-Length at once, and COUNT the real bytes of a dishonest one.
"""
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def _too_big(limit_mb: int) -> JSONResponse:
    return JSONResponse(status_code=413, content={
        "code": "payload_too_large", "message": f"File is larger than {limit_mb} MB.", "details": []})


class MaxBodySizeMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        limit_mb = self.max_bytes // (1024 * 1024)
        headers = dict(scope["headers"])
        declared = headers.get(b"content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            return await _too_big(limit_mb)(scope, receive, send)

        received = 0
        too_big = False

        async def counting_receive() -> Message:
            nonlocal received, too_big
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    too_big = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        sent_start = False

        async def guarded_send(message: Message):
            nonlocal sent_start
            if too_big and not sent_start:
                sent_start = True
                return await _too_big(limit_mb)(scope, receive, send)
            if not sent_start:
                await send(message)

        await self.app(scope, counting_receive, guarded_send)
