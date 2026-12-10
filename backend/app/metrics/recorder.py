"""Collects production timings without slowing any request down.

Every API request (route template, status, total ms, database ms) and every Core Web Vital a browser reports is
appended to an in-memory buffer. A background thread writes the buffer to the `api_timings` table once a minute,
in one insert. No user id is stored: these rows are anonymous.

If the table doesn't exist yet (migration not run), the rows are dropped with one warning, never an error.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime

log = logging.getLogger(__name__)

TABLE = "api_timings"
FLUSH_SECONDS = 60
MAX_BUFFER = 5000          # if writing keeps failing, keep at most this many rows (oldest dropped)
API_PREFIX = "/api/v2"
SKIP_PATHS = {"/health", "/api/v2/metrics/vitals", "/openapi.json", "/docs"}

_buffer: list[dict] = []
_lock = threading.Lock()
_started = False
_warned = False


def record(kind: str, name: str, value_ms: float, status: int | None = None, db_ms: float | None = None,
           page: str | None = None) -> None:
    row = {"kind": kind, "name": name, "value_ms": round(float(value_ms), 2), "status": status,
           "db_ms": None if db_ms is None else round(db_ms, 1), "page": page,
           "created_at": datetime.now(UTC).isoformat()}
    with _lock:
        _buffer.append(row)
        if len(_buffer) > MAX_BUFFER:
            del _buffer[: len(_buffer) - MAX_BUFFER]


def record_request(method: str, route: str | None, path: str, status: int, app_ms: float, db_ms: float) -> None:
    if method == "OPTIONS" or path in SKIP_PATHS or route is None:   # unknown paths (404 probes) are not routes
        return
    if path.startswith(API_PREFIX) and not route.startswith(API_PREFIX):   # the router's own path lacks the prefix
        route = API_PREFIX + route
    record("api", f"{method} {route}", app_ms, status=status, db_ms=db_ms)


def drain() -> list[dict]:
    with _lock:
        rows = list(_buffer)
        _buffer.clear()
    return rows


def flush(db) -> int:
    """Write buffered rows; returns how many were written."""
    global _warned
    rows = drain()
    if not rows:
        return 0
    try:
        db.client.table(TABLE).insert(rows).execute()
        return len(rows)
    except Exception as exc:  # noqa: BLE001 - metrics must never break the app
        if not _warned:
            log.warning("could not write %s (run the metrics migration?): %s", TABLE, exc)
            _warned = True
        return 0


def start(get_db) -> None:
    """Start the once-a-minute writer (Supabase only). Safe to call twice."""
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            time.sleep(FLUSH_SECONDS)
            try:
                flush(get_db())
            except Exception as exc:  # noqa: BLE001
                log.warning("metrics flush failed: %s", exc)

    threading.Thread(target=loop, daemon=True, name="metrics-flush").start()
