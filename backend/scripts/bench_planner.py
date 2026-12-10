"""Benchmark the planner's scheduler: how long building a full plan takes (no LLM, no database).

    cd backend
    .venv/Scripts/python scripts/bench_planner.py

Builds a 3-month plan (topics + feasibility + every dated task + roadmap) for three typical profiles, 30 times
each, and prints the median and p95 in milliseconds plus the size of each plan. Reproducible: same input, same
plan; only the timing depends on the machine.
"""

from __future__ import annotations

import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.planner.builder import build_plan  # noqa: E402
from app.planner.schemas import PlannerProfile  # noqa: E402

START = date(2026, 12, 7)
BASE = dict(status="student", degree="btech", year=3, goal="internship", target_role="backend",
            company_types=["product"], weekday_hours=2, weekend_hours=5, language="python", language_comfort=3,
            ratings={"dsa": 1, "os": 1, "dbms": 2, "cn": 0, "oop": 2}, problems_solved="lt50", projects=1)
PROFILES = {
    "3rd-year student, 12 weeks, 2 h/day": {},
    "final-year student, 4 months, 3 h/day": {"year": 4, "goal": "placement", "weekday_hours": 3,
                                              "target_date": (START + timedelta(days=120)).isoformat()},
    "professional, 6 months, mid-level, 1.5 h/day": {"status": "professional", "year": None, "goal": None,
                                                     "experience_years": 2, "target_level": "mid",
                                                     "weekday_hours": 1.5,
                                                     "target_date": (START + timedelta(days=180)).isoformat()},
}
RUNS = 30


def main() -> None:
    print(f"{'profile':48} {'median':>8} {'p95':>8} {'tasks':>6} {'topics':>7}")
    for name, overrides in PROFILES.items():
        profile = PlannerProfile.model_validate({**BASE, **overrides})
        timings = []
        for _ in range(RUNS):
            started = time.perf_counter()
            built = build_plan(profile, START, [("Docker", "jd_match")], {"os": 45})
            timings.append((time.perf_counter() - started) * 1000)
        timings.sort()
        p95 = timings[max(0, round(0.95 * RUNS) - 1)]
        print(f"{name:48} {statistics.median(timings):7.1f}ms {p95:7.1f}ms {len(built.schedule.tasks):6} "
              f"{len(built.topics):7}")


if __name__ == "__main__":
    main()
