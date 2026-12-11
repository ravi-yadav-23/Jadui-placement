"""What makes the plan "live": signals learned from what you actually do. Pure functions, no database.

  pace        how long tasks really take you, per subject, from the "took about ..." taps after ticking
              (geometric mean of actual / planned, pulled towards 1.0 until there are a few ratings)
  forecast    when you'll finish learning at your real recent rate, against when the plan needs you to
  streak      study days in a row, forgiving: rest days and breaks never count, and up to two missed days a
              week are covered by "skip days" (one missed day barely matters for a habit)
  area_scores your latest mock-interview score per area (OS, DBMS, CN, OOP, HR answers, project stories)
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from app.planner.capacity import day_minutes, final_window_days
from app.planner.schemas import PlannerProfile, PlanTopic

PACE_MIN, PACE_MAX = 0.6, 1.8
PACE_PRIOR = 4            # ratings it takes before your own pace counts as much as our estimate
PACE_WINDOW = 40          # newest rated tasks used
PACE_NOTICE = 0.05        # paces within 5% of the estimate are treated as "as estimated"

FORECAST_DAYS = 14        # the recent window your study rate is measured over
FORECAST_MIN_HISTORY = 7  # days of history needed before the forecast trusts your real rate
AHEAD_DAYS, LATE_DAYS = 7, 3

SKIPS_PER_WEEK = 2

CS_AREAS = ("os", "dbms", "cn", "oop")
AREA_LABELS = {"os": "OS", "dbms": "DBMS", "cn": "Computer Networks", "oop": "OOP", "hr": "HR answers",
               "projects": "project questions"}


def _d(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


# ---------- Pace ----------

def pace(tasks: list[dict]) -> dict[str, float]:
    """Subject -> how long tasks take you compared with the plan's estimate (1.3 = 30% longer). Only subjects
    that differ by at least 5% are listed."""
    rated = sorted((t for t in tasks if t["status"] == "done" and t["kind"] != "review"
                    and t["details"].get("actual_minutes") and t["minutes"]),
                   key=lambda t: str(t.get("done_at") or t["date"]), reverse=True)[:PACE_WINDOW]
    logs: dict[str, list[float]] = defaultdict(list)
    for task in rated:
        estimate = task["details"].get("work") or task["minutes"]   # the estimate before your pace stretched it
        ratio = min(max(task["details"]["actual_minutes"] / estimate, 1 / 3), 3.0)
        logs[task["subject"]].append(math.log(ratio))
    out = {}
    for subject, values in logs.items():
        n = len(values)
        value = math.exp(sum(values) / n * n / (n + PACE_PRIOR))
        value = round(min(max(value, PACE_MIN), PACE_MAX), 2)
        if abs(value - 1) >= PACE_NOTICE:
            out[subject] = value
    return out


# ---------- Forecast ----------

def forecast(plan: dict, topics: list[PlanTopic], tasks: list[dict], paces: dict[str, float],
             today: date) -> dict | None:
    """When you'll finish the learning part of the plan at your real pace. None once the plan has ended."""
    start, target = _d(plan["start_date"]), _d(plan["target_date"])
    if today > target:
        return None
    total_days = (target - start).days + 1
    learning_end = target - timedelta(days=final_window_days(total_days))
    remaining = sum(max(t.planned_minutes - t.done_minutes, 0) * paces.get(t.subject, 1.0)
                    for t in topics if t.status not in ("cut", "done"))
    window_start = max(start, today - timedelta(days=FORECAST_DAYS))
    history = (today - window_start).days
    if history >= FORECAST_MIN_HISTORY:
        done = sum(t["minutes"] for t in tasks if t["status"] == "done" and t["kind"] != "review"
                   and window_start <= _d(t["date"]) < today)
        rate, basis = done / history, "recent"
    else:
        profile = PlannerProfile.model_validate(plan["profile_snapshot"])
        factor = float(plan["capacity_factor"])
        days = [today + timedelta(days=i) for i in range(FORECAST_DAYS)]
        rate, basis = sum(day_minutes(profile, d) * factor for d in days) / len(days) * 0.85, "planned"
    if remaining <= 0:
        return {"status": "ahead", "finish_date": today, "learning_end": learning_end, "days_off": 0,
                "basis": basis, "minutes_per_day": round(rate)}
    if rate < 5:      # practically no study lately: no honest finish date
        return {"status": "behind", "finish_date": None, "learning_end": learning_end, "days_off": None,
                "basis": basis, "minutes_per_day": round(rate)}
    finish = today + timedelta(days=math.ceil(remaining / rate))
    days_off = (finish - learning_end).days
    status = "ahead" if days_off <= -AHEAD_DAYS else "on_track" if days_off <= LATE_DAYS else "behind"
    if status == "ahead" and basis == "planned":   # "ahead" is earned by real study, not by a fresh plan
        status = "on_track"
    return {"status": status, "finish_date": finish, "learning_end": learning_end, "days_off": days_off,
            "basis": basis, "minutes_per_day": round(rate)}


# ---------- Streak ----------

def streak(tasks: list[dict], profile: PlannerProfile, today: date) -> tuple[int, int]:
    """(streak in days, skip days left this week). The streak runs back from today (or yesterday, if today isn't
    done yet) over days with a finished task. Rest days, breaks and days with nothing planned don't break it, and
    up to SKIPS_PER_WEEK other missed days per week (Monday-Sunday) are forgiven."""
    done_days = {_d(t["date"]) for t in tasks if t["status"] == "done"}
    planned_days = {_d(t["date"]) for t in tasks}
    this_week = today - timedelta(days=today.weekday())
    if not done_days:
        return 0, SKIPS_PER_WEEK
    first = min(done_days)
    misses: dict[date, int] = defaultdict(int)
    day = today if today in done_days else today - timedelta(days=1)
    run_start = None
    while day >= first:
        if day in done_days:
            run_start = day
        elif day in planned_days and day_minutes(profile, day) > 0:
            week = day - timedelta(days=day.weekday())
            if misses[week] >= SKIPS_PER_WEEK:
                break
            misses[week] += 1
        day -= timedelta(days=1)
    if run_start is None:
        return 0, SKIPS_PER_WEEK - misses[this_week]
    end = today if today in done_days else today - timedelta(days=1)
    return (end - run_start).days + 1, max(SKIPS_PER_WEEK - misses[this_week], 0)


# ---------- Mock interview areas ----------

def area_scores(interviews: list[dict], after: str | None = None) -> dict[str, int]:
    """Area -> your LATEST mock-interview score in it (completed after `after`). CS areas come from the report's
    per-topic scores; HR from behavioural questions; projects from project and job-description questions."""
    out: dict[str, int] = {}
    done = [i for i in interviews if i["status"] == "completed" and i.get("report")
            and not (after and str(i.get("completed_at") or "") <= after)]
    for row in sorted(done, key=lambda i: str(i.get("completed_at") or i["created_at"]), reverse=True):
        report = row["report"]
        found = {t: s for t, s in (report.get("topics") or {}).items() if t in CS_AREAS}
        by_type: dict[str, list[int]] = defaultdict(list)
        for q in report.get("questions") or []:
            if not q.get("skipped"):
                by_type[{"behavioral": "hr", "project": "projects", "jd": "projects"}.get(q.get("type"), "")].append(
                    q["score"])
        for area in ("hr", "projects"):
            if by_type.get(area):
                found[area] = round(sum(by_type[area]) / len(by_type[area]))
        for area, score in found.items():
            out.setdefault(area, score)
    return out
