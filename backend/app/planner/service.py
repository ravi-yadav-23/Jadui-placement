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
from app.planner import calendar_feed, drives, fsrs, live, mastery, text
from app.planner import tailor as tailoring_step
from app.planner.builder import (
    DEFAULT_FACTOR,
    BuiltPlan,
    allocation,
    build_plan,
    retention,
    schedule_topics,
    start_factor,
)
from app.planner.capacity import day_minutes
from app.planner.curriculum import CURRICULUM_VERSION, load_curriculum
from app.planner.scheduler import REVIEWABLE
from app.planner.schemas import (
    BusyRange,
    CheckinRequest,
    Drive,
    PlanAdjust,
    PlannerProfile,
    PlanTopic,
    ProfileResponse,
    ProfileSuggestions,
    Tailoring,
    TaskFeedback,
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
    """A brand-new plan (the old one is archived with its history). To change answers and keep your progress, use
    `update_plan` instead."""
    built = preview(db, user_id, profile)
    save_profile(db, user_id, profile)
    active = [p for p in db.list("plans", user_id, columns="id,status,created_at,settings", limit=20)
              if p["status"] == "active"]
    db.update_many("plans", user_id, [p["id"] for p in active], {"status": "archived"})
    calendar = next(((p.get("settings") or {}).get("calendar") for p in active
                     if (p.get("settings") or {}).get("calendar")), None)   # your calendar link keeps working

    plan = db.insert("plans", user_id, {
        "status": "active",
        "start_date": built.start.isoformat(),
        "target_date": built.target.isoformat(),
        "profile_snapshot": profile.model_dump(mode="json"),
        # You saw what doesn't fit in the preview before creating, so that isn't asked about again.
        "settings": {"weights": built.weights, "minutes_per_problem": minutes_per_problem(profile),
                     "fit_seen": fit_signature(built.feasibility.model_dump(mode="json")),
                     **({"calendar": calendar} if calendar else {})},
        "allocation": [a.model_dump() for a in built.allocation],
        "roadmap": built.schedule.roadmap.model_dump(mode="json"),
        "feasibility": built.feasibility.model_dump(mode="json"),
        "capacity_factor": start_factor(profile),
        "summary": _template_summary(profile, built),
        "curriculum_version": CURRICULUM_VERSION,
        "refreshed_on": today().isoformat(),
    })
    _store_plan(db, user_id, plan["id"], built)
    return plan


def _template_summary(profile: PlannerProfile, built: BuiltPlan) -> dict:
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    facts = text.summary_facts(profile, list(built.weights), labels,
                               [{"name": p.name} for p in built.schedule.roadmap.phases], built.feasibility.cut)
    return text.template_summary(facts).model_dump()


def fit_signature(feasibility: dict) -> str:
    """What doesn't fit right now, as one string: the "doesn't fit" choice is asked again only when this changes."""
    return "|".join(sorted({*feasibility.get("must_left", []), *feasibility.get("cut", [])}))


def update_plan(db: Database, user_id: str, profile: PlannerProfile) -> dict:
    """Edit answers WITHOUT losing progress: the same plan is re-selected from the new answers, every topic keeps
    its done minutes, reviews and finish date, past tasks stay as history, and the coming days are re-planned."""
    _check_dates(profile)
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    saved = active.plan["settings"].get("tailoring")
    return _rebuild(db, user_id, active, profile, Tailoring.model_validate(saved) if saved else None)


def _rebuild(db: Database, user_id: str, active: ActivePlan, profile: PlannerProfile, tailoring: Tailoring | None,
             extra: dict | None = None) -> dict:
    plan = active.plan
    old_profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    days_off = [b for b in old_profile.busy if b.label == "Day off"]   # "can't study today" lives in the plan only
    profile = profile.model_copy(update={"busy": [*days_off, *(b for b in profile.busy if b.label != "Day off")][-20:]})
    factor = float(plan["capacity_factor"])
    if factor == start_factor(old_profile):    # not learned from check-ins yet: follow the new answers
        factor = start_factor(profile)
    # Check-ins may have made problems slower or faster than the answers alone say: keep that adjustment.
    pace = plan["settings"]["minutes_per_problem"] / minutes_per_problem(old_profile)
    gaps, scores = _inputs(db, user_id, profile)
    built = build_plan(profile, _d(plan["start_date"]), gaps, scores, factor, tailoring)
    rows = [{**t.model_dump(mode="json"), "plan_id": plan["id"]} for t in _merge_progress(built.topics, active.topics)]

    save_profile(db, user_id, profile.model_copy(update={"busy": [b for b in profile.busy if b.label != "Day off"]}))
    extra = dict(extra or {})
    update = {"target_date": built.target.isoformat(), "profile_snapshot": profile.model_dump(mode="json"),
              "capacity_factor": factor,
              "settings": {**plan["settings"], **extra.pop("settings", {}), "weights": built.weights,
                           "minutes_per_problem": round(minutes_per_problem(profile) * pace, 1)},
              **extra}
    if (plan.get("summary") or {}).get("source") != "ai" and "summary" not in update:
        update["summary"] = _template_summary(profile, built)
    new_plan, _, inserted = parallel(
        lambda: db.update("plans", user_id, plan["id"], update),
        lambda: db.delete_many("plan_topics", user_id, [r["id"] for r in active.topics]),
        lambda: db.insert_many("plan_topics", user_id, rows),
    )
    with _refresh_locks[user_id]:
        new_plan, _, _ = refresh_rows(db, user_id, new_plan or {**plan, **update}, active.tasks, list(inserted))
        _last_refresh[user_id] = time.monotonic()
    return new_plan


# your own choices and memory survive a rebuild
KEPT_DETAILS = ("hard", "easy", "dropped", "priority_set", "closed_by_score", "fsrs")


def _merge_progress(topics: list[PlanTopic], old_rows: list[dict]) -> list[PlanTopic]:
    """New topic selection + old progress, matched by topic id. Topics the new answers leave out are kept only
    if you had done some of them (as done, so they stop being planned) or they came from a mock interview."""
    old = {r["topic_id"]: r for r in old_rows}
    out = []
    for topic in topics:
        row = old.pop(topic.topic_id, None)
        if row:
            dropped = (row.get("details") or {}).get("dropped_minutes", 0)
            planned = max(topic.planned_minutes - dropped, row["done_minutes"]) if dropped else topic.planned_minutes
            learned = _d(row["learned_on"]) if row.get("learned_on") else None
            update: dict = {"planned_minutes": planned, "done_minutes": row["done_minutes"],
                            "review_stage": row["review_stage"], "learned_on": learned}
            mine = {k: v for k, v in (row.get("details") or {}).items() if k in KEPT_DETAILS}
            if dropped or mine:
                update["details"] = {**topic.details, **mine, **({"dropped_minutes": dropped} if dropped else {})}
            if mine.get("priority_set"):
                update["priority"] = row["priority"]
            if row["status"] == "done" or (row["done_minutes"] and row["done_minutes"] >= planned):
                update |= {"status": "done", "learned_on": learned or today()}
            elif row["done_minutes"]:
                update["status"] = "in_progress"
            if mine.get("dropped"):
                update["status"] = "cut"
            topic = topic.model_copy(update=update)
        out.append(topic)
    for row in old.values():
        if row["source"] == "interview_gap":
            out.append(PlanTopic.model_validate(row))
        elif row["done_minutes"] > 0:
            out.append(PlanTopic.model_validate({**row, "planned_minutes": row["done_minutes"], "status": "done",
                                                 "learned_on": row.get("learned_on") or today()}))
    return out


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
        # Already started: rebuild with the tailoring but keep what you've done (so the card never describes
        # changes that weren't made).
        active = load_active(db, user_id)
        if active is not None:
            _rebuild(db, user_id, active, profile, tailoring, update)
        return
    built = build_plan(profile, start, _gap_inputs(gaps_rows, profile.include_gaps), topic_scores(interviews),
                       float(plan["capacity_factor"]), tailoring)
    parallel(lambda: db.delete_many("plan_tasks", user_id, [t["id"] for t in task_rows]),
             lambda: db.delete_many("plan_topics", user_id, [t["id"] for t in topic_rows]))
    _store_plan(db, user_id, plan_id, built)
    update |= {"allocation": [a.model_dump() for a in built.allocation],
               "roadmap": built.schedule.roadmap.model_dump(mode="json"),
               "feasibility": built.feasibility.model_dump(mode="json")}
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
    view = plan_view(active.plan, _topics(active.topics), active.tasks, active.checkins[:1], gaps)
    if today() > _d(active.plan["target_date"]):
        interviews = db.list("interviews", user_id, columns="status,score,created_at", limit=100)
        view["ended"] = plan_end(active.plan, _topics(active.topics), active.tasks, interviews)
    return view


def plan_end(plan: dict, topics: list[PlanTopic], tasks: list[dict], interviews: list[dict]) -> dict:
    """What the plan added up to: shown on the planner once the target date has passed."""
    mocks = [i for i in interviews if i["status"] == "completed" and str(i["created_at"]) >= str(plan["created_at"])]
    scores = [i["score"] for i in mocks if i.get("score") is not None]
    active = [t for t in topics if t.status != "cut"]
    return {"studied_minutes": sum(t["minutes"] for t in tasks if t["status"] == "done"),
            "topics_done": sum(1 for t in active if t.status == "done"), "topics_total": len(active),
            "mock_interviews": len(mocks), "best_score": max(scores, default=None)}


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
        "topics": topic_view(plan, topics, tasks, profile, now),
        "study_time": profile.study_time,
        "checkin_due": checkin_due(plan, checkins),
        "tailoring": tailoring_view(plan),
        "new_gaps": list(dict.fromkeys(g["skill"] for g in gaps if g["created_at"] > plan["created_at"]
                                       and g["skill"].lower() not in known and _is_topic_gap(g)))[:6],
        "upcoming_tasks": _window(tasks, now - timedelta(days=1), now + timedelta(days=7)),
        "catch_up": catch_up(plan, tasks) if now <= target else None,
        "busy": [b for b in profile.busy if b.end >= now and b.label != "Day off"],
        "fit_choice_due": now <= target and bool(fit_signature(plan["feasibility"]))
                          and fit_signature(plan["feasibility"]) != (plan["settings"].get("fit_seen") or ""),
        **live_view(plan, topics, tasks, now),
    }


def topic_view(plan: dict, topics: list[PlanTopic], tasks: list[dict], profile: PlannerProfile,
               now: date) -> list[dict]:
    """Topics with their flags, mastery level, and (learned topics) the chance you still remember them today."""
    rated = mastery.ratings(topics, tasks, plan["settings"].get("area_scores") or {})
    rate = retention(profile)
    out = []
    for t in topics:
        row = t.model_dump() | {k: t.details.get(k) for k in ("hard", "dropped", "closed_by_score")
                                if t.details.get(k) is not None}
        row["mastery"] = mastery.level(t, rated.get(t.topic_id))
        if t.subject in REVIEWABLE and t.status == "done" and (state := fsrs.state_of(
                t.details, t.learned_on, t.review_stage, rate)):
            row["recall"] = round(100 * fsrs.retrievability(state, now))
            row["next_review"] = max(fsrs.due(state, rate), now)
        out.append(row)
    return out


TIME_LOG_DAYS = 14


def time_log(tasks: list[dict], now: date) -> dict | None:
    """Planned vs actual minutes, last 14 days, for tasks whose real time you gave (focus timer or "took ...")."""
    timed = [t for t in tasks if t["status"] == "done" and t["details"].get("actual_minutes")
             and _d(t["date"]) >= now - timedelta(days=TIME_LOG_DAYS)]   # (tasks ticked ahead of their day count)
    if not timed:
        return None
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    by: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t in timed:
        by[t["subject"]][0] += t["minutes"]
        by[t["subject"]][1] += t["details"]["actual_minutes"]
    return {"tasks": len(timed), "planned_minutes": sum(v[0] for v in by.values()),
            "actual_minutes": sum(v[1] for v in by.values()),
            "by_subject": [{"subject": s, "label": labels.get(s, s), "planned_minutes": p, "actual_minutes": a}
                           for s, (p, a) in sorted(by.items(), key=lambda kv: -kv[1][1])]}


def live_view(plan: dict, topics: list[PlanTopic], tasks: list[dict], now: date) -> dict:
    """The planner's "live" parts: what changed, the forecast, your pace and the catch-up week."""
    paces = live.pace(tasks)
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    forecast = live.forecast(plan, topics, tasks, paces, now)
    changes = plan["settings"].get("changes")
    mode = catch_up_mode(plan, now)
    return {
        "changes": changes if changes and changes.get("notes") else None,
        "forecast": forecast,
        "pace": [{"subject": s, "label": labels.get(s, s), "factor": f} for s, f in sorted(paces.items())],
        "catch_up_mode": mode,
        "catch_up_offer": None if mode else catch_up_offer(plan, tasks, forecast, now),
        "drives": drives.drive_view(PlannerProfile.model_validate(plan["profile_snapshot"]), now),
        "time_log": time_log(tasks, now),
    }


def catch_up_mode(plan: dict, now: date) -> dict | None:
    mode = plan["settings"].get("catch_up_mode")
    return mode if mode and _d(mode["until"]) >= now else None


def _week_of(day: date) -> str:
    return (day - timedelta(days=day.weekday())).isoformat()


CATCH_UP_MIN_MISSED = 3


def catch_up_offer(plan: dict, tasks: list[dict], forecast: dict | None, now: date) -> str | None:
    """Why a catch-up week would help now (offered at most once a week):
      new_week  it's Monday and last week had missed work: a fresh start
      behind    your real pace says you'll finish late
      missed    3+ missed tasks are waiting"""
    if now > _d(plan["target_date"]) or plan["settings"].get("catch_up_offer_seen") == _week_of(now):
        return None
    missed = [t for t in tasks if t["status"] == "skipped" and t["details"].get("missed")
              and not t["details"].get("dropped") and now - timedelta(days=7) <= _d(t["date"]) < now]
    if now.weekday() == 0 and missed:
        return "new_week"
    if forecast and forecast["status"] == "behind" and forecast["basis"] == "recent":
        return "behind"
    if len(missed) >= CATCH_UP_MIN_MISSED:
        return "missed"
    return None


CATCH_UP_WEEK_DAYS = 7


def set_catch_up_mode(db: Database, user_id: str, on: bool) -> None:
    """On: for a week no new topics start; overdue reviews (the most forgotten first) and unfinished topics fill
    the days. Off (or "not now"): back to normal, and the offer stays away for the rest of the week."""
    plan = current_plan(db, user_id)
    now = today()
    extra = ({"catch_up_mode": {"until": (now + timedelta(days=CATCH_UP_WEEK_DAYS - 1)).isoformat()},
              "catch_up_seen": now.isoformat()} if on else {"catch_up_mode": None})
    note = ("Catch-up week on: no new topics until "
            f"{(now + timedelta(days=CATCH_UP_WEEK_DAYS - 1)).strftime('%d %b')}. Reviews and unfinished topics "
            "come first" if on else None)
    changes = _add_changes(plan, [note] if note else [], now)
    db.update("plans", user_id, plan["id"], {"settings": {
        **plan["settings"], **extra, "catch_up_offer_seen": _week_of(now), "changes": changes}})
    replan_now(db, user_id)


CATCH_UP_DAYS = 21


def catch_up(plan: dict, tasks: list[dict]) -> dict | None:
    """Missed work the user hasn't acknowledged yet (last 3 weeks) and where it went. None when there is none."""
    missed = [t for t in _unseen_missed(plan, tasks) if not t["details"].get("dropped")]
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
        "set_aside": sum(1 for t in missed if t["details"].get("set_aside")),
    }


def _unseen_missed(plan: dict, tasks: list[dict]) -> list[dict]:
    """Missed tasks from the last CATCH_UP_DAYS that the "you missed ..." card hasn't been dismissed for."""
    now = today()
    seen = plan["settings"].get("catch_up_seen") or ""
    return [t for t in tasks if t["status"] == "skipped" and t["details"].get("missed")
            and str(t["date"])[:10] > seen and _d(t["date"]) >= now - timedelta(days=CATCH_UP_DAYS)]


def acknowledge_catch_up(db: Database, user_id: str) -> None:
    plan = current_plan(db, user_id)
    db.update("plans", user_id, plan["id"], {"settings": {**plan["settings"], "catch_up_seen": today().isoformat()}})


def drop_tasks(db: Database, user_id: str, task_ids: list[str] | None = None) -> int:
    """"Drop it": the work of these tasks (default: every missed task the catch-up card shows) leaves the plan, so
    it isn't moved to later days any more. Returns how many tasks were dropped."""
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    if task_ids is None:
        chosen = [t for t in _unseen_missed(active.plan, active.tasks)
                  if not t["details"].get("dropped") and not t["details"].get("set_aside")]
    else:
        wanted = set(task_ids)
        chosen = [t for t in active.tasks if t["id"] in wanted]
        if len(chosen) != len(wanted):
            raise AppError("not_found", "Task not found", 404)
        if any(t["status"] == "done" for t in chosen):
            raise AppError("not_droppable", "Finished work can't be dropped. Untick it first.", 409)
    chosen = [t for t in chosen if not t["details"].get("dropped")]
    if not chosen:
        return 0
    rows = [{**t, "status": "skipped", "details": {**t["details"], "dropped": True, "pinned": False}} for t in chosen]
    topic_rows = _drop_work(active.topics, chosen)
    by_id = {r["id"]: r for r in active.topics}
    changed = [r for r in topic_rows if r != by_id[r["id"]]]
    settings_ = active.plan["settings"]
    plan_update = {"settings": {**settings_, "catch_up_seen": today().isoformat()}} if task_ids is None else None
    _, _, plan = parallel(lambda: db.save_rows("plan_tasks", user_id, rows),
                          lambda: db.save_rows("plan_topics", user_id, changed),
                          lambda: db.update("plans", user_id, active.plan["id"], plan_update) if plan_update else None)
    dropped = {t["id"] for t in rows}
    gone_topics = {(t["topic_id"], t["kind"] == "review") for t in chosen if t["topic_id"]}

    def unlabel(task: dict) -> dict:   # dropped work is no longer "moved from" anywhere
        if (task["topic_id"], task["kind"] == "review") in gone_topics and task["details"].get("carried_from"):
            return {**task, "details": {k: v for k, v in task["details"].items()
                                        if k not in ("carried_from", "carried_count")}}
        return task
    tasks = [unlabel(t) for t in active.tasks if t["id"] not in dropped] + rows
    with _refresh_locks[user_id]:
        refresh_rows(db, user_id, plan or active.plan, tasks, topic_rows)
        _last_refresh[user_id] = time.monotonic()
    return len(rows)


MAX_TARGET_DAYS = 730


def adjust_plan(db: Database, user_id: str, change: PlanAdjust) -> dict:
    """One-click changes from the "doesn't fit" and "plan ended" cards: a new target date and/or more hours a day.
    Your progress stays; the plan re-plans from today."""
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    patch = change.model_dump(exclude_none=True)
    if not patch:
        raise AppError("nothing_to_change", "Choose a new date or new hours.", 422)
    if extra := patch.pop("add_minutes_per_day", None):
        snapshot = active.plan["profile_snapshot"]
        patch["weekday_hours"] = min(8.0, max(0.5, round(snapshot["weekday_hours"] + extra / 60, 2)))
        patch["weekend_hours"] = min(10.0, max(0.5, round(snapshot["weekend_hours"] + extra / 60, 2)))
    profile = PlannerProfile.model_validate({**active.plan["profile_snapshot"], **patch})
    if change.target_date is None:   # keep the plan's real end date even if the answers had none
        profile.target_date = _d(active.plan["target_date"])
    _check_dates(profile)
    saved = active.plan["settings"].get("tailoring")
    return _rebuild(db, user_id, active, profile, Tailoring.model_validate(saved) if saved else None)


def acknowledge_fit(db: Database, user_id: str) -> None:
    """"Leave them out": stop asking about what doesn't fit, until something else stops fitting."""
    plan = current_plan(db, user_id)
    db.update("plans", user_id, plan["id"],
              {"settings": {**plan["settings"], "fit_seen": fit_signature(plan["feasibility"])}})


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


def set_drives(db: Database, user_id: str, new: list[Drive]) -> None:
    """Replace your upcoming drives / OAs / interviews. The plan works back from each date (timed practice in its
    format, the tested subjects get more time, a light day before). Past drives stay as history."""
    active = load_active(db, user_id)
    if active is None:
        raise NO_PLAN
    now, target = today(), _d(active.plan["target_date"])
    for d in new:
        if d.date < now:
            raise AppError("bad_drive", "A drive must be today or later.", 422)
        if d.date > target:
            raise AppError("bad_drive", f"{d.company} is after your target date ({target:%d %b %Y}). Move your target "
                           "date first, so the plan covers it.", 422)
    snapshot = PlannerProfile.model_validate(active.plan["profile_snapshot"])
    added = [d for d in new if d not in snapshot.drives]
    snapshot.drives = [*(d for d in snapshot.drives if d.date < now), *new][-10:]
    notes = [f"Added {d.company} on {d.date:%d %b}: timed practice in its format and more time for what it tests"
             for d in added]
    settings_ = {**active.plan["settings"], "changes": _add_changes(active.plan, notes, now)}
    plan = db.update("plans", user_id, active.plan["id"],
                     {"profile_snapshot": snapshot.model_dump(mode="json"), "settings": settings_})
    saved = db.find_one("planner_profiles", user_id)
    if saved:
        answers = PlannerProfile.model_validate(saved["answers"])
        answers.drives = snapshot.drives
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
    if now > _d(plan["target_date"]):   # the plan has ended: only tidy up tasks left open
        return any(t["status"] == "todo" and _d(t["date"]) < now for t in tasks)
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


SET_ASIDE_AFTER = 2   # work already moved twice that is missed again is set aside instead of moved a third time


def _started_today(tasks: list[dict], now: date) -> bool:
    """You've ticked or skipped something today: a re-plan then leaves today as it is and starts tomorrow, so a
    re-plan in the evening never piles a fresh day of work on top of what you already did."""
    return any(_d(t["date"]) == now and (t["status"] == "done" or (t["status"] == "skipped"
                                                                    and not t["details"].get("missed")))
               for t in tasks)


def refresh_rows(db: Database, user_id: str, plan: dict, tasks: list[dict], topic_rows: list[dict],
                 gaps: list[dict] | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Re-plan from today: missed tasks become "skipped", unpinned future tasks are rebuilt.
    Returns (plan, tasks, topic rows) as they are now stored, worked out here instead of read back. Two round
    trips: one read (mock interviews), then every write at once."""
    now = today()
    target = _d(plan["target_date"])
    if now > target:   # ended: open tasks from before today are missed, nothing new is planned
        missed = [{**t, "status": "skipped", "details": {**t["details"], "missed": True}}
                  for t in tasks if t["status"] == "todo" and _d(t["date"]) < now]
        db.save_rows("plan_tasks", user_id, missed)
        gone = {t["id"] for t in missed}
        return plan, [t for t in tasks if t["id"] not in gone] + missed, topic_rows
    interviews, gaps = parallel(
        lambda: db.list("interviews", user_id, columns=INTERVIEW_COLUMNS, limit=30),
        (lambda: gaps) if gaps is not None else (lambda: open_gaps(db, user_id)),
    )
    added, closed, notes = _ingest_interviews(db, user_id, plan, topic_rows, interviews, gaps)
    topic_rows = [*topic_rows, *added]
    original = {r["id"]: r for r in topic_rows}
    topic_rows = [closed.get(r["id"], r) for r in topic_rows]

    missed = []
    for t in tasks:
        if t["status"] == "todo" and _d(t["date"]) < now:
            details = {**t["details"], "missed": True}
            if t["details"].get("carried_count", 0) >= SET_ASIDE_AFTER:
                details["set_aside"] = True
            missed.append({**t, "status": "skipped", "details": details})
    set_aside = [t for t in missed if t["details"].get("set_aside")]
    if set_aside:
        topic_rows = _drop_work(topic_rows, set_aside)

    started = _started_today(tasks, now) and now < target
    start = now + timedelta(days=1) if started else now
    kept_today = [t for t in tasks if started and t["status"] == "todo" and _d(t["date"]) == now]
    pinned = [t for t in tasks if t["status"] == "todo" and _d(t["date"]) >= start and t["details"].get("pinned")]
    pinned += kept_today
    pinned_ids = {t["id"] for t in pinned}
    stale_rows = [t for t in tasks if t["status"] == "todo" and _d(t["date"]) >= now and t["id"] not in pinned_ids]
    stale = [t["id"] for t in stale_rows]
    day_off = [t for t in tasks if t["details"].get("day_off") and _d(t["date"]) == now]
    carried = carried_from([t for t in [*missed, *day_off] if not t["details"].get("set_aside")], stale_rows)

    reserved: dict[date, int] = defaultdict(int)
    pinned_minutes: dict[str, int] = defaultdict(int)
    pinned_review: dict[str, date] = {}
    for t in pinned:
        reserved[_d(t["date"])] += t["minutes"]
        if t["topic_id"] and t["kind"] == "review":    # a review already on the calendar isn't planned twice
            pinned_review[t["topic_id"]] = max(pinned_review.get(t["topic_id"], date.min), _d(t["date"]))
        elif t["topic_id"]:
            pinned_minutes[t["topic_id"]] += t["minutes"]
    topics = _topics(topic_rows)
    # Learned pace: a subject that takes you 1.3x our estimate is planned at 1.3x (topics are stored in estimated
    # minutes; each task records the estimated "work" it covers, so ticking it counts the right amount).
    paces = live.pace(tasks)
    for_scheduling = [_scaled(t, paces.get(t.subject, 1.0), pinned_minutes[t.topic_id],
                              pinned_review.get(t.topic_id)) for t in topics]
    areas = live.area_scores(interviews, plan["created_at"])
    skill = mastery.skills(mastery.ratings(topics, tasks, areas), topics)

    profile = PlannerProfile.model_validate(plan["profile_snapshot"])
    mode = plan["settings"].get("catch_up_mode") or {}
    no_new = _d(mode["until"]) if mode.get("until") and _d(mode["until"]) >= now else None
    built = schedule_topics(profile, for_scheduling, plan["settings"]["weights"], start, target,
                            float(plan["capacity_factor"]), plan["settings"]["minutes_per_problem"], dict(reserved),
                            paces, no_new, skill)
    status_by_id = {t.topic_id: t.status for t in built.topics}
    final_rows = []
    for row in topic_rows:
        new = status_by_id.get(row["topic_id"])
        if row["status"] in ("planned", "cut") and new in ("planned", "cut") and new != row["status"]:
            notes.append(f"{CUT_NOTE}{row['title']}" if new == "cut" else f"{BACK_NOTE}{row['title']}")
            row = {**row, "status": new}
        final_rows.append(row)
    changed = [r for r in final_rows if r != original.get(r["id"])]
    notes += _pace_notes(plan["settings"].get("pace") or {}, paces)
    if set_aside:
        notes.append(f"Set aside {len(set_aside)} task{'s' if len(set_aside) > 1 else ''} you'd already moved twice, "
                     "so they don't pile up again")

    kept = defaultdict(int)
    for t in pinned:
        kept[_d(t["date"])] += 1
    update = {"roadmap": built.schedule.roadmap.model_dump(mode="json"),
              "feasibility": built.feasibility.model_dump(mode="json"), "refreshed_on": now.isoformat()}
    if notes or paces != (plan["settings"].get("pace") or {}) or areas != (plan["settings"].get("area_scores") or {}):
        update["settings"] = {**plan["settings"], "pace": paces, "area_scores": areas,
                              "changes": _add_changes(plan, notes, now)}
    # Independent writes (different rows), so all at once: one round trip instead of five.
    _, _, _, inserted, updated = parallel(
        lambda: db.save_rows("plan_tasks", user_id, missed),
        lambda: db.delete_many("plan_tasks", user_id, stale),
        lambda: db.save_rows("plan_topics", user_id, changed),
        lambda: _store_horizon(db, user_id, plan["id"], built, kept, carried, paces),
        lambda: db.update("plans", user_id, plan["id"], update),
    )
    gone = set(stale) | {t["id"] for t in missed}
    tasks_now = [t for t in tasks if t["id"] not in gone] + missed + list(inserted or [])
    return updated or {**plan, **update}, tasks_now, final_rows


def _drop_work(topic_rows: list[dict], tasks: list[dict]) -> list[dict]:
    """Take these tasks' work out of the plan: learning minutes come off their topic, so they aren't planned again
    (`details.dropped_minutes` remembers how much, so editing your answers keeps it out); a review counts as given."""
    rows = {r["topic_id"]: dict(r) for r in topic_rows}
    for task in tasks:
        row = rows.get(task.get("topic_id") or "")
        if row is None:
            continue
        if task["kind"] == "review":
            row["review_stage"] = max(row["review_stage"], task["details"].get("stage", 1))
            continue
        row["planned_minutes"] = max(row["planned_minutes"] - task_work(task), row["done_minutes"])
        dropped = row["details"].get("dropped_minutes", 0) + task_work(task)
        row["details"] = {**row["details"], "dropped_minutes": dropped}
        if row["done_minutes"] and row["done_minutes"] >= row["planned_minutes"] and row["status"] != "done":
            row["status"] = "done"
            row["learned_on"] = row.get("learned_on") or today().isoformat()
    return [rows[r["topic_id"]] for r in topic_rows]


def carried_from(missed: list[dict], stale: list[dict]) -> dict[tuple[str, bool], tuple[str, int]]:
    """(topic, is_review) -> (the earliest day its work was missed, how many times it has been moved). Sources:
    tasks missed in this re-plan, today's tasks moved by "day off", and labels on future tasks about to be rebuilt
    (so a label survives a second re-plan until that work is done)."""
    out: dict[tuple[str, bool], tuple[str, int]] = {}

    def add(task: dict, day: str, count: int) -> None:
        if task.get("topic_id"):
            key = (task["topic_id"], task["kind"] == "review")
            old_day, old_count = out.get(key, (day, 0))
            out[key] = (min(old_day, day), max(old_count, count))

    for task in missed:
        add(task, str(task["date"])[:10], task["details"].get("carried_count", 0) + 1)
    for task in stale:
        if task["details"].get("carried_from"):
            add(task, task["details"]["carried_from"], task["details"].get("carried_count", 1))
    return out


def _scaled(topic: PlanTopic, pace: float, pinned: int, pinned_review: date | None = None) -> PlanTopic:
    """The topic in YOUR minutes (estimate x pace), with time already booked by kept tasks counted as done, and
    the date of a review you already moved (the next one is planned after it)."""
    update: dict = {"done_minutes": round(topic.done_minutes * pace) + pinned}
    if pinned_review:
        update["details"] = {**topic.details, "pinned_review": pinned_review.isoformat()}
    if pace != 1.0:
        update |= {"planned_minutes": round(topic.planned_minutes * pace),
                   "learn_minutes": round(topic.learn_minutes * pace)}
    return topic.model_copy(update=update)


def task_work(task: dict) -> int:
    """Estimated minutes of topic work a task covers (its length, unless your pace made the task longer/shorter)."""
    return int(task["details"].get("work", task["minutes"]))


def _store_horizon(db: Database, user_id: str, plan_id: str, built: BuiltPlan, kept_per_day: dict,
                   carried: dict[tuple[str, bool], tuple[str, int]] | None = None,
                   paces: dict[str, float] | None = None) -> list[dict]:
    """Store the next PLANNER_HORIZON_DAYS of tasks. The first new task for each topic whose work was missed says
    so (`details.carried_from`, and `carried_count` = times moved), so moved work is visible instead of silently
    re-appearing."""
    end = today() + timedelta(days=settings.PLANNER_HORIZON_DAYS)
    carried = dict(carried or {})
    rows = []
    for t in built.schedule.tasks:
        if t.date >= end:
            continue
        details = dict(t.details)
        key = (t.topic_id, t.kind == "review")
        if t.topic_id and key in carried:
            details["carried_from"], details["carried_count"] = carried.pop(key)
        pace = (paces or {}).get(t.subject, 1.0)
        if pace != 1.0 and t.topic_id and t.kind != "review":
            details["work"] = max(round(t.minutes / pace), 1)
        rows.append({
            "plan_id": plan_id, "date": t.date.isoformat(), "position": t.position + kept_per_day.get(t.date, 0),
            "kind": t.kind, "subject": t.subject, "topic_id": t.topic_id, "title": t.title, "minutes": t.minutes,
            "details": details, "status": "todo",
        })
    return db.insert_many("plan_tasks", user_id, rows)


AREA_TOPICS = {   # a weak mock score in these areas adds one practice topic (CS subjects get a re-learn topic)
    "hr": ("practice.hr_stories", "Fix your weak HR answers: write and rehearse three STAR stories",
           {"interview": {"track": "behavioral"}}),
    "projects": ("practice.project_stories", "Rehearse your project stories: problem, design, trade-offs, results",
                 {"interview": {"track": "resume"}}),
}
WEAK_SCORE, STRONG_SCORE = 60, 75


def _ingest_interviews(db: Database, user_id: str, plan: dict, topic_rows: list[dict], interviews: list[dict],
                       gaps: list[dict]) -> tuple[list[dict], dict[str, dict], list[str]]:
    """Every mock interview since the plan started feeds it, by your LATEST score per area:
      below 60  -> one topic to fix it (re-learn the CS subject, rehearse HR answers or project stories)
      75 and up -> that fix topic (if not started) and the subject's checkpoint mock are closed, and its gaps too
    Returns (new topic rows, closed rows by id, notes for "what changed")."""
    scores = live.area_scores(interviews, after=plan["created_at"])
    by_topic = {r["topic_id"]: r for r in topic_rows}
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    new_rows, closed, notes, resolved = [], {}, [], []
    for area, score in scores.items():
        if area in AREA_TOPICS:
            topic_id, title, details = AREA_TOPICS[area]
            subject = "practice"
        else:
            topic_id, subject = f"{area}.relearn", area
            title = f"Re-learn weak {labels[area]} topics from your mock interview"
            details = {"interview": {"track": "fundamentals", "topics": [area]}}
        label = live.AREA_LABELS[area]
        in_plan = area in AREA_TOPICS or any(t.startswith(f"{area}.") for t in by_topic)
        if score < WEAK_SCORE and topic_id not in by_topic and in_plan:
            new_rows.append(PlanTopic(
                topic_id=topic_id, subject=subject, priority="must", source="interview_gap", position=200,
                title=title, planned_minutes=RELEARN_MINUTES, details=details,
            ).model_dump(mode="json") | {"plan_id": plan["id"]})
            notes.append(f"Added after your mock ({label} {score}/100): {title}")
        if score >= STRONG_SCORE:
            for row in by_topic.values():
                fix = row["topic_id"] == topic_id and row["done_minutes"] == 0
                checkpoint = row["source"] == "checkpoint" and row["subject"] == area
                if (fix or checkpoint) and row["status"] not in ("done", "cut"):
                    closed[row["id"]] = {**row, "status": "done", "planned_minutes": row["done_minutes"],
                                         "learned_on": row.get("learned_on") or today().isoformat(),
                                         "details": {**row["details"], "closed_by_score": score}}
                    notes.append(f"Your {score} in {label} closed: {row['title']}")
            if area in CS_GAP_LABELS:
                prefix = f"{CS_GAP_LABELS[area]}:"
                resolved += [g["id"] for g in gaps if g["source"] == "interview" and g["skill"].startswith(prefix)]
    inserted = [db.insert("plan_topics", user_id, row) for row in new_rows]
    if resolved:
        db.update_many("skill_gaps", user_id, resolved, {"resolved_at": utc_now()})
    return inserted, closed, notes


def _pace_notes(old: dict[str, float], new: dict[str, float]) -> list[str]:
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    out = []
    for subject in sorted(set(old) | set(new)):
        before, after = old.get(subject, 1.0), new.get(subject, 1.0)
        if abs(after - before) < 0.1:
            continue
        name = labels.get(subject, subject)
        if abs(after - 1) < PACE_SAME:
            out.append(f"{name} now takes you about as long as estimated, so it's planned at the normal length")
        elif after > 1:
            out.append(f"{name} takes you about {after:.1f}x our estimate, so its sessions are planned longer")
        else:
            out.append(f"You get through {name} faster than estimated ({after:.1f}x), so it's planned shorter")
    return out


PACE_SAME = 0.1
MAX_CHANGE_NOTES = 8


def _add_changes(plan: dict, notes: list[str], now: date) -> dict | None:
    """The "your plan changed" card: today's notes, added to any not yet dismissed."""
    old = plan["settings"].get("changes") or {}
    if not notes:
        return old or None
    kept = old.get("notes", []) if old else []
    for note in notes:   # "left out" then "back in" (or the reverse) before you saw it: nothing changed
        for a, b in OPPOSITE_NOTES:
            if note.startswith(a) and (twin := b + note[len(a):]) in kept:
                kept = [k for k in kept if k != twin]
                notes = [n for n in notes if n != note]
    merged = list(dict.fromkeys([*notes, *kept]))[:MAX_CHANGE_NOTES]
    return {"on": now.isoformat(), "notes": merged} if merged else None


CUT_NOTE, BACK_NOTE = "Left out for now, there isn't time: ", "Back in your plan: "
OPPOSITE_NOTES = ((CUT_NOTE, BACK_NOTE), (BACK_NOTE, CUT_NOTE))


def acknowledge_changes(db: Database, user_id: str) -> None:
    plan = current_plan(db, user_id)
    db.update("plans", user_id, plan["id"], {"settings": {**plan["settings"], "changes": None}})


# ---------- Tasks ----------

def get_task(db: Database, user_id: str, task_id: str) -> dict:
    task = db.get("plan_tasks", user_id, task_id)
    if task is None:
        raise AppError("not_found", "Task not found", 404)
    return task


LATE_TICK_DAYS = 3


def update_task(db: Database, user_id: str, task_id: str, change: TaskUpdate) -> dict:
    """Tick, skip or undo a task. Tasks from the last LATE_TICK_DAYS days can still be ticked ("I did it yesterday"):
    the plan then re-plans, so the work it had moved to later days goes away. Un-ticking a past task makes it
    missed again, and its work comes back."""
    task = get_task(db, user_id, task_id)
    old, new = task["status"], change.status
    day, now = _d(task["date"]), today()
    past = day < now
    if past:
        if task["details"].get("dropped") or task["details"].get("set_aside"):
            raise AppError("dropped", "This work was dropped from your plan, so it can't be ticked.", 409)
        if day < now - timedelta(days=LATE_TICK_DAYS):
            raise AppError("too_old", f"Only the last {LATE_TICK_DAYS} days can be ticked late.", 409)
        if new == "todo":
            new = "skipped"
    if old == new:
        return task
    topic = db.find_one("plan_topics", user_id, plan_id=task["plan_id"], topic_id=task["topic_id"]) \
        if task["topic_id"] else None
    review_before = None
    if topic and task["kind"] == "review":   # only doing a review moves its memory state on; a skipped one stays due
        stage = task["details"].get("stage", 1)
        if new == "done":
            review_before = _memory(db, user_id, task["plan_id"], topic)
            after = fsrs.review(review_before, fsrs.GOOD, min(day, now)) if review_before else None
            db.update("plan_topics", user_id, topic["id"], {
                "review_stage": max(topic["review_stage"], stage),
                "details": {**topic["details"], **({"fsrs": after} if after else {})}})
        elif old == "done":
            before = task["details"].get("fsrs_before")
            details = {k: v for k, v in topic["details"].items() if k != "fsrs"} | ({"fsrs": before} if before else {})
            db.update("plan_topics", user_id, topic["id"], {
                "review_stage": min(topic["review_stage"], stage - 1), "details": details})
    elif topic:
        delta = task_work(task) * ((new == "done") - (old == "done"))
        if delta:
            done = max(topic["done_minutes"] + delta, 0)
            finished = done >= topic["planned_minutes"]
            db.update("plan_topics", user_id, topic["id"], {
                "done_minutes": done,
                "status": "done" if finished else "in_progress" if done else "planned",
                "learned_on": (topic["learned_on"] or today().isoformat()) if finished else None,
            })
    change_row: dict = {"status": new, "done_at": utc_now() if new == "done" else None}
    if past:
        change_row["details"] = {**task["details"], "missed": new != "done", "late": new == "done"}
    if review_before:
        change_row["details"] = {**change_row.get("details", task["details"]), "fsrs_before": review_before,
                                 "done_on": min(day, now).isoformat()}
    updated = db.update("plan_tasks", user_id, task_id, change_row)
    if past or new == "skipped" or old == "skipped":   # skipped work moves to later days (or comes back)
        replan_now(db, user_id)
    return updated


def task_feedback(db: Database, user_id: str, task_id: str, feedback: TaskFeedback) -> dict:
    """"Took about X min, felt easy / OK / hard" after ticking a task. Times teach the plan your pace per subject;
    "hard" gives a topic an extra early review (and keeps a review due), "easy" spaces reviews out."""
    task = get_task(db, user_id, task_id)
    if task["status"] != "done":
        raise AppError("not_done", "Tick the task first, then say how it went.", 409)
    if feedback.actual_minutes is None and feedback.felt is None and feedback.recall is None:
        raise AppError("nothing_to_change", "Choose a time or how it felt.", 422)
    details = {**task["details"]}
    if feedback.actual_minutes is not None:
        details["actual_minutes"] = feedback.actual_minutes
    if feedback.felt is not None:
        details["felt"] = feedback.felt
    grade = feedback.recall or (FELT_GRADE.get(feedback.felt or "") if task["kind"] == "review" else None)
    if grade and task["kind"] == "review":
        details["grade"] = grade
    updated = db.update("plan_tasks", user_id, task_id, {"details": details})
    replan = feedback.actual_minutes is not None and task["kind"] != "review"
    topic = db.find_one("plan_topics", user_id, plan_id=task["plan_id"], topic_id=task["topic_id"]) \
        if task["topic_id"] and (feedback.felt or grade) else None
    if topic and task["kind"] == "review" and grade:
        # The review's real rating replaces the "good" assumed when it was ticked: FSRS plans the next one from it.
        before = task["details"].get("fsrs_before") or _memory(db, user_id, task["plan_id"], topic)
        if before:
            done_on = _d(task["details"].get("done_on") or task["date"])
            after = fsrs.review(before, fsrs.GRADES[grade], done_on)
            db.update("plan_topics", user_id, topic["id"], {"details": {**topic["details"], "fsrs": after}})
            replan = True
    elif topic and task["kind"] != "review" and feedback.felt and feedback.felt != "ok" \
            and (bool(topic["details"].get("hard")), bool(topic["details"].get("easy"))) != \
            (feedback.felt == "hard", feedback.felt == "easy"):
        db.update("plan_topics", user_id, topic["id"], {"details": {
            **topic["details"], "hard": feedback.felt == "hard", "easy": feedback.felt == "easy"}})
        replan = True
    if replan:
        replan_now(db, user_id)
    return updated


FELT_GRADE = {"hard": "again", "ok": "good", "easy": "easy"}   # older "felt" taps on reviews


def _memory(db: Database, user_id: str, plan_id: str, topic: dict) -> dict | None:
    """A learned topic's FSRS memory state (worked out from when it was learned if no review has stored one)."""
    plan = db.get("plans", user_id, plan_id)
    profile = PlannerProfile.model_validate(plan["profile_snapshot"]) if plan else None
    rate = retention(profile) if profile else fsrs.RETENTION
    return fsrs.state_of(topic["details"], topic.get("learned_on"), topic.get("review_stage", 0), rate)


def _plan_topic(db: Database, user_id: str, topic_id: str) -> tuple[dict, dict]:
    plan = current_plan(db, user_id)
    row = db.find_one("plan_topics", user_id, plan_id=plan["id"], topic_id=topic_id)
    if row is None:
        raise AppError("not_found", "That topic isn't in your plan.", 404)
    return plan, row


def drop_topic(db: Database, user_id: str, topic_id: str) -> None:
    """Take a topic out of the plan for good (from the coach). Work already done on it stays counted."""
    plan, row = _plan_topic(db, user_id, topic_id)
    if row["status"] == "done":
        raise AppError("not_droppable", "This topic is already finished.", 409)
    if row["details"].get("dropped"):
        return
    db.update("plan_topics", user_id, row["id"], {"status": "cut", "details": {**row["details"], "dropped": True}})
    db.update("plans", user_id, plan["id"], {"settings": {
        **plan["settings"], "changes": _add_changes(plan, [f"Removed from your plan: {row['title']}"], today())}})
    replan_now(db, user_id)


PRIORITY_WORDS = {"must": "a must-do", "should": "a should-do", "nice": "nice to have"}


def set_topic_priority(db: Database, user_id: str, topic_id: str, priority: str) -> None:
    """Must / should / nice for one topic (from the coach). Must-dos are planned first and cut last. A topic you
    had removed comes back."""
    plan, row = _plan_topic(db, user_id, topic_id)
    details = {k: v for k, v in row["details"].items() if k != "dropped"} | {"priority_set": True}
    update: dict = {"priority": priority, "details": details}
    if row["details"].get("dropped"):
        update["status"] = "in_progress" if row["done_minutes"] else "planned"
    db.update("plan_topics", user_id, row["id"], update)
    db.update("plans", user_id, plan["id"], {"settings": {**plan["settings"], "changes": _add_changes(
        plan, [f"{row['title']} is now {PRIORITY_WORDS[priority]}"], today())}})
    replan_now(db, user_id)


def replan_now(db: Database, user_id: str) -> None:
    active = load_active(db, user_id)
    if active is not None:
        refreshed(db, user_id, active, force=True)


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
        break
    replan_now(db, user_id)   # the new score feeds the plan: weak areas get practice, strong ones close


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


# ---------- Calendar feed ----------

def calendar_link(db: Database, user_id: str, base_url: str) -> dict:
    plan = current_plan(db, user_id)
    version = calendar_feed.calendar_settings(plan).get("version", 0)
    url = f"{base_url.rstrip('/')}/api/v2/calendar/{calendar_feed.token(user_id, version)}.ics"
    return {"url": url, "webcal_url": "webcal://" + url.split("://", 1)[1],
            "reminder_time": calendar_feed.reminder_time(plan)}


def set_calendar(db: Database, user_id: str, reminder_time: str | None = None, new_link: bool = False) -> None:
    """Your reminder time (the study block starts then, with an alert), or a new link (the old one stops working)."""
    plan = current_plan(db, user_id)
    calendar = dict(calendar_feed.calendar_settings(plan))
    if reminder_time:
        calendar["reminder_time"] = reminder_time
    if new_link:
        calendar["version"] = calendar.get("version", 0) + 1
    db.update("plans", user_id, plan["id"], {"settings": {**plan["settings"], "calendar": calendar}})


def calendar_ics(db: Database, value: str) -> str:
    """The feed behind a calendar link. 404 for a wrong, old or revoked link."""
    parsed = calendar_feed.parse(value)
    plan = db.find_one("plans", parsed[0], status="active") if parsed else None
    if plan is None or calendar_feed.calendar_settings(plan).get("version", 0) != parsed[1]:
        raise AppError("not_found", "Calendar not found", 404)
    tasks = plan_tasks(db, parsed[0], plan["id"], today() - timedelta(days=calendar_feed.PAST_DAYS))
    return calendar_feed.ics(plan, tasks, today(), datetime.now(UTC))
