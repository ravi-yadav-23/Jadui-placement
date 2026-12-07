"""Tiny data-access layer used by the v2 API.

Design choice: every read/write takes `user_id` as a required argument, so it is
impossible to write a query that forgets to scope by owner (the IDOR bugs in the old code).

Two implementations share the same methods:
  * SupabaseDatabase  - real Postgres + Storage (service-role key, so WE enforce user_id)
  * InMemoryDatabase  - plain dicts, used by tests so they run without a database
"""

from __future__ import annotations

import contextvars
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Protocol

from app.core.config import settings
from app.core.timing import instrument_httpx


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="db")
# parallel() inside parallel() (e.g. the dashboard runs the resume overview, which reads in parallel itself) uses its
# own pool: inner calls queued behind outer calls that wait for them would deadlock a single pool.
_nested_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="db-nested")


def is_uuid(value: str) -> bool:
    """Row ids are UUIDs. A malformed id in a URL ("/resumes/abc") would make Postgres raise; treat it as not found."""
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def parallel(*calls: Callable[[], Any]) -> list[Any]:
    """Run independent reads at the same time. Every Supabase call is a network round trip (~0.2-1 s), so a page
    that needs five lists waits for one round trip instead of five. Results come back in the order given."""
    thread = threading.current_thread().name
    if len(calls) <= 1 or thread.startswith("db-nested"):
        return [c() for c in calls]
    pool = _nested_pool if thread.startswith("db") else _pool
    # Each call runs in a copy of this request's context, so its time still counts towards Server-Timing.
    return [f.result() for f in [pool.submit(contextvars.copy_context().run, c) for c in calls]]


class Database(Protocol):
    def insert(self, table: str, user_id: str, row: dict) -> dict: ...
    def get(self, table: str, user_id: str, row_id: str) -> dict | None: ...
    def find_one(self, table: str, user_id: str, **equals: Any) -> dict | None: ...
    def find_one_with(self, table: str, user_id: str, children: tuple[str, ...], foreign_key: str,
                      **equals: Any) -> dict | None: ...
    def list(self, table: str, user_id: str, columns: str = "*", limit: int = 50, **equals: Any) -> list[dict]: ...
    def update(self, table: str, user_id: str, row_id: str, fields: dict) -> dict | None: ...
    def delete(self, table: str, user_id: str, row_id: str) -> None: ...
    def insert_many(self, table: str, user_id: str, rows: list[dict]) -> list[dict]: ...
    def delete_many(self, table: str, user_id: str, row_ids: list[str]) -> None: ...
    def update_many(self, table: str, user_id: str, row_ids: list[str], fields: dict) -> None: ...
    def save_rows(self, table: str, user_id: str, rows: list[dict]) -> None: ...
    def delete_all(self, table: str, user_id: str) -> None: ...
    def count_since(self, table: str, user_id: str, since_iso: str) -> int: ...
    def upsert_many(self, table: str, rows: list[dict], on_conflict: str) -> None: ...
    def log(self, table: str, row: dict) -> None: ...
    # Storage
    def upload_file(self, path: str, data: bytes, mime_type: str) -> None: ...
    def signed_url(self, path: str, expires_in: int = 300) -> str: ...
    def delete_file(self, path: str) -> None: ...


class SupabaseDatabase:
    def __init__(self) -> None:
        from supabase import create_client  # imported lazily: tests never need it

        self.client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
        self.bucket = settings.RESUME_STORAGE_BUCKET
        # Created lazily by supabase-py: build it now, before threads share it, and time its calls (Server-Timing).
        instrument_httpx(self.client.postgrest.session)

    def _scoped(self, table: str, user_id: str, columns: str = "*"):
        return self.client.table(table).select(columns).eq("user_id", user_id)

    def insert(self, table, user_id, row):
        return self.client.table(table).insert({**row, "user_id": user_id}).execute().data[0]

    def get(self, table, user_id, row_id):
        if not is_uuid(row_id):
            return None
        rows = self._scoped(table, user_id).eq("id", row_id).limit(1).execute().data
        return rows[0] if rows else None

    def find_one(self, table, user_id, **equals):
        query = self._scoped(table, user_id)
        for column, value in equals.items():
            query = query.eq(column, value)
        rows = query.order("created_at", desc=True).limit(1).execute().data
        return rows[0] if rows else None

    def find_one_with(self, table, user_id, children, foreign_key, **equals):
        """The newest matching row with its child rows embedded (`row[child] = [...]`), in ONE round trip.
        PostgREST follows the foreign key itself; `foreign_key` is only needed by the in-memory version."""
        query = self._scoped(table, user_id, ",".join(["*", *(f"{child}(*)" for child in children)]))
        for column, value in equals.items():
            query = query.eq(column, value)
        rows = query.order("created_at", desc=True).limit(1).execute().data
        return rows[0] if rows else None

    def list(self, table, user_id, columns="*", limit=50, **equals):
        query = self._scoped(table, user_id, columns)
        for column, value in equals.items():
            query = query.eq(column, value)
        return query.order("created_at", desc=True).limit(limit).execute().data

    def update(self, table, user_id, row_id, fields):
        if not is_uuid(row_id):
            return None
        rows = (
            self.client.table(table).update(fields).eq("user_id", user_id).eq("id", row_id).execute().data
        )
        return rows[0] if rows else None

    def delete(self, table, user_id, row_id):
        if not is_uuid(row_id):
            return
        self.client.table(table).delete().eq("user_id", user_id).eq("id", row_id).execute()

    def count_since(self, table, user_id, since_iso):
        resp = (
            self.client.table(table)
            .select("id", count="exact")
            .eq("user_id", user_id)
            .gte("created_at", since_iso)
            .execute()
        )
        return resp.count or 0

    def insert_many(self, table, user_id, rows):
        if not rows:
            return []
        return self.client.table(table).insert([{**row, "user_id": user_id} for row in rows]).execute().data

    def delete_many(self, table, user_id, row_ids):
        if row_ids:
            self.client.table(table).delete().eq("user_id", user_id).in_("id", row_ids).execute()

    def update_many(self, table, user_id, row_ids, fields):
        """The same change on many rows, in one request."""
        if row_ids:
            self.client.table(table).update(fields).eq("user_id", user_id).in_("id", row_ids).execute()

    def save_rows(self, table, user_id, rows):
        """Write back full rows that were read earlier (each with its own changes), in one request.
        Rows must be complete: an upsert checks every NOT NULL column."""
        if rows:
            self.client.table(table).upsert([{**row, "user_id": user_id} for row in rows], on_conflict="id").execute()

    def delete_all(self, table, user_id):
        self.client.table(table).delete().eq("user_id", user_id).execute()

    def upsert_many(self, table, rows, on_conflict):
        if rows:
            self.client.table(table).upsert(rows, on_conflict=on_conflict, ignore_duplicates=True).execute()

    def log(self, table, row):
        self.client.table(table).insert(row).execute()

    def upload_file(self, path, data, mime_type):
        self.client.storage.from_(self.bucket).upload(path, data, {"content-type": mime_type, "upsert": "true"})

    def signed_url(self, path, expires_in=300):
        resp = self.client.storage.from_(self.bucket).create_signed_url(path, expires_in)
        return resp.get("signedURL") or resp.get("signedUrl") or ""

    def delete_file(self, path):
        self.client.storage.from_(self.bucket).remove([path])


class InMemoryDatabase:
    """Same behaviour as SupabaseDatabase, backed by dicts. Newest rows come first in list()."""

    def __init__(self) -> None:
        self.tables: dict[str, dict[str, dict]] = {}
        self.files: dict[str, bytes] = {}
        self.logs: dict[str, list[dict]] = {}
        self._lock = threading.RLock()

    def _table(self, table: str) -> dict[str, dict]:
        return self.tables.setdefault(table, {})

    def _owned(self, table: str, user_id: str) -> list[dict]:
        rows = [r for r in self._table(table).values() if r["user_id"] == user_id]
        return sorted(rows, key=lambda r: r["created_at"], reverse=True)

    def insert(self, table, user_id, row):
        new = {"id": str(uuid.uuid4()), "created_at": utc_now(), **row, "user_id": user_id}
        self._table(table)[new["id"]] = new
        return dict(new)

    def get(self, table, user_id, row_id):
        row = self._table(table).get(row_id)
        return dict(row) if row and row["user_id"] == user_id else None

    def find_one(self, table, user_id, **equals):
        for row in self._owned(table, user_id):
            if all(row.get(k) == v for k, v in equals.items()):
                return dict(row)
        return None

    def find_one_with(self, table, user_id, children, foreign_key, **equals):
        row = self.find_one(table, user_id, **equals)
        if row is None:
            return None
        embedded = {child: self.list(child, user_id, limit=10**6, **{foreign_key: row["id"]}) for child in children}
        return {**row, **embedded}

    def list(self, table, user_id, columns="*", limit=50, **equals):
        rows = [r for r in self._owned(table, user_id) if all(r.get(k) == v for k, v in equals.items())]
        return [dict(r) for r in rows[:limit]]

    def update(self, table, user_id, row_id, fields):
        row = self._table(table).get(row_id)
        if not row or row["user_id"] != user_id:
            return None
        row.update(fields)
        return dict(row)

    def delete(self, table, user_id, row_id):
        row = self._table(table).get(row_id)
        if row and row["user_id"] == user_id:
            del self._table(table)[row_id]

    def insert_many(self, table, user_id, rows):
        return [self.insert(table, user_id, row) for row in rows]

    def delete_many(self, table, user_id, row_ids):
        for row_id in row_ids:
            self.delete(table, user_id, row_id)

    def update_many(self, table, user_id, row_ids, fields):
        for row_id in row_ids:
            self.update(table, user_id, row_id, dict(fields))

    def save_rows(self, table, user_id, rows):
        with self._lock:
            for row in rows:
                existing = self._table(table).get(row["id"])
                if existing and existing["user_id"] == user_id:
                    existing.update({**row, "user_id": user_id})

    def delete_all(self, table, user_id):
        rows = self._table(table)
        for row_id in [i for i, r in rows.items() if r["user_id"] == user_id]:
            del rows[row_id]
        if table in self.logs:
            self.logs[table] = [r for r in self.logs[table] if r.get("user_id") != user_id]

    def count_since(self, table, user_id, since_iso):
        return sum(1 for r in self._owned(table, user_id) if r["created_at"] >= since_iso)

    def upsert_many(self, table, rows, on_conflict):
        keys = on_conflict.split(",")
        existing = {tuple(r.get(k) for k in keys) for r in self._table(table).values()}
        for row in rows:
            if tuple(row.get(k) for k in keys) not in existing:
                self.insert(table, row["user_id"], row)

    def log(self, table, row):
        self.logs.setdefault(table, []).append(row)

    def upload_file(self, path, data, mime_type):
        self.files[path] = data

    def signed_url(self, path, expires_in=300):
        return f"memory://{path}"

    def delete_file(self, path):
        self.files.pop(path, None)


@lru_cache(maxsize=1)
def get_db() -> Database:
    """FastAPI dependency (one shared instance). Tests replace it with `app.dependency_overrides[get_db]`."""
    if settings.DATABASE_BACKEND == "memory":
        return InMemoryDatabase()
    return SupabaseDatabase()
