"""One error shape for the whole v2 API: {"error": {"code": ..., "message": ...}}.

Raise `AppError("not_found", "Resume not found", 404)` anywhere; the handlers below turn it
into a JSON response. The frontend only ever has to read `error.code` and `error.message`.

FastAPI's own errors (404 for an unknown route, 405, 422 validation) and crashes get the same shape,
so the user sees a readable message instead of "Request failed".
"""

import json
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

_HTTP_CODES = {400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 413: "too_large", 429: "rate_limited"}


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _validation_message(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "The request was not valid."
    first = errors[0]
    field = ".".join(str(part) for part in first.get("loc", ()) if part not in ("body", "query", "path"))
    message = str(first.get("msg", "is not valid"))
    return f"{field}: {message}" if field else message


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=_body(exc.code, exc.message))

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        code = _HTTP_CODES.get(exc.status_code, "request_failed")
        headers = getattr(exc, "headers", None)
        return JSONResponse(status_code=exc.status_code, content=_body(code, message), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # `detail` stays for API clients that read FastAPI's usual shape.
        detail = json.loads(json.dumps(exc.errors(), default=str))
        content = {**_body("invalid_request", _validation_message(exc)), "detail": detail}
        return JSONResponse(status_code=422, content=content)


class CatchAllErrors:
    """Turns an unhandled exception into a JSON 500.

    Must sit *inside* CORSMiddleware (add it before CORS in main.py). Starlette's own last-resort handler runs
    outside every middleware, so its 500 carries no CORS headers and the browser reports "Failed to fetch" / a CORS
    error instead of the real problem.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            log.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if started:   # headers already went out: nothing sensible left to send
                raise
            response = JSONResponse(status_code=500, content=_body(
                "server_error", "Something went wrong on our side. Please try again in a moment."))
            await response(scope, receive, send)
