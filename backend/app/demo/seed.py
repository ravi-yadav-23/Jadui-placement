"""Fills the read-only demo account so it looks like a real student about halfway through their plan.

The AI work was done ONCE, offline, by `scripts/build_demo_fixture.py`: two resume analyses, three mock interviews and
the plan's AI tailoring. Their saved rows (`data/fixture.json`) are replayed here; nothing in this file calls a model.

The planner part is not saved: it is re-simulated every day, in memory, from today's date. The demo student made a
plan 8 weeks ago, ticked most tasks, missed a few days and did weekly check-ins, and the real planner code handled
it all. Simulating (instead of shifting saved dates) keeps weekdays right: weekend sessions stay on weekends.

`ensure_seeded()` runs when someone opens the demo (`POST /demo/session`). If the account doesn't hold today's
snapshot yet, it is rebuilt: the old rows are deleted and the new ones inserted. That takes a few seconds once a day.
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from app.core import clock
from app.core.config import settings
from app.core.db import Database, InMemoryDatabase
from app.planner import service as planner
from app.planner.schemas import CheckinRequest, PlannerProfile, ProjectIdea, RoadmapSummary, Tailoring, TaskUpdate
from app.planner.tailor import TailorText

log = logging.getLogger(__name__)

DATA = Path(__file__).with_name("data")
USER = "{user}"                     # placeholder for the demo user's id inside the saved rows
PLAN_DAYS = 56                      # the plan was made 8 weeks ago
# Inserted in this order (parents first) and deleted in reverse.
TABLES = ["planner_profiles", "resumes", "job_descriptions", "resume_analyses", "skill_gaps", "interviews",
          "interview_turns", "plans", "plan_topics", "plan_tasks", "plan_checkins"]
EXTRA_DELETE = ["coach_messages"]
MISSED_DAYS = {13, 14, 33}          # days (from the plan's start) when nothing got done
PARTIAL_DAYS = {6, 20, 38, 47}      # days when only about half got done
HARD_WEEK = 3                       # the check-in after this week says "too hard"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

_lock = threading.Lock()


def ist() -> timezone:
    return timezone(timedelta(minutes=settings.APP_UTC_OFFSET_MINUTES))


@lru_cache(maxsize=1)
def fixture() -> dict:
    return json.loads((DATA / "fixture.json").read_text(encoding="utf-8"))


def at(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), ist())


# ---------- Moving saved rows in time ----------

def _shift_value(value, delta: timedelta, user_id: str):
    if isinstance(value, dict):
        return {_shift_value(k, delta, user_id): _shift_value(v, delta, user_id) for k, v in value.items()}
    if isinstance(value, list):
        return [_shift_value(v, delta, user_id) for v in value]
    if isinstance(value, str):
        if USER in value:
            return value.replace(USER, user_id)
        if DATETIME.match(value):
            try:
                return (datetime.fromisoformat(value) + delta).isoformat()
            except ValueError:
                return value
        if DATE.match(value):
            return (date.fromisoformat(value) + delta).isoformat()
    return value


def event_rows(event: dict, when: datetime, user_id: str) -> dict[str, list[dict]]:
    """The saved rows of one event (an upload, an analysis, an interview), moved so the event happened at `when`."""
    delta = when - datetime.fromisoformat(event["base"])
    return {table: [_shift_value(row, delta, user_id) for row in rows] for table, rows in event["tables"].items()}


# ---------- Replaying the weeks ----------

def simulate(today: date, user_id: str) -> InMemoryDatabase:
    """The demo student's last 8 weeks, replayed day by day with the real planner code. Deterministic."""
    data = fixture()
    db = InMemoryDatabase()
    start = today - timedelta(days=PLAN_DAYS)
    events = sorted(data["events"], key=lambda e: e["day"])
    rng = random.Random(7)

    def add_events(day_index: int) -> None:
        for event in [e for e in events if e["day"] == day_index]:
            when = at(start + timedelta(days=day_index), *event.get("time", (19, 30)))
            with clock.frozen_at(when):
                for table, rows in event_rows(event, when, user_id).items():
                    for row in rows:
                        db.insert(table, user_id, row)
                if event.get("mock"):
                    planner.complete_mock_task(db, user_id, event["mock"]["track"], event["mock"]["topics"])

    for day_index in range(min(e["day"] for e in events), 0):   # what happened before the plan was made
        add_events(day_index)

    profile = PlannerProfile.model_validate(data["profile"])
    with clock.frozen_at(at(start, 21, 5)):
        planner.create_plan(db, user_id, profile)
        plan = planner.current_plan(db, user_id)
        tailor = data["tailoring"]
        summary = RoadmapSummary.model_validate(tailor["summary"]) if tailor.get("summary") else None
        ideas = [ProjectIdea.model_validate(p) for p in tailor.get("projects", [])]
        words = TailorText(summary=summary, projects=ideas)
        planner.apply_tailoring(db, user_id, plan, profile, Tailoring.model_validate(tailor["tailoring"]), words,
                                planner.open_gaps(db, user_id), db.list("interviews", user_id, limit=30),
                                db.list("plan_topics", user_id, limit=500, plan_id=plan["id"]))

    for day_index in range(PLAN_DAYS + 1):
        day = start + timedelta(days=day_index)
        add_events(day_index)
        is_today = day_index == PLAN_DAYS
        with clock.frozen_at(at(day, 7, 40) if is_today else at(day, 20, 45)):
            view = planner.current_view(db, user_id)          # the morning look: re-plans if days were missed
            if view.get("catch_up"):
                planner.acknowledge_catch_up(db, user_id)
            todo = [t for t in planner.plan_tasks(db, user_id, view["id"], day, day) if t["status"] == "todo"]
            if is_today:
                todo = [t for t in todo if t.get("kind") == "review"][:1]   # one morning review done so far
            elif day_index in MISSED_DAYS:
                todo = []
            elif day_index in PARTIAL_DAYS:
                todo = todo[: max(1, len(todo) // 2)]
            else:
                todo = [t for t in todo if rng.random() < 0.94]
            for task in todo:
                planner.update_task(db, user_id, task["id"], TaskUpdate(status="done"))
            if not is_today and day_index % 7 == 6:
                week = day_index // 7
                planner.checkin(db, user_id, CheckinRequest(
                    difficulty="too_hard" if week == HARD_WEEK else "right",
                    note="Graphs took longer than I expected." if week == HARD_WEEK else None))
    return db


# ---------- Writing it to the real database ----------

def snapshot_start(today: date) -> date:
    return today - timedelta(days=PLAN_DAYS)


def is_current(db: Database, user_id: str, today: date) -> bool:
    plan = db.find_one("plans", user_id, status="active")
    return bool(plan) and plan.get("start_date") == snapshot_start(today).isoformat()


def seed(db: Database, user_id: str, today: date) -> None:
    sim = simulate(today, user_id)
    rows = {table: list(sim.tables.get(table, {}).values()) for table in TABLES}
    keep = {r["storage_path"] for r in rows["resumes"]}
    for old in db.list("resumes", user_id, columns="id,storage_path,created_at", limit=50):
        if old["storage_path"] not in keep:
            try:
                db.delete_file(old["storage_path"])
            except Exception as exc:  # noqa: BLE001 - a missing file must not stop the reseed
                log.warning("demo: could not delete old resume file: %s", exc)
    for table in [*EXTRA_DELETE, *reversed(TABLES)]:
        db.delete_all(table, user_id)
    for table in TABLES:
        if rows[table]:
            db.insert_many(table, user_id, rows[table])
    for path, name in fixture()["files"].items():
        db.upload_file(path.replace(USER, user_id), (DATA / name).read_bytes(), "application/pdf")


def ensure_seeded(db: Database, today: date | None = None) -> None:
    """Make sure the demo account holds today's snapshot. Safe to call on every demo sign-in."""
    user_id = settings.DEMO_USER_ID
    if not user_id:
        return
    today = today or planner.today()
    if is_current(db, user_id, today):
        return
    with _lock:
        if is_current(db, user_id, today):
            return
        log.info("demo: building the snapshot for %s", today)
        seed(db, user_id, today)
