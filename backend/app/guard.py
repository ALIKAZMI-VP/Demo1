"""Around every request: a reference number, limits on calls and size, safe headers, and errors as JSON."""
import logging
import re
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.modules.limits import TOO_MANY, Limit

log = logging.getLogger("uvicorn.error")
MAX_BODY = 12_000_000  # photos are the largest thing anyone sends
WEBHOOK = "/api/v1/whatsapp/webhook"
HEADERS = {
    b"x-content-type-options": b"nosniff", b"x-frame-options": b"DENY", b"referrer-policy": b"strict-origin-when-cross-origin",
}
call_limit = Limit(settings.rate_limit_per_minute, 60)
webhook_limit = Limit(6000, 60)  # all salons' WhatsApp messages come from the same few addresses


class TooLarge(HTTPException):
    def __init__(self):
        super().__init__(413, "This is too large to send")


class Guard:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        given = request.headers.get("x-request-id", "")
        reference = given if re.fullmatch(r"[A-Za-z0-9-]{8,64}", given) else uuid4().hex[:16]
        request.state.reference = reference
        started = False
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise TooLarge
            return message

        async def finish(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                present = {name.lower() for name, _ in message["headers"]}
                extra = HEADERS | {b"x-request-id": reference.encode()}
                if scope["path"].startswith("/api/"):
                    extra[b"cache-control"] = b"no-store"  # pictures set their own
                message["headers"] = [*message["headers"], *((k, v) for k, v in extra.items() if k not in present)]
            await send(message)

        async def answer(status: int, text: str) -> None:
            await JSONResponse({"detail": text}, status)(scope, receive, finish)

        limit = webhook_limit if scope["path"] == WEBHOOK else call_limit
        if limit.count and not limit.allows(request):
            return await answer(429, TOO_MANY)
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            return await answer(413, "This is too large to send")
        try:
            await self.app(scope, limited, finish)
        except Exception:
            log.exception("Unhandled error %s on %s %s", reference, scope["method"], scope["path"])
            if started:
                raise
            await answer(500, f"Something went wrong on the server. Reference: {reference}")
