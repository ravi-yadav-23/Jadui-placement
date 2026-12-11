"""The app's clock. `now()` is the real time, except inside `frozen_at(...)`, which moves time for the current
context only (a ContextVar: other requests running at the same moment still see the real time).

Used by the demo account (app/demo/seed.py) to replay a student's past weeks in memory.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

_frozen: ContextVar[datetime | None] = ContextVar("frozen_now", default=None)


def now() -> datetime:
    return _frozen.get() or datetime.now(UTC)


@contextmanager
def frozen_at(moment: datetime) -> Iterator[None]:
    token = _frozen.set(moment.astimezone(UTC))
    try:
        yield
    finally:
        _frozen.reset(token)
