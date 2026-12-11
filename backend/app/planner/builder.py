"""Puts the pure steps together: selection -> calendar -> feasibility -> scheduler.

    built = build_plan(profile, start=date.today(), gaps=[("Docker", "jd_match")], interview_scores={"os": 45})

Used by the API preview, plan creation, every re-plan, and the persona eval. No database, no LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.core.config import settings
from app.planner import drives, fsrs
from app.planner.capacity import (
    build_calendar,
    default_target,
    feasibility,
    final_window_days,
    fit,
    fit_options,
    topic_demand,
    usable_for_learning,
)
from app.planner.curriculum import load_curriculum
from app.planner.scheduler import EXTRA_REVIEW_OFFSETS, REVIEW_OFFSETS, Schedule, Settings, build_schedule
from app.planner.schemas import Feasibility, PlannerProfile, PlanTopic, SubjectAllocation, Tailoring
from app.planner.selection import LANGUAGES, minutes_per_problem, select_topics, skill_prior, subject_weights

DEFAULT_FACTOR = 1 - settings.PLANNER_BUFFER  # plan with 85% of the stated hours (15% buffer)
IRREGULAR_FACTOR = DEFAULT_FACTOR - 0.1       # "my schedule is unpredictable": a 25% buffer
MOTIVATION_SESSION = 45                       # "I lose motivation": no session longer than this


def start_factor(profile: PlannerProfile) -> float:
    return IRREGULAR_FACTOR if "irregular_schedule" in profile.blockers else DEFAULT_FACTOR


def session_length(profile: PlannerProfile) -> int:
    """"I lose motivation" and "my phone distracts me": no sitting longer than 45 minutes."""
    if {"motivation", "distractions"} & set(profile.blockers):
        return min(profile.session_minutes, MOTIVATION_SESSION)
    return profile.session_minutes


def retention(profile: PlannerProfile) -> float:
    return fsrs.FORGETFUL_RETENTION if "forgetting" in profile.blockers else fsrs.RETENTION


def review_offsets(profile: PlannerProfile) -> tuple[int, ...]:
    """Only used to estimate how many reviews a topic needs (the reviews themselves are planned by FSRS)."""
    return EXTRA_REVIEW_OFFSETS if "forgetting" in profile.blockers else REVIEW_OFFSETS
MIN_TOP_UP = 60
# Spare time goes to more practice in subjects that can absorb it, up to each subject's share (plan §5.2).
TOP_UPS = {
    "dsa": ("Mixed DSA practice: problems from every pattern so far", {}),
    "aptitude": ("Timed aptitude practice sets", {}),
    "practice": ("Extra mock interviews", {"interview": {"track": "mixed"}}),
    "lld": ("More machine-coding problems (90 minutes each, timed)", {}),
    "hld": ("More system design questions (45 minutes each, then compare with a reference)", {}),
}


@dataclass
class BuiltPlan:
    start: date
    target: date
    topics: list[PlanTopic]            # every topic; the ones that didn't fit have status "cut"
    schedule: Schedule
    allocation: list[SubjectAllocation]
    feasibility: Feasibility
    weights: dict[str, float]
    usable_minutes: int                # whole calendar, after the buffer


def build_plan(profile: PlannerProfile, start: date, gaps: list[tuple[str, str]],
               interview_scores: dict[str, int], factor: float | None = None,
               tailoring: Tailoring | None = None) -> BuiltPlan:
    factor = factor or start_factor(profile)
    target = profile.target_date or default_target(profile, start)
    weights = subject_weights(profile)
    topics = select_topics(profile, gaps, interview_scores, tailoring)
    calendar = build_calendar(profile, start, target, factor)
    final_days = final_window_days(len(calendar))
    capacity = usable_for_learning(calendar[:-final_days] if final_days else calendar)
    topics += top_ups(topics, weights, capacity, len(review_offsets(profile)))
    return schedule_topics(profile, topics, weights, start, target, factor, minutes_per_problem(profile))


def top_ups(topics: list[PlanTopic], weights: dict[str, float], capacity: int,
            review_count: int = len(REVIEW_OFFSETS)) -> list[PlanTopic]:
    """Hand out only the SPARE time (capacity - demand) as "extra practice" topics, split between practice-heavy
    subjects by how far each is below its share. Nice-to-have, so it is the first thing cut later."""
    spare = capacity - sum(topic_demand(t, review_count) for t in topics)
    below = {}
    for subject in TOP_UPS:
        if subject in weights:
            have = sum(topic_demand(t, review_count) for t in topics if t.subject == subject)
            below[subject] = max(int(weights[subject] * capacity) - have, 0)
    total_below = sum(below.values())
    if spare <= 0 or not total_below:
        return []
    out = []
    for subject, gap in below.items():
        minutes = min(gap, int(spare * gap / total_below))
        if minutes >= MIN_TOP_UP:
            title, details = TOP_UPS[subject]
            out.append(PlanTopic(
                topic_id=f"{subject}.extra", subject=subject, title=title, priority="nice", position=999,
                planned_minutes=minutes, details=details,
                prerequisites=[t.topic_id for t in topics if t.subject == subject and t.priority == "must"]))
    return out


def schedule_topics(profile: PlannerProfile, topics: list[PlanTopic], weights: dict[str, float], start: date,
                    target: date, factor: float, per_problem: float,
                    reserved: dict[date, int] | None = None, pace: dict[str, float] | None = None,
                    no_new_until: date | None = None, skill: dict[str, float] | None = None) -> BuiltPlan:
    """(Re)schedule from `start`. Topics cut earlier are reconsidered: more time can bring them back."""
    dropped = [t.model_copy() for t in topics if t.details.get("dropped")]   # you removed these: never brought back
    topics = [t.model_copy(update={"status": "planned"}) if t.status == "cut" else t.model_copy()
              for t in topics if not t.details.get("dropped")]
    calendar = build_calendar(profile, start, target, factor)
    final_days = final_window_days(len(calendar))
    learning = calendar[:-final_days] if final_days else calendar
    reserved_total = sum((reserved or {}).values())
    offsets = review_offsets(profile)
    kept, cut = fit(topics, usable_for_learning(learning) - reserved_total, weights, len(offsets))
    for topic in cut:
        topic.status = "cut"
    feasible = feasibility(kept, cut, learning, target, factor, len(offsets))

    settings = Settings(weights=weights, language=LANGUAGES[profile.language], minutes_per_problem=per_problem,
                        level=profile.level, reserved=reserved or {}, session=session_length(profile),
                        review_offsets=offsets, guided="dont_know_what" in profile.blockers,
                        pace=pace or {}, no_new_until=no_new_until, retention=retention(profile),
                        skill={**skill_prior(profile), **(skill or {})},
                        fixed=drives.prep_tasks(profile, start, target),
                        boosts=drives.boosts(profile, start))
    schedule = build_schedule(topics, calendar, final_days, settings)
    must_left = [t for t in topics if t.topic_id in schedule.unscheduled and t.priority == "must"]
    feasible.on_track = not must_left
    feasible.must_left = [t.title for t in must_left]
    shortfall = max(feasible.demand_minutes - feasible.capacity_minutes,
                    sum(topic_demand(t, len(offsets)) for t in must_left))
    if shortfall > 0:
        feasible.extra_minutes_per_day, feasible.later_target = fit_options(shortfall, learning, target, factor)
    topics += dropped
    return BuiltPlan(start, target, topics, schedule, allocation(topics, weights), feasible, weights,
                     sum(m for _, m in calendar))


def allocation(topics: list[PlanTopic], weights: dict[str, float]) -> list[SubjectAllocation]:
    labels = {s: subject.label for s, subject in load_curriculum().items()}
    out = []
    for subject, weight in weights.items():
        mine = [t for t in topics if t.subject == subject and t.status != "cut"]
        out.append(SubjectAllocation(subject=subject, label=labels[subject], weight=round(weight * 100),
                                     planned_minutes=sum(t.planned_minutes for t in mine),
                                     done_minutes=sum(t.done_minutes for t in mine)))
    return out
