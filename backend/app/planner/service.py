"""Orchestration for the planner: profile, plans, tailoring, tasks, re-planning, check-ins (plan §6).

Creating a plan is instant and needs no LLM: code builds it from the syllabus. Right after, ONE background
LLM call tailors it (tailor.py) and the plan is rebuilt with those choices; the page polls until it's done.

The core idea for keeping a plan current is ONE re-plan function, `refresh()`:
  mark tasks from earlier days that were never done as missed (kept as history, so check-ins can count them),
  delete every unfinished task from today on, re-run the scheduler from today with the real progress
  (missed work is still "remaining" on its topic, so it comes back), and store the next 14 days of tasks.
It runs when you open the planner and tasks were missed, when fewer than 7 days of tasks are left, once a week,
after a check-in, and on "Re-plan". Pinned (moved) tasks are kept and their time is reserved.

Speed: every database call is a network round trip, so reads that don't depend on each other run in parallel
(`parallel`) and writes are batched (`save_rows`, `update_many`, `insert_many`). Opening the planner is
2 round trips, or about 5 when it has to re-plan.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from app.core import clock
from app.core.config import settings
from app.core.db import Database, parallel, utc_now
from app.core.errors import AppError
from app.llm.client import get_llm
from app.planner import tailor as tailoring_step
from app.planner import text
from app.planner.builder import (
    DEFAULT_FACTOR,
    BuiltPlan,
    allocation,
    build_plan,
    schedule_topics,
    start_factor,
)
from app.planner.capacity import day_minutes
from app.planner.curriculum import CURRICULUM_VERSION, load_curriculum
from app.planner.schemas import (
    BusyRange,
    CheckinRequest,
    PlannerProfile,
    PlanTopic,
    ProfileResponse,
    ProfileSuggestions,
    Tailoring,
    TaskUpdate,
)
from app.planner.selection import CS_SUBJECTS, minutes_per_problem

log = logging.getLogger(__name__)

CS_GAP_LABELS = {"os": "OS", "dbms": "DBMS", "cn": "Computer Networks", "oop": "OOP"}  # interview gap prefixes
RELEARN_MINUTES = 90
MIN_FACTOR, MAX_FACTOR = 0.4, DEFAULT_FACTOR
TAILORING_WAIT = timedelta(minutes=3)     # after this, a plan without tailoring shows "unavailable"
INTERVIEW_COLUMNS = "status,report,completed_at,created_at"
GAP_COLUMNS = "id,skill,source,source_id,resolved_at,created_at"


def today() -> date:
    """One place for "today" so tests can move time. The users' local date (IST), not the server's UTC date."""
    return clock.now().astimezone(timezone(timedelta(minutes=settings.APP_UTC_OFFSET_MINUTES))).date()


# ---------- Profile ----------

def get_profile(db: Database, user_id: str) -> ProfileResponse:
    row, resumes, gaps, interviews = parallel(
        lambda: db.find_one("planner_profiles", user_id),
        lambda: latest_resume(db, user_id),
        lambda: open_gaps(db, user_id),
        lambda: db.list("interviews", user_id, columns=INTERVIEW_COLUMNS, limit=30),
    )
    return ProfileResponse(profile=PlannerProfile.model_validate(row["answers"]) if row else None,
                           suggestions=suggestions(resumes, gaps, interviews))


def save_profile(db: Database, user_id: str, profile: PlannerProfile) -> PlannerProfile:
    answers = profile.model_dump(mode="json")
    row = db.find_one("planner_profiles", user_id)
    if row:
        db.update("planner_profiles", user_id, row["id"], {"answers": answers, "updated_at": utc_now()})
    else:
        db.insert("planner_profiles", user_id, {"answers": answers})
    return profile


def latest_resume(db: Database, user_id: str) -> dict | None:
    """Your newest processed resume (title + structured profile), or None."""
    return next((r for r in db.list("resumes", user_id, columns="id,title,status,profile,created_at", limit=10)
                 if r["status"] == "ready" and r.get("profile")), None)


def suggestions(resume: dict | None, gaps: list[dict], interviews: list[dict]) -> ProfileSuggestions:
    """What the other pillars already know, offered as pre-filled answers."""
    out = ProfileSuggestions()
    if resume:
        profile = resume["profile"]
        out.resume_title = resume["title"]
        out.projects = min(len(profile.get("projects") or []), 3)
        out.stack = (profile.get("skills") or [])[:12]
    out.gaps = list(dict.fromkeys(g["skill"] for g in gaps))[:12]
    out.interview_topics = topic_scores(interviews)
    out.ratings = {t: (3 if s >= 75 else 2 if s >= 60 else 1) for t, s in out.interview_topics.items()}
    return out


def open_gaps(db: Database, user_id: str) -> list[dict]:
    return [g for g in db.list("skill_gaps", user_id, columns=GAP_COLUMNS, limit=300) if not g.get("resolved_at")]


def topic_scores(interviews: list[dict], after: str | None = None) -> dict[str, int]:
    """Average score per CS topic over completed mock interviews (optionally only those after a time)."""
    scores: dict[str, list[int]] = defaultdict(list)
    for row in interviews:
        too_old = after and (row.get("completed_at") or "") <= after
        if row["status"] != "completed" or not row.get("report") or too_old:
            continue
        for topic, score in row["report"]["topics"].items():
            if topic in CS_SUBJECTS:
                scores[topic].append(score)
    return {t: round(sum(v) / len(v)) for t, v in scores.items()}


def interview_topic_scores(db: Database, user_id: str, after: str | None = None) -> dict[str, int]:
    return topic_scores(db.list("interviews", user_id, columns=INTERVIEW_COLUMNS, limit=30), after)


def _gap_inputs(gaps: list[dict], include: list[str]) -> list[tuple[str, str]]:
    wanted = set(include)
    seen: dict[str, str] = {}
    for gap in gaps:
        if gap["skill"] in wanted and gap["skill"] not in seen:
            seen[gap["skill"]] = "interview" if gap["source"] == "interview" else gap["source"]
    return list(seen.items())


# ---------- Create ----------

def _check_dates(profile: PlannerProfile) -> None:
    if profile.target_date and not today() + timedelta(days=7) <= profile.target_date <= today() + timedelta(days=730):
        raise AppError("bad_target_date", "Choose a target date between one week and two years from today.", 422)


def _inputs(db: Database, user_id: str, profile: PlannerProfile) -> tuple[list[tuple[str, str]], dict[str, int]]:
    gaps, scores = parallel(lambda: open_gaps(db, user_id), lambda: interview_topic_scores(db, user_id))
    return _gap_inputs(gaps, profile.include_gaps), scores


def preview(db: Database, user_id: str, profile: PlannerProfile) -> BuiltPlan:
    _check_dates(profile)
    gaps, scores = _inputs(db, user_id, profile)
    return build_plan(profile, today(), gaps, scores)


def create_plan(db: Database, user_id: str, profile: PlannerProfile) -> dict:
    built = preview(db, user_id, profile)
    save_profile(db, user_id, profile)
    old = [p["id"] for p in db.list("plans", user_id, columns="id,status,created_at", limit=20)
           if p["status"] == "active"]
    db.update_many("plans", user_id, old, {"status": "archived"})

    labels = {s: sub.label for s, sub in load_curriculum().items()}
    facts = text.summary_facts(profile, list(built.weights), labels,
                               [{"name": p.name} for p in built.schedule.roadmap.phases], built.feasibility.cut)
    plan = db.insert("plans", user_id, {
        "status": "active",
        "start_date": built.start.isoformat(),
        "target_date": built.target.isoformat(),
        "profile_snapshot": profile.model_dump(mode="json"),
        "settings": {"weights": built.weights, "minutes_per_problem": minutes_per_problem(profile)},
        "allocation": [a.model_dump() for a in built.allocation],
        "roadmap": built.schedule.roadmap.model_dump(mode="json"),
        "feasibility": built.feasibility.model_dump(),
        "capacity_factor": start_factor(profile),
        "summary": text.template_summary(facts).model_dump(),
        "curriculum_version": CURRICULUM_VERSION,
        "refreshed_on": today().isoformat(),
    })
    _store_plan(db, user_id, plan["id"], built)
    return plan


def _store_plan(db: Database, user_id: str, plan_id: str, built: BuiltPlan) -> None:
    rows = [{**t.model_dump(mode="json"), "plan_id": plan_id} for t in built.topics]
    parallel(lambda: db.insert_many("plan_topics", user_id, rows),
             lambda: _store_horizon(db, user_id, plan_id, built, kept_per_day={}))


def tailor_plan(db: Database, user_id: str, plan_id: str) -> None:
    """Background job right after a plan is created: one LLM call tailors the syllabus to you (focus, skip,
    review-only, up to three in-demand additions) and writes the explanation and project ideas; then the plan
    is rebuilt with those choices. Never raises: without the LLM the plan simply stays as code built it."""
    plan = db.get("plans", user_id, plan_id)
    if plan is None:
        return
    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    try:
        resume, gaps_rows, interviews, topic_rows, task_rows = parallel(
            lambda: latest_resume(db, user_id), lambda: open_gaps(db, user_id),
            lambda: db.list("interviews", user_id, columns=INTERVIEW_COLUMNS, limit=30),
            lambda: db.list("plan_topics", user_id, limit=500, plan_id=plan_id),
            lambda: db.list("plan_tasks", user_id, limit=3000, plan_id=plan_id),
        )
        topics = [PlanTopic.model_validate(r) for r in topic_rows]
        phases = [p["name"] for p in plan["roadmap"]["phases"]]
        start, target = _d(plan["start_date"]), _d(plan["target_date"])
        weeks = ((target - start).days + 1) / 7
        tailoring, words = tailoring_step.tailor(
            get_llm(db, user_id), profile, [t for t in topics if t.status != "cut"],
            tailoring_step.resume_facts((resume or {}).get("profile")), phases, weeks, plan["feasibility"]["cut"])
    except Exception as exc:  # noqa: BLE001 - the plan works without the LLM
        log.warning("planner tailoring failed: %s", exc)
        db.update("plans", user_id, plan_id, {"settings": {**plan["settings"], "tailoring_status": "unavailable"}})
        return
    apply_tailoring(db, user_id, plan, profile, tailoring, words, gaps_rows, interviews, topic_rows)


def apply_tailoring(db: Database, user_id: str, plan: dict, profile: PlannerProfile, tailoring: Tailoring,
                    words: tailoring_step.TailorText, gaps_rows: list[dict], interviews: list[dict],
                    topic_rows: list[dict]) -> None:
    """Store the tailoring and rebuild the plan with it (unless you've already started). The demo account replays a
    saved tailoring through here, so it never needs the LLM."""
    plan_id = plan["id"]
    start = _d(plan["start_date"])
    update: dict = {"settings": {**plan["settings"], "tailoring": tailoring.model_dump(), "tailoring_status": "done"}}
    if words.summary:
        update["summary"] = words.summary.model_dump()
    if words.projects:
        update["projects"] = [p.model_dump() for p in words.projects]

    task_rows = db.list("plan_tasks", user_id, limit=3000, plan_id=plan_id)   # fresh: you may have ticked one
    if any(t["status"] != "todo" for t in task_rows):
        db.update("plans", user_id, plan_id, update)   # already started: keep the topics, only add the words
        return
    built = build_plan(profile, start, _gap_inputs(gaps_rows, profile.include_gaps), topic_scores(interviews),
                       float(plan["capacity_factor"]), tailoring)
    parallel(lambda: db.delete_many("plan_tasks", user_id, [t["id"] for t in task_rows]),
             lambda: db.delete_many("plan_topics", user_id, [t["id"] for t in topic_rows]))
    _store_plan(db, user_id, plan_id, built)
    update |= {"allocation": [a.model_dump() for a in built.allocation],
               "roadmap": built.schedule.roadmap.model_dump(mode="json"),
               "feasibility": built.feasibility.model_dump()}
    db.update("plans", user_id, plan_id, update)


# ---------- Read ----------

NO_PLAN = AppError("no_plan", "You don't have a plan yet. Answer a few questions to create one.", 404)


def current_plan(db: Database, user_id: str) -> dict:
    plan = db.find_one("plans", user_id, status="active")
    if plan is None:
        raise NO_PLAN
    return plan


@dataclass
class ActivePlan:
    plan: dict
    tasks: list[dict]
    topics: list[dict]       # plan_topics rows
    checkins: list[dict]     # newest first
    loaded_at: float = 0.0   # time.monotonic() just before the read


def load_active(db: Database, user_id: str) -> ActivePlan | None:
    """The active plan with its tasks, topics and check-ins in ONE database call (each call is a network round
    trip, the main cost of opening the planner or the dashboard)."""
    started = time.monotonic()
    row = db.find_one_with("plans", user_id, ("plan_tasks", "plan_topics", "plan_checkins"), "plan_id",
                           status="active")
    if row is None:
        return None
    tasks, topics, checkins = row.pop("plan_tasks"), row.pop("plan_topics"), row.pop("plan_checkins")
    return ActivePlan(row, tasks, topics, sorted(checkins, key=lambda c: c["created_at"], reverse=True), started)


_refresh_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_last_refresh: dict[str, float] = {}     # user -> time.monotonic() when their last re-plan was stored


def refreshed(db: Database, user_id: str, active: ActivePlan, gaps: list[dict] | None = None,
              force: bool = False) -> ActivePlan:
    """`active`, re-planned first if it needs it. The Today page and the planner often load together (e.g. right
    after sign-in): one at a time per user, so two requests never both re-plan and duplicate the week's tasks.
    (A per-process lock: enough for the single server process this app runs.)"""
    if not (force or needs_refresh(active.plan, active.tasks)):
        return active
    with _refresh_locks[user_id]:
        if _last_refresh.get(user_id, float("-inf")) > active.loaded_at:   # another request re-planned meanwhile
            active = load_active(db, user_id) or active
            if not (force or needs_refresh(active.plan, active.tasks)):
                return active
        plan, tasks, topics = refresh_rows(db, user_id, active.plan, active.tasks, active.topics, gaps)
        _last_refresh[user_id] = time.monotonic()
        return ActivePlan(plan, tasks, topics, active.checkins, time.monotonic())


def load_topics(db: Database, user_id: str, plan_id: str) -> list[PlanTopic]:
    return _topics(db.list("plan_topics", user_id, limit=500, plan_id=plan_id))


def _topics(rows: list[dict]) -> list[PlanTopic]:
    return [PlanTopic.model_validate(r) for r in sorted(rows, key=lambda r: (r["subject"], r["position"]))]


def plan_tasks(db: Database, user_id: str, plan_id: str, start: date | None = None,
               end: date | None = None) -> list[dict]:
    return _window(db.list("plan_tasks", user_id, limit=3000, plan_id=plan_id), start, end)


def _window(rows: list[dict], start: date | None = None, end: date | None = None) -> list[dict]:
    rows = [r for r in rows if (start is None or _d(r["date"]) >= start) and (end is None or _d(r["date"]) <= end)]
    return sorted(rows, key=lambda r: (str(r["date"]), r["position"]))


def _d(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def current_view(db: Database, user_id: str, force_refresh: bool = False) -> dict:
    """GET /plans/current and POST /replan: the plan with progress, this week's tasks and what's new elsewhere,
    re-planned first when needed. One round of reads (in parallel), plus two more only when it re-plans."""
    active, gaps = parallel(lambda: load_active(db, user_id), lambda: open_gaps(db, user_id))
    if active is None:
        raise NO_PLAN
    active = refreshed(db, user_id, active, gaps, force=force_refresh)
    return plan_view(active.plan, _topics(active.topics), active.tasks, active.checkins[:1], gaps)


def plan_view(plan: dict, topics: list[PlanTopic], tasks: list[dict], checkins: list[dict],
              gaps: list[dict]) -> dict:
    """Plan row + live progress, in the PlanDetail shape. No database calls."""
    weights = plan["settings"]["weights"]
    start, target = _d(plan["start_date"]), _d(plan["target_date"])
    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    days = max((target - start).days + 1, 1)
    usable = sum(int(day_minutes(profile, start + timedelta(i)) * plan["capacity_factor"]) for i in range(days))
    now = today()
    known = {g.lower() for g in profile.include_gaps}
    return {
        **plan,
        "capacity_factor": float(plan["capacity_factor"]),
        "weeks": round(days / 7, 1),
        "hours_per_week": round(usable / 60 / (days / 7), 1),
        "allocation": [a.model_dump() for a in allocation(topics, weights)],
        "topics": [t.model_dump() for t in topics],
        "study_time": profile.study_time,
        "checkin_due": checkin_due(plan, checkins),
        "tailoring": tailoring_view(plan),
        "new_gaps": list(dict.fromkeys(g["skill"] for g in gaps if g["created_at"] > plan["created_at"]
                                       and g["skill"].lower() not in known and _is_topic_gap(g)))[:6],
        "upcoming_tasks": _window(tasks, now - timedelta(days=1), now + timedelta(days=7)),
        "catch_up": catch_up(plan, tasks),
        "busy": [b for b in profile.busy if b.end >= now and b.label != "Day off"],
    }


CATCH_UP_DAYS = 21


def catch_up(plan: dict, tasks: list[dict]) -> dict | None:
    """Missed work the user hasn't acknowledged yet (last 3 weeks) and where it went. None when there is none."""
    now = today()
    seen = plan["settings"].get("catch_up_seen") or ""
    missed = [t for t in tasks if t["status"] == "skipped" and t["details"].get("missed")
              and str(t["date"])[:10] > seen and _d(t["date"]) >= now - timedelta(days=CATCH_UP_DAYS)]
    if not missed:
        return None
    days = sorted({str(t["date"])[:10] for t in missed})
    moved = [t for t in tasks if t["status"] == "todo" and t["details"].get("carried_from")]
    return {
        "missed_tasks": len(missed),
        "missed_minutes": sum(t["minutes"] for t in missed),
        "days": len(days), "first_day": days[0], "last_day": days[-1],
        "day_off": all(t["details"].get("day_off") for t in missed),
        "moved_tasks": len(moved),
        "first_moved": min((str(t["date"])[:10] for t in moved), default=None),
        "last_moved": max((str(t["date"])[:10] for t in moved), default=None),
    }


def acknowledge_catch_up(db: Database, user_id: str) -> None:
    plan = current_plan(db, user_id)
    db.update("plans", user_id, plan["id"], {"settings": {**plan["settings"], "catch_up_seen": today().isoformat()}})


MAX_BREAK_DAYS = 60


def set_breaks(db: Database, user_id: str, ranges: list[BusyRange]) -> None:
    """Replace the plan's upcoming breaks (exams, travel): no study is planned on those days, and the work moves
    around them. Saved in your answers too, so a new plan keeps them. Past breaks and day-offs are kept."""
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    now = today()
    target = _d(active.plan["target_date"])
    for r in ranges:
        if r.end < now or r.start > target:
            raise AppError("bad_break", "A break must be between today and your target date.", 422)
        if (r.end - r.start).days + 1 > MAX_BREAK_DAYS:
            raise AppError("bad_break", f"A break can be at most {MAX_BREAK_DAYS} days.", 422)
    snapshot = PlannerProfile.model_validate(active.plan["profile_snapshot"])
    kept = [b for b in snapshot.busy if b.label == "Day off" and b.end >= now - timedelta(days=1)]
    snapshot.busy = [*kept, *ranges][-20:]
    plan = db.update("plans", user_id, active.plan["id"], {"profile_snapshot": snapshot.model_dump(mode="json")})
    saved = db.find_one("planner_profiles", user_id)
    if saved:
        answers = PlannerProfile.model_validate(saved["answers"])
        answers.busy = list(ranges)
        save_profile(db, user_id, answers)
    with _refresh_locks[user_id]:
        refresh_rows(db, user_id, plan or active.plan, active.tasks, active.topics)
        _last_refresh[user_id] = time.monotonic()


def day_off(db: Database, user_id: str) -> None:
    """"I can't study today": today's open tasks move to the coming days. Today becomes a busy day in this plan
    (not in your saved answers), the tasks are kept as history marked `day_off`, and the plan is rebuilt."""
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    now = today()
    plan = active.plan
    todays = [t for t in active.tasks if t["status"] == "todo" and _d(t["date"]) == now]
    if not todays:
        raise AppError("nothing_today", "There is nothing left to move today.", 409)
    snapshot = PlannerProfile.model_validate(plan["profile_snapshot"])
    if not any(b.start <= now <= b.end for b in snapshot.busy):
        recent = [b for b in snapshot.busy if b.end >= now - timedelta(days=1)]   # old busy days don't matter now
        snapshot.busy = [*recent, BusyRange(start=now, end=now, label="Day off")][-20:]
    moved = [{**t, "status": "skipped", "details": {**t["details"], "missed": True, "day_off": True, "pinned": False}}
             for t in todays]
    _, plan = parallel(lambda: db.save_rows("plan_tasks", user_id, moved),
                       lambda: db.update("plans", user_id, plan["id"],
                                         {"profile_snapshot": snapshot.model_dump(mode="json")}))
    moved_ids = {t["id"] for t in moved}
    tasks = [t for t in active.tasks if t["id"] not in moved_ids] + moved
    with _refresh_locks[user_id]:
        refresh_rows(db, user_id, plan, tasks, active.topics)
        _last_refresh[user_id] = time.monotonic()


def _is_topic_gap(gap: dict) -> bool:
    """Skills from a JD match, and interview topics like "OS: Deadlocks". Interview delivery feedback ("Clear,
    structured answers") is practised in mock interviews, not added as study topics."""
    return gap["source"] != "interview" or ":" in gap["skill"]


def tailoring_view(plan: dict) -> dict:
    status_ = plan["settings"].get("tailoring_status")
    saved = plan["settings"].get("tailoring")
    if saved:
        return {"status": "done", **tailoring_step.describe(Tailoring.model_validate(saved))}
    created = datetime.fromisoformat(str(plan["created_at"]).replace("Z", "+00:00"))
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    waiting = status_ != "unavailable" and clock.now() - created < TAILORING_WAIT
    return {"status": "pending" if waiting else "unavailable"}


# ---------- Re-plan ----------

def needs_refresh(plan: dict, tasks: list[dict]) -> bool:
    now = today()
    if now > _d(plan["target_date"]):
        return False
    missed = any(t["status"] == "todo" and _d(t["date"]) < now for t in tasks)
    last = max((_d(t["date"]) for t in tasks), default=now - timedelta(days=1))
    stale = not plan.get("refreshed_on") or _d(plan["refreshed_on"]) <= now - timedelta(days=7)
    return missed or last < now + timedelta(days=7) or stale


def refresh(db: Database, user_id: str, plan: dict, tasks: list[dict] | None = None,
            topic_rows: list[dict] | None = None) -> dict:
    """Re-plan from today and return the updated plan row."""
    if tasks is None or topic_rows is None:
        tasks, topic_rows = parallel(lambda: db.list("plan_tasks", user_id, limit=3000, plan_id=plan["id"]),
                                     lambda: db.list("plan_topics", user_id, limit=500, plan_id=plan["id"]))
    return refresh_rows(db, user_id, plan, tasks, topic_rows)[0]


def refresh_rows(db: Database, user_id: str, plan: dict, tasks: list[dict], topic_rows: list[dict],
                 gaps: list[dict] | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Re-plan from today: missed tasks become "skipped", unpinned future tasks are rebuilt.
    Returns (plan, tasks, topic rows) as they are now stored, worked out here instead of read back. Two round
    trips: one read (mock interviews), then every write at once."""
    now = today()
    if now > _d(plan["target_date"]):
        return plan, tasks, topic_rows
    interviews, gaps = parallel(
        lambda: db.list("interviews", user_id, columns=INTERVIEW_COLUMNS, limit=30),
        (lambda: gaps) if gaps is not None else (lambda: open_gaps(db, user_id)),
    )
    topic_rows = [*topic_rows, *_ingest_interviews(db, user_id, plan, topic_rows, interviews, gaps)]

    missed = [{**t, "status": "skipped", "details": {**t["details"], "missed": True}}
              for t in tasks if t["status"] == "todo" and _d(t["date"]) < now]
    pinned = [t for t in tasks if t["status"] == "todo" and _d(t["date"]) >= now and t["details"].get("pinned")]
    pinned_ids = {t["id"] for t in pinned}
    stale_rows = [t for t in tasks if t["status"] == "todo" and _d(t["date"]) >= now and t["id"] not in pinned_ids]
    stale = [t["id"] for t in stale_rows]
    day_off = [t for t in tasks if t["details"].get("day_off") and _d(t["date"]) == now]
    carried = carried_from([*missed, *day_off], stale_rows)

    reserved: dict[date, int] = defaultdict(int)
    pinned_minutes: dict[str, int] = defaultdict(int)
    for t in pinned:
        reserved[_d(t["date"])] += t["minutes"]
        if t["topic_id"] and t["kind"] != "review":
            pinned_minutes[t["topic_id"]] += t["minutes"]
    topics = _topics(topic_rows)
    for_scheduling = [t.model_copy(update={"done_minutes": t.done_minutes + pinned_minutes[t.topic_id]})
                      for t in topics]

    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    built = schedule_topics(profile, for_scheduling, plan["settings"]["weights"], now, _d(plan["target_date"]),
                            float(plan["capacity_factor"]), plan["settings"]["minutes_per_problem"], dict(reserved))
    status_by_id = {t.topic_id: t.status for t in built.topics}
    changed = []
    for row in topic_rows:
        new = status_by_id.get(row["topic_id"])
        if row["status"] in ("planned", "cut") and new in ("planned", "cut") and new != row["status"]:
            changed.append({**row, "status": new})

    kept = defaultdict(int)
    for t in pinned:
        kept[_d(t["date"])] += 1
    update = {"roadmap": built.schedule.roadmap.model_dump(mode="json"),
              "feasibility": built.feasibility.model_dump(), "refreshed_on": now.isoformat()}
    # Independent writes (different rows), so all at once: one round trip instead of five.
    _, _, _, inserted, updated = parallel(
        lambda: db.save_rows("plan_tasks", user_id, missed),
        lambda: db.delete_many("plan_tasks", user_id, stale),
        lambda: db.save_rows("plan_topics", user_id, changed),
        lambda: _store_horizon(db, user_id, plan["id"], built, kept, carried),
        lambda: db.update("plans", user_id, plan["id"], update),
    )
    gone = set(stale) | {t["id"] for t in missed}
    tasks_now = [t for t in tasks if t["id"] not in gone] + missed + list(inserted or [])
    changed_by_id = {r["id"]: r for r in changed}
    topics_now = [changed_by_id.get(r["id"], r) for r in topic_rows]
    return updated or {**plan, **update}, tasks_now, topics_now


def carried_from(missed: list[dict], stale: list[dict]) -> dict[tuple[str, bool], str]:
    """(topic, is_review) -> the earliest day its work was missed. Sources: tasks missed in this re-plan, today's
    tasks moved by "day off", and labels on future tasks about to be rebuilt (so a label survives a second
    re-plan until that work is done)."""
    out: dict[tuple[str, bool], str] = {}

    def add(task: dict, day: str) -> None:
        if task.get("topic_id"):
            key = (task["topic_id"], task["kind"] == "review")
            out[key] = min(out.get(key, day), day)

    for task in missed:
        add(task, str(task["date"])[:10])
    for task in stale:
        if task["details"].get("carried_from"):
            add(task, task["details"]["carried_from"])
    return out


def _store_horizon(db: Database, user_id: str, plan_id: str, built: BuiltPlan, kept_per_day: dict,
                   carried: dict[tuple[str, bool], str] | None = None) -> list[dict]:
    """Store the next PLANNER_HORIZON_DAYS of tasks. The first new task for each topic whose work was missed says
    so (`details.carried_from`), so moved work is visible instead of silently re-appearing."""
    end = today() + timedelta(days=settings.PLANNER_HORIZON_DAYS)
    carried = dict(carried or {})
    rows = []
    for t in built.schedule.tasks:
        if t.date >= end:
            continue
        details = dict(t.details)
        key = (t.topic_id, t.kind == "review")
        if t.topic_id and key in carried:
            details["carried_from"] = carried.pop(key)
        rows.append({
            "plan_id": plan_id, "date": t.date.isoformat(), "position": t.position + kept_per_day.get(t.date, 0),
            "kind": t.kind, "subject": t.subject, "topic_id": t.topic_id, "title": t.title, "minutes": t.minutes,
            "details": details, "status": "todo",
        })
    return db.insert_many("plan_tasks", user_id, rows)


def _ingest_interviews(db: Database, user_id: str, plan: dict, topic_rows: list[dict], interviews: list[dict],
                       gaps: list[dict]) -> list[dict]:
    """Mock interviews done since the plan started: weak CS topics get a re-learn topic; strong ones close gaps.
    Returns the new topic rows."""
    scores = topic_scores(interviews, after=plan["created_at"])
    existing = {r["topic_id"] for r in topic_rows}
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    new_rows, resolved = [], []
    for subject, score in scores.items():
        if score < 60 and f"{subject}.relearn" not in existing and any(t.startswith(f"{subject}.") for t in existing):
            new_rows.append(PlanTopic(
                topic_id=f"{subject}.relearn", subject=subject, priority="must", source="interview_gap", position=200,
                title=f"Re-learn weak {labels[subject]} topics from your mock interview",
                planned_minutes=RELEARN_MINUTES,
                details={"interview": {"track": "fundamentals", "topics": [subject]}},
            ).model_dump(mode="json") | {"plan_id": plan["id"]})
        if score >= 75:
            prefix = f"{CS_GAP_LABELS[subject]}:"
            resolved += [g["id"] for g in gaps if g["source"] == "interview" and g["skill"].startswith(prefix)]
    if not new_rows and not resolved:
        return []
    inserted = [db.insert("plan_topics", user_id, row) for row in new_rows]
    db.update_many("skill_gaps", user_id, resolved, {"resolved_at": utc_now()})
    return inserted


# ---------- Tasks ----------

def get_task(db: Database, user_id: str, task_id: str) -> dict:
    task = db.get("plan_tasks", user_id, task_id)
    if task is None:
        raise AppError("not_found", "Task not found", 404)
    return task


def update_task(db: Database, user_id: str, task_id: str, change: TaskUpdate) -> dict:
    task = get_task(db, user_id, task_id)
    old, new = task["status"], change.status
    if old == new:
        return task
    topic = db.find_one("plan_topics", user_id, plan_id=task["plan_id"], topic_id=task["topic_id"]) \
        if task["topic_id"] else None
    if topic and task["kind"] == "review":   # done or skipped, the review is over; undo puts it back
        stage = task["details"].get("stage", 1)
        review_stage = max(topic["review_stage"], stage) if new != "todo" else min(topic["review_stage"], stage - 1)
        db.update("plan_topics", user_id, topic["id"], {"review_stage": review_stage})
    elif topic:
        delta = task["minutes"] * ((new == "done") - (old == "done"))
        if delta:
            done = max(topic["done_minutes"] + delta, 0)
            finished = done >= topic["planned_minutes"]
            db.update("plan_topics", user_id, topic["id"], {
                "done_minutes": done,
                "status": "done" if finished else "in_progress" if done else "planned",
                "learned_on": (topic["learned_on"] or today().isoformat()) if finished else None,
            })
    return db.update("plan_tasks", user_id, task_id, {"status": new, "done_at": utc_now() if new == "done" else None})


def complete_mock_task(db: Database, user_id: str, track: str, topics: list[str]) -> None:
    """A mock interview was finished: tick the matching planner task (checkpoint / mock), so you don't have to.
    Matches the earliest open task, from a week back to tomorrow, that opens the same kind of interview."""
    plan = db.find_one("plans", user_id, status="active")
    if plan is None:
        return
    now = today()
    for task in plan_tasks(db, user_id, plan["id"], now - timedelta(days=7), now + timedelta(days=1)):
        wanted = task["details"].get("interview")
        if task["status"] != "todo" or not wanted or wanted.get("track") != track:
            continue
        if wanted.get("topics") and not set(wanted["topics"]) & set(topics or []):
            continue
        update_task(db, user_id, task["id"], TaskUpdate(status="done"))
        return


def move_task(db: Database, user_id: str, task_id: str, day: date) -> dict:
    task = get_task(db, user_id, task_id)
    plan = db.get("plans", user_id, task["plan_id"])
    if task["status"] != "todo":
        raise AppError("not_movable", "Only tasks that are still to do can be moved.", 409)
    if not today() <= day <= _d(plan["target_date"]):
        raise AppError("bad_date", "Pick a day between today and your target date.", 422)
    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    others = [t for t in plan_tasks(db, user_id, plan["id"], day, day) if t["id"] != task_id]
    capacity = day_minutes(profile, day)
    if sum(t["minutes"] for t in others if t["status"] == "todo") + task["minutes"] > capacity:
        raise AppError("day_full", "That day is already full. Pick another day.", 409)
    return db.update("plan_tasks", user_id, task_id, {
        "date": day.isoformat(), "position": len(others), "details": {**task["details"], "pinned": True}})


# ---------- Check-in ----------

def checkin(db: Database, user_id: str, request: CheckinRequest) -> dict:
    plan = current_plan(db, user_id)
    now = today()
    week_start = now - timedelta(days=now.weekday() + 7)          # last week's Monday
    week = plan_tasks(db, user_id, plan["id"], week_start, week_start + timedelta(days=6))
    planned = sum(t["minutes"] for t in week)
    done = sum(t["minutes"] for t in week if t["status"] == "done")
    row = {"plan_id": plan["id"], "week_start": week_start.isoformat(), "planned_minutes": planned,
           "done_minutes": done, "difficulty": request.difficulty, "note": request.note}
    existing = db.find_one("plan_checkins", user_id, plan_id=plan["id"], week_start=week_start.isoformat())
    if existing:
        db.update("plan_checkins", user_id, existing["id"], row)
    else:
        db.insert("plan_checkins", user_id, row)

    update: dict = {}
    recent = [c for c in db.list("plan_checkins", user_id, limit=10, plan_id=plan["id"]) if c["planned_minutes"]][:2]
    if len(recent) == 2:   # plan with what you really do: 0.85 × your completion rate, between 0.4 and 0.85
        rate = sum(c["done_minutes"] / c["planned_minutes"] for c in recent) / 2
        update["capacity_factor"] = round(min(MAX_FACTOR, max(MIN_FACTOR, DEFAULT_FACTOR * rate)), 2)
    pace = {"too_hard": 1.15, "too_easy": 0.9}.get(request.difficulty)
    if pace:
        per_problem = min(60, max(20, plan["settings"]["minutes_per_problem"] * pace))
        update["settings"] = {**plan["settings"], "minutes_per_problem": per_problem}
    if request.busy:
        snapshot = PlannerProfile.model_validate(plan["profile_snapshot"])
        snapshot.busy = [*snapshot.busy, *request.busy][-20:]
        update["profile_snapshot"] = snapshot.model_dump(mode="json")
        save_profile(db, user_id, snapshot)
    if update:
        plan = db.update("plans", user_id, plan["id"], update)
    return refresh(db, user_id, plan)


def last_checkin_week(db: Database, user_id: str, plan_id: str) -> str | None:
    rows = db.list("plan_checkins", user_id, limit=1, plan_id=plan_id)
    return rows[0]["week_start"] if rows else None


def checkin_due(plan: dict, checkins: list[dict]) -> bool:
    """A check-in is offered from the second week on, once per week. `checkins` = the newest one, if any."""
    now = today()
    last_monday = (now - timedelta(days=now.weekday() + 7)).isoformat()
    started = _d(plan["start_date"]) <= now - timedelta(days=now.weekday() + 7)
    return started and (checkins[0]["week_start"] if checkins else None) != last_monday
