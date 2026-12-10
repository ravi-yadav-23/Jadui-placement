"""Your data, from Settings: export everything, delete everything, or delete the account itself.

Delete: child tables first, then parents, then the uploaded files. "Delete my account" also removes the sign-in
account from Supabase Auth (service role), so the same email can start fresh later.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.db import Database, parallel

TABLES = [
    "coach_messages", "plan_tasks", "plan_topics", "plan_checkins", "plans", "planner_profiles",
    "interview_turns", "interviews", "skill_gaps", "resume_analyses", "job_descriptions", "resumes", "llm_calls",
]


def delete_all_data(db: Database, user_id: str) -> None:
    paths = [r["storage_path"] for r in db.list("resumes", user_id, columns="storage_path,created_at", limit=500)
             if r.get("storage_path")]
    for table in TABLES:
        db.delete_all(table, user_id)
    for path in paths:
        db.delete_file(path)


EXPORT_TABLES = ["planner_profiles", "plans", "plan_topics", "plan_tasks", "plan_checkins", "resumes",
                 "resume_analyses", "job_descriptions", "skill_gaps", "interviews", "interview_turns", "coach_messages"]


def export_data(db: Database, user_id: str) -> dict:
    """Every row you own, per table, as JSON (uploaded files are listed by path, not embedded)."""
    rows = parallel(*[(lambda t=t: db.list(t, user_id, limit=10_000)) for t in EXPORT_TABLES])
    return {"exported_at": datetime.now(UTC).isoformat(timespec="seconds"), "user_id": user_id,
            "tables": dict(zip(EXPORT_TABLES, rows, strict=True))}


def delete_account(db: Database, user_id: str) -> None:
    """All data, then the sign-in account."""
    delete_all_data(db, user_id)
    client = getattr(db, "client", None)
    if client is not None:          # Supabase; the in-memory database has no accounts
        client.auth.admin.delete_user(user_id)
