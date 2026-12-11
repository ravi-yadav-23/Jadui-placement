"""The coach: one LLM call per message, grounded in a server-built context, with checked action proposals.

    reply = send(db, user_id, "I finished the deadlocks task, what next?")

Safety (OWASP LLM06 "excessive agency"):
  * the coach can only PROPOSE actions from a fixed list; each is a button the student must click
  * proposals are validated here: task ids must exist in the context, dates must be inside the plan,
    interview tracks and topics come from fixed lists; anything else is dropped
  * clicking a button calls the normal, authorised API (the coach has no write access of its own)
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import date, timedelta

from app.coach.context import build_context, page_focus
from app.coach.schemas import CoachAction, CoachDraft
from app.core.config import settings
from app.core.db import Database
from app.llm.client import get_llm
from app.resume.service import enforce_daily_limit

log = logging.getLogger(__name__)

HISTORY_MESSAGES = 10   # earlier messages of the same conversation sent with each question
MAX_ACTIONS = 3
SCAN_MESSAGES = 1000    # conversations are grouped from the latest messages (a student has far fewer)
MAIN = "main"           # messages without a thread_id (before conversations existed, or before the migration)
TITLE_CHARS = 60

# Does coach_messages have the thread_id column yet (migration 20261211000000)? Checked lazily; a "no" is
# re-checked every few minutes, so conversations switch on without a restart once the migration has run.
_threads = {"ok": None, "checked": 0.0}
RECHECK_SECONDS = 300


def threads_supported(db: Database, user_id: str) -> bool:
    if _threads["ok"] or (_threads["ok"] is False and time.monotonic() - _threads["checked"] < RECHECK_SECONDS):
        return bool(_threads["ok"])
    try:
        db.list("coach_messages", user_id, columns="id,thread_id", limit=1)
        _threads["ok"] = True
    except Exception:  # noqa: BLE001 - column missing: one conversation until the migration runs
        log.warning("coach_messages.thread_id is missing: run supabase/migrations/20261211000000_coach_threads.sql")
        _threads["ok"] = False
    _threads["checked"] = time.monotonic()
    return bool(_threads["ok"])


def _thread_of(row: dict) -> str:
    return row.get("thread_id") or MAIN


def _all_messages(db: Database, user_id: str) -> list[dict]:
    rows = db.list("coach_messages", user_id, limit=SCAN_MESSAGES)
    for row in rows:
        row["thread_id"] = _thread_of(row)
    return sorted(rows, key=lambda r: r["created_at"])


def list_threads(db: Database, user_id: str) -> list[dict]:
    """Past conversations, most recent first."""
    threads: dict[str, dict] = {}
    for row in _all_messages(db, user_id):
        thread = threads.setdefault(row["thread_id"], {"id": row["thread_id"], "title": "", "messages": 0})
        thread["messages"] += 1
        thread["updated_at"] = row["created_at"]
        if not thread["title"] and row["role"] == "user":
            text = " ".join(row["content"].split())
            thread["title"] = text if len(text) <= TITLE_CHARS else text[:TITLE_CHARS - 1].rstrip() + "…"
    return sorted(threads.values(), key=lambda t: t["updated_at"], reverse=True)


def list_messages(db: Database, user_id: str, thread_id: str | None = None, limit: int = 50) -> list[dict]:
    """One conversation (default: the most recent one), oldest message first."""
    rows = _all_messages(db, user_id)
    if not rows:
        return []
    wanted = thread_id or rows[-1]["thread_id"]
    return [r for r in rows if r["thread_id"] == wanted][-limit:]


def send(db: Database, user_id: str, content: str, page: str | None = None, thread_id: str | None = None) -> dict:
    """Ask the coach in a conversation (a new one when `thread_id` is None). Returns the reply."""
    # Two rows per exchange (question + reply), so the daily message limit counts pairs.
    enforce_daily_limit(db, user_id, "coach_messages", settings.COACH_DAILY_MESSAGES * 2)
    threaded = threads_supported(db, user_id)
    if not threaded:
        thread_id = MAIN
    thread_id = thread_id or uuid.uuid4().hex[:16]
    context = build_context(db, user_id)
    if focus := page_focus(db, user_id, page):
        context["open_page"] = focus
    history = list_messages(db, user_id, thread_id, limit=HISTORY_MESSAGES) if thread_id else []
    draft = get_llm(db, user_id).structured("coach", CoachDraft, {
        "context_json": json.dumps(context, indent=1, default=str),
        "history": "\n".join(f"{m['role']}: {m['content']}" for m in history) or "(none)",
        "message": content.strip(),
    }, temperature=0.4)
    stored_thread = {"thread_id": None if thread_id == MAIN else thread_id} if threaded else {}
    db.insert("coach_messages", user_id, {"role": "user", "content": content.strip(), "actions": [], **stored_thread})
    reply = db.insert("coach_messages", user_id, {
        "role": "assistant",
        "content": draft.reply.strip(),
        "actions": [a.model_dump(mode="json") for a in valid_actions(draft.actions, context)],
        **stored_thread,
    })
    return {**reply, "thread_id": thread_id}


def delete_thread(db: Database, user_id: str, thread_id: str) -> None:
    ids = [r["id"] for r in _all_messages(db, user_id) if r["thread_id"] == thread_id]
    db.delete_many("coach_messages", user_id, ids)


def valid_actions(actions: list[CoachAction], context: dict) -> list[CoachAction]:
    plan = context.get("plan") or {}
    tasks = {t["id"]: t for t in plan.get("tasks", [])}
    topics = {t["id"]: t for t in plan.get("topics", [])}
    today = date.fromisoformat(context["today"])
    target = date.fromisoformat(plan["target_date"]) if plan.get("target_date") else None
    kept: list[CoachAction] = []
    for action in actions:
        topic = topics.get(action.topic_id or "")
        ok = {
            "open_page": action.page is not None,
            "start_interview": action.track is not None,
            "mark_task_done": action.task_id in tasks and tasks[action.task_id]["status"] == "todo",
            "move_task": (action.task_id in tasks and tasks[action.task_id]["status"] == "todo"
                          and action.date is not None and target is not None and today <= action.date <= target),
            "replan": bool(plan),
            "set_hours": bool(plan) and action.minutes is not None and action.minutes != 0
                         and MIN_HOURS_CHANGE <= action.minutes <= MAX_HOURS_CHANGE,
            "set_target_date": (bool(plan) and action.date is not None and action.date != target
                                and today + timedelta(days=7) <= action.date <= today + timedelta(days=730)),
            "drop_topic": topic is not None,
            "set_topic_priority": topic is not None and action.priority is not None
                                  and action.priority != topic["priority"],
            "catch_up_week": bool(plan) and not plan.get("catch_up_week_on"),
        }[action.type]
        if ok:
            kept.append(action.model_copy(update={"label": action.label.strip()[:40] or "Open",
                                                  "preview": preview(action, plan, topic)}))
    return kept[:MAX_ACTIONS]


MIN_HOURS_CHANGE, MAX_HOURS_CHANGE = -120, 180
PRIORITY_TEXT = {"must": "a must-do (planned first, cut last)", "should": "a should-do",
                 "nice": "nice to have (planned only if there's time)"}


def _hours(value: float) -> str:
    return f"{value:g} h" if value >= 1 else f"{round(value * 60)} min"


def preview(action: CoachAction, plan: dict, topic: dict | None) -> str | None:
    """What a plan-changing button will do, written by the app (not the model), shown before it's applied."""
    keep = " Ticked work stays; the coming days are re-planned."
    if action.type == "set_hours" and action.minutes is not None:
        hours = plan.get("hours") or {}
        weekday = min(8.0, max(0.5, hours.get("weekday", 0) + action.minutes / 60))
        weekend = min(10.0, max(0.5, hours.get("weekend", 0) + action.minutes / 60))
        verb = "Adds" if action.minutes > 0 else "Takes"
        return (f"{verb} {abs(action.minutes)} min {'to' if action.minutes > 0 else 'from'} every study day: "
                f"weekdays {_hours(hours.get('weekday', 0))} -> {_hours(weekday)}, weekends "
                f"{_hours(hours.get('weekend', 0))} -> {_hours(weekend)}.{keep}")
    if action.type == "set_target_date" and action.date:
        return (f"Moves your target date from {plan.get('target_date')} to {action.date.isoformat()}. "
                f"Topics are spread over the new dates.{keep}")
    if action.type == "drop_topic" and topic:
        return (f"Removes \"{topic['title']}\" from your plan ({topic['minutes_left']} min left). Work you already "
                f"did on it stays counted.{keep}")
    if action.type == "set_topic_priority" and topic and action.priority:
        return f"Makes \"{topic['title']}\" {PRIORITY_TEXT[action.priority]}.{keep}"
    if action.type == "catch_up_week":
        return ("For the next 7 days no new topics start: overdue reviews (the most forgotten first) and topics "
                "you've already started fill your study time. You can turn it off any time.")
    return None


def clear(db: Database, user_id: str) -> None:
    db.delete_all("coach_messages", user_id)
