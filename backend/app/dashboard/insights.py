"""The parts of the Today page that connect the pillars: study heatmap, journey to the target date, subject
progress next to interview scores, and short insights with a question to ask the coach.

Everything here is computed from data already loaded for the dashboard (no extra database calls) and with no
LLM: the dashboard is opened many times a day, and rules are free, instant and always tell the truth about the
numbers. The coach (one LLM call) is one click away from every insight, with the question already written.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from app.dashboard.schemas import HeatDay, Insight, Journey, JourneyPhase, SubjectProgress, WeekStudy
from app.planner.schemas import SubjectAllocation

HEATMAP_WEEKS = 12
CS_LABELS = {"os": "OS", "dbms": "DBMS", "cn": "Computer Networks", "oop": "OOP"}
WEAK_TOPIC = 60          # an interview topic below this is worth a focused week
MAX_INSIGHTS = 3


def _d(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def heatmap(tasks: list[dict], today: date) -> list[HeatDay]:
    """Minutes of finished study per day, for the last 12 full weeks plus this week (Monday first)."""
    start = today - timedelta(days=today.weekday() + 7 * HEATMAP_WEEKS)
    minutes: dict[date, int] = defaultdict(int)
    for task in tasks:
        day = _d(task["date"])
        if task["status"] == "done" and start <= day <= today:
            minutes[day] += task["minutes"]
    return [HeatDay(date=start + timedelta(days=i), minutes=minutes.get(start + timedelta(days=i), 0))
            for i in range((today - start).days + 1)]


def weekly(tasks: list[dict], today: date, weeks: int = 8) -> list[WeekStudy]:
    """Planned vs done study minutes per week (Monday first), for the last `weeks` weeks including this one."""
    first = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    planned: dict[date, int] = defaultdict(int)
    done: dict[date, int] = defaultdict(int)
    for task in tasks:
        day = _d(task["date"])
        if day < first or day > first + timedelta(days=7 * weeks - 1):
            continue
        monday = day - timedelta(days=day.weekday())
        planned[monday] += task["minutes"]
        if task["status"] == "done":
            done[monday] += task["minutes"]
    mondays = [first + timedelta(days=7 * i) for i in range(weeks)]
    return [WeekStudy(week_start=m, planned_minutes=planned[m], done_minutes=done[m]) for m in mondays]


def journey(plan: dict, allocation: list[SubjectAllocation], today: date) -> Journey:
    start, target = _d(plan["start_date"]), _d(plan["target_date"])
    total = max((target - start).days, 1)
    planned = sum(a.planned_minutes for a in allocation)
    done = sum(a.done_minutes for a in allocation)
    phases = [JourneyPhase(name=p["name"], start=_d(p["start"]), end=_d(p["end"]),
                           current=_d(p["start"]) <= today <= _d(p["end"])) for p in plan["roadmap"]["phases"]]
    # A re-plan lays the roadmap out again from today, so the time before it gets its own segment.
    if phases and phases[0].start > start:
        phases.insert(0, JourneyPhase(name="Done so far", start=start, end=phases[0].start - timedelta(days=1),
                                      current=False))
    return Journey(start_date=start, target_date=target, days_left=max((target - today).days, 0),
                   time_percent=min(100, max(0, round(100 * (today - start).days / total))),
                   done_percent=round(100 * done / planned) if planned else 0, phases=phases)


def subjects(allocation: list[SubjectAllocation], topic_scores: dict[str, int]) -> list[SubjectProgress]:
    """Plan progress per subject, with the latest mock-interview average for the CS subjects."""
    rows = [SubjectProgress(subject=a.subject, label=a.label, planned_minutes=a.planned_minutes,
                            done_minutes=a.done_minutes, interview_score=topic_scores.get(a.subject))
            for a in allocation if a.planned_minutes > 0]
    return sorted(rows, key=lambda r: r.planned_minutes, reverse=True)


def topic_scores(interviews: list[dict]) -> dict[str, int]:
    """Average score per CS topic over the completed interviews given (newest first, already limited)."""
    scores: dict[str, list[int]] = defaultdict(list)
    for row in interviews:
        report = row.get("report") or {}
        if row["status"] == "completed":
            for topic, score in (report.get("topics") or {}).items():
                if topic in CS_LABELS:
                    scores[topic].append(score)
    return {t: round(sum(v) / len(v)) for t, v in scores.items()}


def insights(*, today: date, tasks: list[dict], journey_: Journey | None, plan_rate: int | None, streak: int,
             scores: dict[str, int], interview_trend: list[int], resume_score: int | None,
             new_gaps: list[str], last_interview_at: str | None) -> list[Insight]:
    """Up to three short, true observations, most useful first. Each carries a ready-made coach question."""
    found: list[tuple[int, Insight]] = []      # (priority, insight): lower runs first
    week = [t for t in tasks if today <= _d(t["date"]) <= today + timedelta(days=6) and t["status"] == "todo"]

    if scores:
        topic, score = min(scores.items(), key=lambda kv: kv[1])
        if score < WEAK_TOPIC:
            label = CS_LABELS[topic]
            planned = [t for t in week if t["subject"] == topic]
            when = (f"Your plan has {label} on {_d(planned[0]['date']):%A}." if planned
                    else f"Your plan has no {label} in the next 7 days.")
            found.append((1, Insight(tone="warning", title=f"{label} is your weakest interview topic ({score}/100)",
                                     text=when, ask=f"My {label} interview score is {score}. How do I fix that this "
                                     "week with the time I have?", href="/dashboard/planner")))

    if journey_ and today > journey_.target_date:
        found.append((0, Insight(
            tone="info", title="Your plan reached its target date",
            text="See what you got done, then add a few weeks or start a new plan.",
            ask="My study plan just ended. What should I focus on next?", href="/dashboard/planner")))
    elif journey_ and (fc := journey_.forecast) and fc.basis == "recent" and fc.status == "behind":
        late = "" if fc.days_off is None else (f"{round(fc.days_off / 7)} weeks" if fc.days_off >= 14
                                                 else f"{fc.days_off} days")
        found.append((2, Insight(
            tone="warning",
            title=f"At your recent pace you'd finish {late} late" if late else "Your study has stalled lately",
            text=f"The plan needs the topics done by {fc.learning_end:%d %b}. A catch-up week, a little more time a "
                 "day or a later date fixes it.",
            ask="My plan says I'm behind. Should I add time, move my date or drop something?",
            href="/dashboard/planner")))
    elif journey_ and journey_.time_percent - journey_.done_percent >= 15 and journey_.time_percent >= 10:
        found.append((2, Insight(
            tone="warning", title=f"{journey_.time_percent}% of your time has passed, {journey_.done_percent}% "
                                  "of the plan is done",
            text=f"{journey_.days_left} days to your target date.",
            ask="I'm behind my plan. What should I cut or move so I still finish the must-have topics?",
            href="/dashboard/planner?tab=progress")))
    elif plan_rate is not None and plan_rate < 50:
        found.append((2, Insight(
            tone="warning", title=f"You did {plan_rate}% of your planned study in the last 2 weeks",
            text="A smaller plan you finish beats a big one you don't.",
            ask="I keep missing my study tasks. Should I reduce my daily hours?", href="/dashboard/planner")))

    if new_gaps:
        names = ", ".join(new_gaps[:2]) + (f" and {len(new_gaps) - 2} more" if len(new_gaps) > 2 else "")
        found.append((3, Insight(tone="info", title=f"New gaps not in your plan yet: {names}",
                                 text="Found by your latest JD match or mock interview.",
                                 ask=f"Should I add {new_gaps[0]} to my study plan, and what would it replace?",
                                 href="/dashboard/planner/setup")))

    if resume_score is not None and resume_score < 60:
        found.append((4, Insight(tone="warning", title=f"Your resume review scored {resume_score}/100",
                                 text="Fix the top issues before you apply anywhere.",
                                 ask="What are the first three fixes for my resume?", href="/dashboard/resume")))

    if last_interview_at is None or _d(last_interview_at) < today - timedelta(days=7):
        found.append((5, Insight(tone="info", title="No mock interview in the last 7 days" if last_interview_at
                                 else "You haven't taken a mock interview yet",
                                 text="Ten minutes; it shows which topics need work.",
                                 ask="Which kind of mock interview should I take next, and why?",
                                 href="/dashboard/interview")))

    if len(interview_trend) >= 2 and interview_trend[-1] - interview_trend[0] >= 10:
        found.append((6, Insight(tone="success", title=f"Interview score up {interview_trend[-1] - interview_trend[0]} "
                                 f"points ({interview_trend[0]} → {interview_trend[-1]})",
                                 text="Your practice is working.", ask="What should I practise next to keep improving?",
                                 href="/dashboard/interview")))
    if streak >= 3:
        found.append((7, Insight(tone="success", title=f"{streak}-day study streak",
                                 text="Finish one task today to keep it going.",
                                 ask="What's the best task to do today to keep my streak?", href="/dashboard/planner")))

    return [i for _, i in sorted(found, key=lambda pair: pair[0])][:MAX_INSIGHTS]
