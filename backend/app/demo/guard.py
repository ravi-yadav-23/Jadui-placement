"""The demo account is look-only, enforced here on the server (the frontend hides the buttons too, but that is UX).

* Demo tokens are minted by this backend (`POST /demo/session`), not by Supabase, and signed with a key only the
  backend knows. Supabase rejects them, so a visitor can never reach the database directly as the demo user.
* `DemoGuard` (ASGI middleware) spots requests from the demo user and refuses every write (anything but GET/HEAD/
  OPTIONS) with 403 `demo_read_only`. It also marks the request, so `ai_blocked()` is true for everything that runs
  inside it, background tasks included: the LLM client then refuses to call any model.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from contextvars import ContextVar

import jwt
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings

DEMO_ISSUER = "jadui-demo"
DEMO_AUDIENCE = "jadui-demo"
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
READ_ONLY_MESSAGE = "This is the demo account, so nothing can be changed here. Sign up free to use it for real."
AI_OFF_MESSAGE = "AI features are switched off in the demo. Sign up free to use them on your own resume and plan."

_demo_request: ContextVar[bool] = ContextVar("demo_request", default=False)


def demo_enabled() -> bool:
    return bool(settings.DEMO_USER_ID)


def is_demo_user(user_id: str | None) -> bool:
    return demo_enabled() and user_id == settings.DEMO_USER_ID


def ai_blocked() -> bool:
    return _demo_request.get()


def signing_key() -> bytes:
    """A key derived from a server secret, so no new secret has to be configured. Never sent anywhere."""
    secret = settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_JWT_SECRET or "local-demo-secret"
    return hmac.new(secret.encode(), b"jadui-demo-token-v1", hashlib.sha256).digest()


def _subject(scope: Scope) -> str | None:
    """Who the bearer token says it is, without checking the signature. Only used to refuse things: a forged token
    claiming to be the demo user gets less access, never more (the route's own auth still verifies every token)."""
    for name, value in scope.get("headers") or []:
        if name == b"authorization":
            token = value.decode("latin-1").removeprefix("Bearer ").strip()
            try:
                return jwt.decode(token, options={"verify_signature": False}).get("sub")
            except jwt.PyJWTError:
                return None
    return None


class DemoGuard:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not demo_enabled() or not is_demo_user(_subject(scope)):
            await self.app(scope, receive, send)
            return
        if scope["method"] not in READ_METHODS:
            body = json.dumps({"error": {"code": "demo_read_only", "message": READ_ONLY_MESSAGE}}).encode()
            headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
            await send({"type": "http.response.start", "status": 403, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return
        marker = _demo_request.set(True)
        try:
            await self.app(scope, receive, send)
        finally:
            _demo_request.reset(marker)
