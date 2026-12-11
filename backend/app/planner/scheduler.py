"""The scheduler: turns topics + subject weights + your calendar into dated tasks (plan §5). Pure and deterministic.

For each day, in order:
  0. Fixed tasks for an upcoming drive or OA (timed practice in its format, light revision the day before).
  1. Spaced reviews that are due (FSRS, see fsrs.py: when the chance you still remember a topic falls to 90%),
     the most forgotten first, 15 min each, at most 20% of the day.
  2. Learning sessions until the day is full. The next subject is the one furthest BEHIND its share
     ("deficit" = weight × minutes scheduled so far − minutes this subject got), so subjects interleave
     and the mix matches the weights. A topic only starts once its prerequisites are finished.
     Weekdays get short sessions; long subjects (projects, LLD, HLD) wait for weekends when possible.
     A session is at most as long as you said you can focus (30-90 min); long subjects get up to twice that.
     Each learning session lists the subtopics it covers, in syllabus order.
  3. In the final window (last ~15% of days): revision and mock interviews from FINAL_TASKS.

Same input -> same output, so plans are testable and explainable. Nothing here calls an LLM.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.planner import fsrs
from app.planner.schemas import Phase, PlanTopic, Roadmap, WeekMilestone

REVIEW_OFFSETS = (2, 7, 21)
EXTRA_REVIEW_OFFSETS = (1, 3, 7, 21)    # "I forget what I study": one more early review
REVIEW_MINUTES = 15
MAX_REVIEW_SHARE = 0.2
CATCH_UP_REVIEW_SHARE = 0.35   # catch-up week: more room for the reviews you're most likely to have forgotten
MIN_SESSION = 25
DEFAULT_SESSION = 60
LONG_SESSION = {"projects": 120, "lld": 120, "hld": 90}
LONG_SUBJECTS = set(LONG_SESSION)
REVIEWABLE = {"dsa", "os", "dbms", "cn", "oop"}
CS_SUBJECTS = ["os", "dbms", "cn", "oop"]
CS_LABELS = {"os": "OS", "dbms": "DBMS", "cn": "Computer Networks", "oop": "OOP"}
GUIDED_HOW = ("Open the first resource and go through the topics listed above in order. Stop 10 minutes early and "
              "write three lines from memory: what it is, when it's used, one example.")


@dataclass
class TaskDraft:
    date: date
    position: int
    kind: str
    subject: str
    topic_id: str | None
    title: str
    minutes: int
    details: dict = field(default_factory=dict)


@dataclass
class Unit:
    """A topic still to be scheduled, with the minutes left."""
    topic: PlanTopic
    remaining: int
    learn_left: int
    practice_done: int = 0   # DSA practice minutes already placed (to pick the next suggested problems)
    sessions: int = 0
    first_part: int | None = None   # "part N" of the first session placed in this schedule


@dataclass
class Review:
    due: date
    topic: PlanTopic
    stage: int
    state: dict            # FSRS memory state before this review


@dataclass
class Schedule:
    tasks: list[TaskDraft]
    finished_on: dict[str, date]
    unscheduled: list[str]
    roadmap: Roadmap


@dataclass
class Settings:
    weights: dict[str, float]
    language: str                    # display name, e.g. "Python"
    minutes_per_problem: float
    level: str                       # entry | mid | senior
    reserved: dict[date, int] = field(default_factory=dict)   # minutes already taken by pinned tasks
    session: int = DEFAULT_SESSION   # longest sitting you asked for
    review_offsets: tuple[int, ...] = REVIEW_OFFSETS
    guided: bool = False             # "I don't know what to study next": every session says how to run it
    pace: dict[str, float] = field(default_factory=dict)   # learned: how long this subject really takes you
    no_new_until: date | None = None  # catch-up week: no new topics until this day (finish what you started)
    retention: float = fsrs.RETENTION   # reviews come when recall would drop below this
    skill: dict[str, float] = field(default_factory=dict)  # mastery rating per topic id (+ "dsa" overall)
    fixed: dict[date, list[tuple]] = field(default_factory=dict)   # drive prep: (kind, subject, title, min, details)
    boosts: list[tuple[date, date, set]] = field(default_factory=list)   # (from, to, subjects) get twice their share

    def per_problem(self) -> float:
        return self.minutes_per_problem * self.pace.get("dsa", 1.0)

    def catching_up(self, day: date) -> bool:
        return self.no_new_until is not None and day <= self.no_new_until

    def boosted(self, day: date) -> set:
        return set().union(*(subjects for start, end, subjects in self.boosts if start <= day <= end))

    def session_for(self, subject: str) -> int:
        if subject in LONG_SESSION:
            return min(LONG_SESSION[subject], max(self.session * 2, DEFAULT_SESSION))
        return self.session


def build_schedule(topics: list[PlanTopic], calendar: list[tuple[date, int]], final_days: int,
                   settings: Settings) -> Schedule:
    in_plan = {t.topic_id for t in topics if t.status != "cut"}
    finished: dict[str, date] = {}
    reviews: list[Review] = []
    queues: dict[str, list[Unit]] = defaultdict(list)
    for topic in sorted(topics, key=lambda t: (t.subject, t.position)):
        remaining = topic.planned_minutes - topic.done_minutes
        if topic.status == "cut":
            continue
        if topic.status == "done" or remaining <= 0:
            finished[topic.topic_id] = topic.learned_on or date.min   # done before this plan
            reviews += _pending_reviews(topic, settings)
            continue
        queues[topic.subject].append(Unit(topic, remaining, max(topic.learn_minutes - topic.done_minutes, 0)))

    allocated: dict[str, int] = defaultdict(int)
    tasks: list[TaskDraft] = []
    final_start = calendar[-final_days][0] if final_days else None
    final_counter = 0
    learning_end: date | None = None

    for day, capacity in calendar:
        capacity -= settings.reserved.get(day, 0)
        day_tasks: list[TaskDraft] = []
        for kind, subject, title, minutes, details in settings.fixed.get(day, []):
            if minutes <= capacity:
                day_tasks.append(TaskDraft(day, 0, kind, subject, None, title, minutes, dict(details)))
                capacity -= minutes
        share = CATCH_UP_REVIEW_SHARE if settings.catching_up(day) else MAX_REVIEW_SHARE
        remaining = capacity - _place_reviews(day, capacity, reviews, day_tasks, share, settings.retention)
        tried: set[str] = set()
        while remaining >= MIN_SESSION:
            subject = _pick_subject(queues, day, finished, in_plan, allocated, settings, tried)
            if subject is None:
                break
            unit = queues[subject][0]
            session = _next_session(unit, remaining, settings)
            if session is None:
                tried.add(subject)
                continue
            day_tasks.append(TaskDraft(day, 0, *session))
            learning_end = day
            minutes = session[4]
            unit.remaining -= minutes
            unit.sessions += 1
            allocated[subject] += minutes
            remaining -= minutes
            if unit.remaining <= 0:
                queues[subject].pop(0)
                finished[unit.topic.topic_id] = day
                if subject in REVIEWABLE:
                    state = fsrs.init(fsrs.first_grade(unit.topic.details), day)
                    reviews.append(Review(fsrs.due(state, settings.retention), unit.topic, 1, state))
        all_learned = not any(queues.values())
        if (final_start and day >= final_start) or (all_learned and day != learning_end):
            final_counter = _fill_final_day(day, remaining, settings, final_counter, day_tasks)
        for position, task in enumerate(day_tasks):
            task.position = position
        tasks += day_tasks

    unscheduled = [u.topic.topic_id for q in queues.values() for u in q]
    return Schedule(tasks, finished, unscheduled, _roadmap(calendar, final_days, learning_end, tasks, finished, topics))


# ---------- Reviews ----------

def _pending_reviews(topic: PlanTopic, settings: Settings) -> list[Review]:
    """The next review of a topic learned before this (re-)plan. A review you already moved to a day counts as
    done ("good") on that day, so the next one is planned after it."""
    if topic.subject not in REVIEWABLE or not topic.learned_on:
        return []
    state = fsrs.state_of(topic.details, topic.learned_on, topic.review_stage, settings.retention)
    stage = topic.review_stage + 1
    if pinned := topic.details.get("pinned_review"):
        state, stage = fsrs.review(state, fsrs.GOOD, fsrs._d(pinned)), stage + 1
    return [Review(fsrs.due(state, settings.retention), topic, stage, state)]


def _review_details(review: Review, day: date) -> dict:
    """What to do in a review: recall prompts from the topic's subtopics (CS), or re-solving a problem you did (DSA)."""
    topic = review.topic
    memory = round(100 * fsrs.retrievability(review.state, day))   # % chance you still remember it that day
    details: dict = {"stage": review.stage, "memory": memory}
    if topic.subject == "dsa" and topic.details.get("suggested"):
        problems = topic.details["suggested"]
        details["problems"] = [problems[(review.stage - 1) % len(problems)]]
        details["how"] = ("Re-solve this problem without looking at your old code, in 20 minutes. Then rate how it "
                          "went: the next review is planned from that.")
    else:
        prompts = [s["title"] for s in topic.details.get("subtopics") or []][:4]
        if prompts:
            details["covers"] = [{"title": p} for p in prompts]
        details["how"] = ("Close your notes and explain each point above out loud in a minute, then check. Rate how "
                          "much you remembered: the next review is planned from that.")
    return details


def _place_reviews(day: date, capacity: int, reviews: list[Review], out: list[TaskDraft],
                   share: float = MAX_REVIEW_SHARE, retention: float = fsrs.RETENTION) -> int:
    """Due reviews, the most forgotten (lowest chance of recall) first, within a share of the day (20%; 35% in a
    catch-up week). Ones that don't fit wait for the next day. Each placed review counts as "good" when planning
    the one after it; your real rating re-plans it."""
    budget = int(capacity * share)
    used = 0
    due = sorted((r for r in reviews if r.due <= day), key=lambda r: fsrs.retrievability(r.state, day))
    for review in due:
        if used + REVIEW_MINUTES > budget:
            break
        out.append(TaskDraft(day, 0, "review", review.topic.subject, review.topic.topic_id,
                             f"Review: {review.topic.title}", REVIEW_MINUTES, _review_details(review, day)))
        reviews.remove(review)
        after = fsrs.review(review.state, fsrs.GOOD, day)
        reviews.append(Review(fsrs.due(after, retention), review.topic, review.stage + 1, after))
        used += REVIEW_MINUTES
    return used


# ---------- Learning sessions ----------

def _started(unit: Unit) -> bool:
    return unit.topic.done_minutes > 0 or unit.sessions > 0 or unit.topic.source == "checkpoint"


def _pick_subject(queues, day, finished, in_plan, allocated, settings: Settings, tried) -> str | None:
    weights = settings.weights

    def ready(unit: Unit) -> bool:   # prerequisites outside the plan (cut / not selected) don't block
        return all(p in finished or p not in in_plan for p in unit.topic.prerequisites)

    candidates = [s for s, q in queues.items() if q and s not in tried and ready(q[0])]
    if settings.catching_up(day):   # catch-up week: finish what you started; must-haves only if nothing is
        started = [s for s in candidates if _started(queues[s][0])]
        candidates = started or [s for s in candidates if queues[s][0].topic.priority == "must"]
    weekend = day.weekday() >= 5
    if not weekend and any(s not in LONG_SUBJECTS for s in candidates):
        candidates = [s for s in candidates if s not in LONG_SUBJECTS]
    if not candidates:
        return None
    total = sum(allocated.values()) + 1

    boosted = settings.boosted(day)

    def deficit(subject: str) -> float:   # a drive coming up doubles the share of the subjects it tests
        weight = weights.get(subject, 0.05) * (2 if weekend and subject in LONG_SUBJECTS else 1) \
            * (2 if subject in boosted else 1)
        return weight * total - allocated[subject]

    return max(candidates, key=lambda s: (deficit(s), -list(weights).index(s) if s in weights else -99))


def _next_session(unit: Unit, room: int, settings: Settings):
    """(kind, subject, topic_id, title, minutes, details) for the unit's next session, or None if it doesn't fit."""
    topic = unit.topic
    details = {k: v for k, v in topic.details.items() if k not in ("subtopics", "suggested")}
    if topic.source == "checkpoint":
        if room < unit.remaining:
            return None
        return ("checkpoint", topic.subject, topic.topic_id, topic.title, unit.remaining, details)
    if task_kind := topic.details.get("task_kind"):   # e.g. timed OA practice, SQL problem sets
        longest = settings.session_for(topic.subject)
        size = min(unit.remaining, longest, room)
        if size < _min(unit):
            return None
        part = f" (part {_part(unit, topic.planned_minutes - unit.remaining, longest)})" \
            if topic.planned_minutes > longest else ""
        _cover(details, topic, topic.planned_minutes - unit.remaining, size, topic.planned_minutes)
        return (task_kind, topic.subject, topic.topic_id, topic.title + part, size, details)

    if topic.subject == "dsa" and unit.learn_left > 0:
        size = min(unit.learn_left, settings.session, room)
        if size < min(MIN_SESSION, unit.learn_left):
            return None
        _cover(details, topic, topic.learn_minutes - unit.learn_left, size, topic.learn_minutes)
        if settings.guided and "how" not in details:
            details["how"] = GUIDED_HOW
        part = f" (part {_part(unit, topic.learn_minutes - unit.learn_left, settings.session)})" \
            if topic.learn_minutes > settings.session else ""
        unit.learn_left -= size
        return ("learn", "dsa", topic.topic_id, f"Learn: {topic.title}{part}", size, details)

    longest = settings.session_for(topic.subject)
    size = min(unit.remaining, longest, room)
    if size < _min(unit):
        return None
    if topic.subject == "dsa":
        problems = max(1, round(size / settings.per_problem()))
        suggested = topic.details.get("suggested") or []
        skip = easy_problems_to_skip(len(suggested), settings.skill.get(topic.topic_id, settings.skill.get("dsa", 0.0)))
        start = min(round(unit.practice_done / settings.per_problem()) + skip, max(len(suggested) - problems, 0))
        unit.practice_done += size
        details["problems"] = suggested[start:start + problems]
        noun = "problem" if problems == 1 else "problems"
        return ("practice", "dsa", topic.topic_id, f"{topic.title}: solve {problems} {noun} in {settings.language}",
                size, details)
    kind = {"projects": "project", "lld": "practice", "aptitude": "practice"}.get(topic.subject, "learn")
    if topic.details.get("interview"):
        kind = "mock"
    part = f" (part {_part(unit, topic.planned_minutes - unit.remaining, longest)})" \
        if topic.planned_minutes > longest else ""
    _cover(details, topic, topic.planned_minutes - unit.remaining, size, topic.planned_minutes)
    if settings.guided and kind == "learn" and "how" not in details:
        details["how"] = GUIDED_HOW
    return (kind, topic.subject, topic.topic_id, topic.title + part, size, details)


TARGET_SUCCESS = 0.85      # practice works best at about 85% expected success (Wilson et al. 2019)
TOO_EASY = 0.93            # problems you'd almost surely solve are skipped


def easy_problems_to_skip(count: int, skill: float) -> int:
    """Suggested problems go from easy to hard (difficulty -1.5 .. +1.5 on the mastery scale). Leading problems
    whose expected success at your skill is above TOO_EASY are skipped, so practice starts near TARGET_SUCCESS."""
    if count < 2:
        return 0
    skip = 0
    for i in range(count - 1):
        difficulty = -1.5 + 3.0 * i / (count - 1)
        if 1 / (1 + math.exp(-(skill - difficulty))) <= TOO_EASY:
            break
        skip += 1
    return min(skip, count // 2)


def _part(unit: Unit, done: int, session: int) -> int:
    """Session number within a topic. Work finished before this (re-)plan counts too, so "part 2" doesn't turn back
    into "part 1" after a re-plan."""
    if unit.first_part is None:
        unit.first_part = math.ceil(max(done, 0) / max(session, 1)) + 1 - unit.sessions
    return unit.first_part + unit.sessions


def _cover(details: dict, topic: PlanTopic, start: int, size: int, span: int) -> None:
    """Which subtopics this session covers. Subtopics are laid end to end over the topic's minutes; a session
    covers each subtopic whose middle falls inside it (or, for a short session, the one it starts in).
    Works after a re-plan too, because `start` comes from the minutes already done."""
    subtopics = topic.details.get("subtopics") or []
    total = sum(s["minutes"] for s in subtopics)
    if not subtopics or span <= 0 or total <= 0:
        return
    scale = span / total
    covered, at, current = [], 0.0, None
    for sub in subtopics:
        length = sub["minutes"] * scale
        if start <= at + length / 2 < start + size:
            covered.append(sub)
        if at <= start < at + length:
            current = sub
        at += length
    covered = covered or [current or subtopics[-1]]
    details["covers"] = [{"title": s["title"], **({"flag": s["flag"]} if s.get("flag") else {})} for s in covered]


def _min(unit: Unit) -> int:
    """Small leftovers of a topic may be shorter than MIN_SESSION; new sessions may not."""
    return min(MIN_SESSION, unit.remaining)


# ---------- Final window ----------

def _final_tasks(settings: Settings) -> list[tuple]:
    cs = [s for s in CS_SUBJECTS if s in settings.weights]
    tasks = [("practice", "dsa", f"Timed DSA: two problems from topics you finished, in {settings.language}", 60, {})]
    if settings.level == "entry":
        tasks.append(("mock", "practice", "Mock interview: mixed campus round", 45, {"interview": {"track": "mixed"}}))
    else:
        tasks.append(("mock", "hld", "System design drill: one question, 45 minutes, then compare with a reference",
                      60, {}))
    tasks += [("learn", s, f"Revise {CS_LABELS[s]}: explain five topics out loud without notes", 30,
               {"interview": {"track": "fundamentals", "topics": [s]}}) for s in cs]
    return tasks


def _fill_final_day(day: date, room: int, settings: Settings, counter: int, out: list[TaskDraft]) -> int:
    templates = _final_tasks(settings)
    for _ in range(len(templates)):
        if room < MIN_SESSION:
            break
        kind, subject, title, minutes, details = templates[counter % len(templates)]
        size = min(minutes, room, minutes if kind == "mock" else settings.session_for(subject))
        out.append(TaskDraft(day, 0, kind, subject, None, title, size, dict(details)))
        room -= size
        counter += 1
    return counter


# ---------- Roadmap (phases + weekly milestones) ----------

def _roadmap(calendar, final_days, learning_end, tasks, finished, topics) -> Roadmap:
    """Phases follow the real schedule: learning ends where the last learning session is (or where the
    final window starts, whichever is first); everything after it is revision and mocks."""
    days = [d for d, _ in calendar]
    final_start = days[-final_days] if final_days else days[-1] + timedelta(days=1)
    if learning_end and learning_end < final_start:
        final_start = learning_end + timedelta(days=1)
    learning = [d for d in days if d < final_start]
    revision = [d for d in days if d >= final_start]
    phases = []
    if learning:
        cut1, cut2 = round(len(learning) * 0.25), round(len(learning) * 0.75)
        for name, chunk in (("Foundation", learning[:cut1]), ("Core", learning[cut1:cut2]),
                            ("Advanced", learning[cut2:])):
            if chunk:
                phases.append(Phase(name=name, start=chunk[0], end=chunk[-1]))
    if revision:
        phases.append(Phase(name="Final revision and mocks", start=revision[0], end=revision[-1]))

    titles = {t.topic_id: t.title for t in topics}
    weeks: dict[date, WeekMilestone] = {}
    for d in days:
        monday = d - timedelta(days=d.weekday())
        if monday not in weeks:
            phase = next((p.name for p in phases if p.start <= d <= p.end), phases[0].name if phases else "")
            weeks[monday] = WeekMilestone(week_start=monday, phase=phase, minutes=0, subjects={}, finishes=[])
    for task in tasks:
        week = weeks[task.date - timedelta(days=task.date.weekday())]
        week.minutes += task.minutes
        week.subjects[task.subject] = week.subjects.get(task.subject, 0) + task.minutes
    for topic_id, d in finished.items():
        monday = d - timedelta(days=d.weekday())
        if monday in weeks and topic_id in titles and d >= days[0]:
            weeks[monday].finishes.append(titles[topic_id])
    return Roadmap(phases=phases, weeks=list(weeks.values()))
