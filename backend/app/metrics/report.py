"""Turns raw rows into the metrics report. Pure: rows in, numbers out (no database, no clock reads).

Every number is computed from production data. Nothing is estimated except where the name says so, and every
"resume line" carries its sample size and is only marked ready when the sample is big enough to mean something.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

GOOD = {"LCP": 2500, "INP": 200, "CLS": 100, "FCP": 1800, "TTFB": 800}   # Core Web Vitals "good" (CLS x1000)
MIN_USERS = 30           # product claims need at least this many users
MIN_PAIRS = 10           # "improved by" claims need at least this many users with a before and after
MIN_REQUESTS = 500       # latency claims need at least this many requests
MIN_VITALS = 100


def pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in 0-100)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)


def _ts(value) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _day(value) -> date:
    return date.fromisoformat(str(value)[:10])


class Users(BaseModel):
    total: int
    new: int                               # signed up in the period
    active_7d: int
    active_30d: int
    activation: dict[str, float | None]    # share of users who did each first step
    came_back_pct: float | None            # active on two or more different days
    d7_retention_pct: float | None         # active 7+ days after their first activity (users old enough)
    d7_eligible: int


class Study(BaseModel):
    users_with_plan: int
    tasks_due: int
    tasks_done: int
    completion_pct: float | None
    hours_done: float


class Outcome(BaseModel):
    count: int
    average: float | None
    users_with_two: int                    # users with a first and a later result
    average_gain: float | None             # latest minus first, averaged over those users
    improved_pct: float | None


class PurposeStats(BaseModel):
    purpose: str
    calls: int
    ok_pct: float | None
    p50_ms: float | None
    p95_ms: float | None
    avg_tokens: float | None


class ModelStats(BaseModel):
    model: str
    calls: int
    ok_pct: float | None
    share_of_answers_pct: float | None


class Llm(BaseModel):
    calls: int
    ok_pct: float | None
    recovered: int                         # failed calls that another model answered within a minute
    requests_ok_pct: float | None          # share of requests that got an answer (after fallbacks)
    by_purpose: list[PurposeStats]
    by_model: list[ModelStats]
    tokens_per_interview: float | None
    tokens_per_review: float | None


class RouteStats(BaseModel):
    route: str
    count: int
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    error_pct: float | None


class Api(BaseModel):
    requests: int
    p50_ms: float | None
    p95_ms: float | None
    error_pct: float | None
    routes: list[RouteStats]


class Vital(BaseModel):
    name: str
    samples: int
    p75: float | None                      # ms (CLS: unitless x1000)
    good_pct: float | None


class ResumeLine(BaseModel):
    text: str
    sample: str
    ready: bool
    needs: str | None = None


class Report(BaseModel):
    generated_at: str
    period_days: int
    users: Users
    study: Study
    resume_reviews: Outcome
    interviews: Outcome
    coach_messages: int
    llm: Llm
    api: Api
    vitals: list[Vital]
    resume_lines: list[ResumeLine] = Field(default_factory=list)


def _outcome(rows: list[dict], score_key: str) -> Outcome:
    by_user: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in rows:
        by_user[r["user_id"]].append((str(r["created_at"]), float(r[score_key])))
    gains = []
    for items in by_user.values():
        if len(items) >= 2:
            items.sort()
            gains.append(items[-1][1] - items[0][1])
    scores = [float(r[score_key]) for r in rows]
    return Outcome(count=len(rows), average=round(sum(scores) / len(scores), 1) if scores else None,
                   users_with_two=len(gains), average_gain=round(sum(gains) / len(gains), 1) if gains else None,
                   improved_pct=pct(sum(g > 0 for g in gains), len(gains)))


def _llm(calls: list[dict], interviews_done: int, reviews_done: int) -> Llm:
    ok_calls = [c for c in calls if c["ok"]]
    # A request = the attempts for one purpose by one user; a failed attempt followed within 60 s by a success
    # (another model) was recovered by the fallback chain.
    recovered = failed_final = 0
    by_key: dict[tuple, list[dict]] = defaultdict(list)
    for c in calls:
        by_key[(c.get("user_id"), c["purpose"])].append(c)
    for items in by_key.values():
        items.sort(key=lambda c: str(c["created_at"]))
        for i, c in enumerate(items):
            if c["ok"]:
                continue
            later = [n for n in items[i + 1:] if _ts(n["created_at"]) - _ts(c["created_at"]) <= timedelta(seconds=60)]
            if any(n["ok"] for n in later):
                recovered += 1
            elif not later:
                failed_final += 1
    requests = len(ok_calls) + failed_final

    purposes = []
    for purpose in sorted({c["purpose"] for c in calls}):
        rows = [c for c in calls if c["purpose"] == purpose]
        good = [c for c in rows if c["ok"]]
        lat = [c["latency_ms"] for c in good if c.get("latency_ms") is not None]
        tok = [(c.get("input_tokens") or 0) + (c.get("output_tokens") or 0) for c in good]
        purposes.append(PurposeStats(purpose=purpose, calls=len(rows), ok_pct=pct(len(good), len(rows)),
                                     p50_ms=percentile(lat, 50), p95_ms=percentile(lat, 95),
                                     avg_tokens=round(sum(tok) / len(tok)) if tok else None))
    models = []
    for model in sorted({c["model"] for c in calls}):
        rows = [c for c in calls if c["model"] == model]
        good = [c for c in rows if c["ok"]]
        models.append(ModelStats(model=model, calls=len(rows), ok_pct=pct(len(good), len(rows)),
                                 share_of_answers_pct=pct(len(good), len(ok_calls))))

    def tokens(prefix: str) -> int:
        return sum((c.get("input_tokens") or 0) + (c.get("output_tokens") or 0)
                   for c in ok_calls if c["purpose"].startswith(prefix))

    return Llm(calls=len(calls), ok_pct=pct(len(ok_calls), len(calls)), recovered=recovered,
               requests_ok_pct=pct(len(ok_calls), requests), by_purpose=purposes,
               by_model=sorted(models, key=lambda m: -m.calls),
               tokens_per_interview=round(tokens("interview_") / interviews_done) if interviews_done else None,
               tokens_per_review=round(tokens("resume_review") / reviews_done) if reviews_done else None)


def _api(rows: list[dict]) -> Api:
    api = [r for r in rows if r["kind"] == "api"]
    values = [r["value_ms"] for r in api]
    routes = []
    for name in {r["name"] for r in api}:
        items = [r for r in api if r["name"] == name]
        v = [r["value_ms"] for r in items]
        routes.append(RouteStats(route=name, count=len(items), p50_ms=percentile(v, 50), p95_ms=percentile(v, 95),
                                 p99_ms=percentile(v, 99),
                                 error_pct=pct(sum((r.get("status") or 0) >= 500 for r in items), len(items))))
    routes.sort(key=lambda r: -r.count)
    return Api(requests=len(api), p50_ms=percentile(values, 50), p95_ms=percentile(values, 95),
               error_pct=pct(sum((r.get("status") or 0) >= 500 for r in api), len(api)), routes=routes[:15])


def _vitals(rows: list[dict]) -> list[Vital]:
    out = []
    for name in GOOD:
        v = [r["value_ms"] for r in rows if r["kind"] == "web_vital" and r["name"] == name]
        out.append(Vital(name=name, samples=len(v), p75=percentile(v, 75),
                         good_pct=pct(sum(x <= GOOD[name] for x in v), len(v))))
    return out


def build(data: dict[str, list[dict]], now: datetime, days: int = 30) -> Report:
    """`data`: rows per table (all users), already limited to what the report needs. `now` is timezone-aware."""
    since = now - timedelta(days=days)
    users = data.get("users", [])
    activity: dict[str, set[date]] = defaultdict(set)

    def touch(uid, when) -> None:
        if uid and when:
            activity[uid].add(_day(when))

    for r in data.get("resumes", []):
        touch(r["user_id"], r["created_at"])
    for r in data.get("resume_analyses", []):
        touch(r["user_id"], r["created_at"])
    for r in data.get("interviews", []):
        touch(r["user_id"], r["created_at"])
    for r in data.get("plans", []):
        touch(r["user_id"], r["created_at"])
    for r in data.get("plan_tasks", []):
        if r["status"] == "done":
            touch(r["user_id"], r.get("done_at") or r["date"])
    for r in data.get("coach_messages", []):
        if r.get("role") == "user":
            touch(r["user_id"], r["created_at"])

    today = now.date()
    ids = [u["id"] for u in users]

    def has(table: str, cond=lambda r: True) -> set[str]:
        return {r["user_id"] for r in data.get(table, []) if cond(r)}

    eligible = [u for u in ids if activity.get(u) and min(activity[u]) <= today - timedelta(days=7)]
    retained = [u for u in eligible if max(activity[u]) >= min(activity[u]) + timedelta(days=7)]
    user_stats = Users(
        total=len(ids), new=sum(_ts(u["created_at"]) >= since for u in users),
        active_7d=sum(any(d >= today - timedelta(days=6) for d in activity.get(u, ())) for u in ids),
        active_30d=sum(any(d >= today - timedelta(days=29) for d in activity.get(u, ())) for u in ids),
        activation={
            "uploaded_resume": pct(len(has("resumes") & set(ids)), len(ids)),
            "made_plan": pct(len(has("plans") & set(ids)), len(ids)),
            "finished_mock_interview": pct(len(has("interviews", lambda r: r["status"] == "completed") & set(ids)),
                                           len(ids)),
            "asked_coach": pct(len(has("coach_messages", lambda r: r.get("role") == "user") & set(ids)), len(ids)),
        },
        came_back_pct=pct(sum(len(activity.get(u, ())) >= 2 for u in ids), len(ids)),
        d7_retention_pct=pct(len(retained), len(eligible)), d7_eligible=len(eligible),
    )

    tasks = data.get("plan_tasks", [])
    due = [t for t in tasks if _day(t["date"]) < today]
    done = [t for t in tasks if t["status"] == "done"]
    study = Study(users_with_plan=len(has("plans")), tasks_due=len(due),
                  tasks_done=sum(t["status"] == "done" for t in due),
                  completion_pct=pct(sum(t["status"] == "done" for t in due), len(due)),
                  hours_done=round(sum(t["minutes"] for t in done) / 60, 1))

    reviews = [r for r in data.get("resume_analyses", [])
               if r["status"] == "done" and r.get("mode") == "general" and r.get("overall_score") is not None]
    interviews = [r for r in data.get("interviews", []) if r["status"] == "completed" and r.get("score") is not None]
    period = lambda rows: [r for r in rows if _ts(r["created_at"]) >= since]   # noqa: E731
    report = Report(
        generated_at=now.isoformat(timespec="seconds"), period_days=days, users=user_stats, study=study,
        resume_reviews=_outcome(reviews, "overall_score"), interviews=_outcome(interviews, "score"),
        coach_messages=sum(r.get("role") == "user" for r in data.get("coach_messages", [])),
        llm=_llm(period(data.get("llm_calls", [])), len(interviews), len(reviews)),
        api=_api(period(data.get("api_timings", []))),
        vitals=_vitals(period(data.get("api_timings", []))),
    )
    report.resume_lines = resume_lines(report)
    return report


def resume_lines(r: Report) -> list[ResumeLine]:
    """Candidate resume lines with their evidence. `ready` only when the sample is big enough."""
    lines = []

    def add(text: str, sample: str, ready: bool, needs: str | None) -> None:
        lines.append(ResumeLine(text=text, sample=sample, ready=ready, needs=None if ready else needs))

    u = r.users
    add(f"Launched to {u.total} students; {u.active_30d} active in the last 30 days, "
        f"{u.d7_retention_pct if u.d7_retention_pct is not None else '-'}% still active after a week",
        f"{u.total} users, {u.d7_eligible} old enough for week-1 retention",
        u.total >= MIN_USERS and u.d7_eligible >= MIN_USERS, f"at least {MIN_USERS} users")
    if r.api.p95_ms is not None:
        add(f"Kept p95 API latency at {r.api.p95_ms:.0f} ms (p50 {r.api.p50_ms:.0f} ms) with "
            f"{r.api.error_pct}% server errors in production",
            f"{r.api.requests} requests, last {r.period_days} days", r.api.requests >= MIN_REQUESTS,
            f"at least {MIN_REQUESTS} requests")
    lcp = next((v for v in r.vitals if v.name == "LCP"), None)
    if lcp and lcp.p75 is not None:
        add(f"Real-user page load (LCP p75) of {lcp.p75 / 1000:.1f} s; {lcp.good_pct}% of page loads rated good",
            f"{lcp.samples} page loads", lcp.samples >= MIN_VITALS, f"at least {MIN_VITALS} page loads")
    if r.llm.calls:
        add(f"Multi-provider LLM fallback (Gemini -> Gemini -> Groq) answered {r.llm.requests_ok_pct}% of AI requests; "
            f"recovered {r.llm.recovered} failed calls automatically",
            f"{r.llm.calls} LLM calls, last {r.period_days} days", r.llm.calls >= MIN_REQUESTS,
            f"at least {MIN_REQUESTS} LLM calls")
    rv = r.resume_reviews
    if rv.users_with_two:
        add(f"Students who re-ran the resume review raised their score by {rv.average_gain:+.1f} points on average "
            f"({rv.improved_pct}% improved)", f"{rv.users_with_two} students with 2+ reviews",
            rv.users_with_two >= MIN_PAIRS, f"at least {MIN_PAIRS} students with two reviews")
    iv = r.interviews
    if iv.users_with_two:
        add(f"Mock-interview scores rose {iv.average_gain:+.1f} points from first to latest attempt "
            f"({iv.improved_pct}% of repeat users improved)", f"{iv.users_with_two} students with 2+ interviews",
            iv.users_with_two >= MIN_PAIRS, f"at least {MIN_PAIRS} students with two interviews")
    if r.study.tasks_due:
        add(f"Adaptive planner re-plans missed work; students completed {r.study.completion_pct}% of "
            f"{r.study.tasks_due} scheduled study tasks ({r.study.hours_done:g} hours)",
            f"{r.study.users_with_plan} plans", r.study.users_with_plan >= MIN_USERS, f"at least {MIN_USERS} plans")
    return lines
