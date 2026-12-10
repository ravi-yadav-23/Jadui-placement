"""Loads the rows the metrics report needs, for ALL users (admin only). Only the columns needed, never content
(no resume text, answers or messages): ids, dates, statuses, scores, minutes, token counts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.db import InMemoryDatabase

COLUMNS = {
    "resumes": "user_id,created_at",
    "resume_analyses": "user_id,mode,status,overall_score,created_at",
    "interviews": "user_id,status,score,created_at",
    "plans": "user_id,created_at",
    "plan_tasks": "user_id,date,status,minutes,done_at,created_at",
    "coach_messages": "user_id,role,created_at",
    "llm_calls": "user_id,purpose,provider,model,ok,latency_ms,input_tokens,output_tokens,created_at",
    "api_timings": "kind,name,page,value_ms,status,created_at",
}
RECENT_ONLY = {"llm_calls", "api_timings"}    # only the report period is read for these (they grow fastest)
PAGE = 1000


def load(db, days: int) -> dict[str, list[dict]]:
    if isinstance(db, InMemoryDatabase):
        return _load_memory(db)
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    data: dict[str, list[dict]] = {}
    for table, columns in COLUMNS.items():
        try:
            data[table] = _all_rows(db.client, table, columns, since if table in RECENT_ONLY else None)
        except Exception:  # noqa: BLE001 - e.g. api_timings before its migration has run
            data[table] = []
    data["users"] = _users(db.client)
    return data


def _all_rows(client, table: str, columns: str, since: str | None) -> list[dict]:
    rows: list[dict] = []
    while True:
        query = client.table(table).select(columns)
        if since:
            query = query.gte("created_at", since)
        batch = query.order("created_at").range(len(rows), len(rows) + PAGE - 1).execute().data
        rows += batch
        if len(batch) < PAGE:
            return rows


def _users(client) -> list[dict]:
    users, page = [], 1
    while True:
        batch = client.auth.admin.list_users(page=page, per_page=PAGE)
        users += [{"id": u.id, "created_at": str(u.created_at)} for u in batch]
        if len(batch) < PAGE:
            return users
        page += 1


def _load_memory(db: InMemoryDatabase) -> dict[str, list[dict]]:
    data = {table: [dict(r) for r in db.tables.get(table, {}).values()] for table in COLUMNS}
    data["llm_calls"] = [{"created_at": datetime.now(UTC).isoformat(), **r} for r in db.logs.get("llm_calls", [])]
    first_seen: dict[str, str] = {}
    for rows in data.values():
        for r in rows:
            if r.get("user_id"):
                first_seen[r["user_id"]] = min(first_seen.get(r["user_id"], r["created_at"]), r["created_at"])
    data["users"] = [{"id": uid, "created_at": at} for uid, at in first_seen.items()]
    return data
