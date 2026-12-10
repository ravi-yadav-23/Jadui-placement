"""Per-request timing in a `Server-Timing` response header, so a slow page can be diagnosed from the browser or curl:

    server-timing: app;dur=812, db;dur=640;desc="5 calls, slowest 210 ms"

`app` is the whole request inside the server. `db` is the time spent in Supabase calls, counting calls that ran at the
same time (see `parallel()` in db.py) once.
Whatever is left between `app` and what the browser measured is the network between the user and the server.
"""

import time
from contextvars import ContextVar
from dataclasses import dataclass, field

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.metrics import recorder


@dataclass
class RequestTiming:
    spans: list[tuple[float, float]] = field(default_factory=list)   # (start, end) of each database call

    def db_summary(self) -> tuple[float, int, float]:
        """(wall-clock ms with overlaps merged, number of calls, slowest call ms)."""
        if not self.spans:
            return 0.0, 0, 0.0
        merged, total = sorted(self.spans), 0.0
        start, end = merged[0]
        for s, e in merged[1:]:
            if s > end:
                total += end - start
                start, end = s, e
            else:
                end = max(end, e)
        total += end - start
        slowest = max(e - s for s, e in self.spans)
        return total * 1000, len(self.spans), slowest * 1000


current: ContextVar[RequestTiming | None] = ContextVar("request_timing", default=None)


def record_db_call(started: float, ended: float) -> None:
    timing = current.get()
    if timing is not None:
        timing.spans.append((started, ended))


def instrument_httpx(client) -> None:
    """Time every request an httpx.Client (Supabase's PostgREST session) makes."""

    def on_request(request):
        request.extensions["timing_started"] = time.perf_counter()

    def on_response(response):
        started = response.request.extensions.get("timing_started")
        if started is not None:
            record_db_call(started, time.perf_counter())

    hooks = client.event_hooks
    client.event_hooks = {"request": [*hooks.get("request", []), on_request],
                          "response": [*hooks.get("response", []), on_response]}


class ServerTiming:
    """ASGI middleware that adds the Server-Timing header to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        timing = RequestTiming()
        token = current.set(timing)
        started = time.perf_counter()

        async def timed_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                app_ms = (time.perf_counter() - started) * 1000
                db_ms, calls, slowest = timing.db_summary()
                value = f'app;dur={app_ms:.0f}, db;dur={db_ms:.0f};desc="{calls} calls, slowest {slowest:.0f} ms"'
                message["headers"] = [*message.get("headers", []), (b"server-timing", value.encode())]
                # The router put the matched route in the scope: record its template (/tasks/{task_id}), not the
                # path, so ids never reach the metrics and requests group per endpoint.
                route = getattr(scope.get("route"), "path", None)
                recorder.record_request(scope["method"], route, scope["path"], message["status"], app_ms, db_ms)
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            current.reset(token)
