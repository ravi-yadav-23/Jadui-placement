"""What the coach knows about you: a compact JSON built on the server from every pillar.

The LLM never queries the database itself; it only sees this snapshot. Task ids in it are the only ids the
coach may use in actions (checked in service.py).
"""

from __future__ import annotations

import re
from datetime import timedelta

from app.core.db import Database
from app.dashboard.service import overview as dashboard_overview
from app.planner import service as planner

PRIORITY_ORDER = {"must": 0, "should": 1, "nice": 2}
MAX_TOPICS = 40


def build_context(db: Database, user_id: str) -> dict:
    today = planner.today()
    dashboard = dashboard_overview(db, user_id)
    context: dict = {
        "today": today.isoformat(),
        "readiness": {"score": dashboard.readiness.score,
                      "parts": {p.label: p.value for p in dashboard.readiness.parts}},
        "open_gaps": [g.skill for g in dashboard.open_gaps],
        "suggested_next": [a.label for a in dashboard.next_actions],
    }

    profile_row = db.find_one("planner_profiles", user_id)
    if profile_row:
        a = profile_row["answers"]
        keep = ("status", "year", "experience_years", "target_role", "target_level", "company_types", "target_date",
                "weekday_hours", "weekend_hours", "language")
        context["profile"] = {k: a.get(k) for k in keep if a.get(k) is not None}

    active = planner.load_active(db, user_id)
    if active:
        plan, tasks = active.plan, active.tasks
        topics = planner._topics(active.topics)
        upcoming = planner._window(tasks, today, today + timedelta(days=7))
        view = planner.live_view(plan, topics, tasks, today)
        forecast = view["forecast"]
        snapshot = plan["profile_snapshot"]
        context["plan"] = {
            "target_date": str(plan["target_date"]),
            "on_track": plan["feasibility"].get("on_track", True),
            "not_included": plan["feasibility"].get("cut", [])[:5],
            "hours": {"weekday": snapshot["weekday_hours"], "weekend": snapshot["weekend_hours"]},
            "forecast": {"status": forecast["status"], "finish_learning": str(forecast["finish_date"] or "unknown"),
                         "needed_by": str(forecast["learning_end"]), "minutes_per_day": forecast["minutes_per_day"],
                         "based_on": forecast["basis"]} if forecast else None,
            "catch_up_week_on": bool(view["catch_up_mode"]),
            "drives": [{"company": d["company"], "date": d["date"], "round": d["round"], "format": d["format_label"]}
                       for d in view["drives"]],
            "phase_now": next((p["name"] for p in plan["roadmap"]["phases"]
                               if str(p["start"]) <= today.isoformat() <= str(p["end"])), None),
            "next_milestones": [{"week": str(w["week_start"]), "finishes": w["finishes"][:3]}
                                for w in plan["roadmap"]["weeks"]
                                if str(w["week_start"]) >= (today - timedelta(days=today.weekday())).isoformat()
                                and w["finishes"]][:3],
            "tasks": [{"id": t["id"], "date": str(t["date"])[:10], "title": t["title"], "minutes": t["minutes"],
                       "status": t["status"]} for t in upcoming][:25],
            "topics": [{"id": t.topic_id, "title": t.title, "subject": t.subject, "priority": t.priority,
                        "status": t.status, "minutes_left": max(t.planned_minutes - t.done_minutes, 0)}
                       for t in sorted(topics, key=lambda t: (PRIORITY_ORDER[t.priority], t.subject, t.position))
                       if t.status in ("planned", "in_progress", "cut") and not t.details.get("dropped")][:MAX_TOPICS],
        }

    review = next((a for a in db.list("resume_analyses", user_id, columns="mode,status,overall_score,result,created_at",
                                      limit=10) if a["status"] == "done" and a["mode"] == "general"), None)
    if review:
        context["latest_resume_review"] = {"score": review["overall_score"],
                                           "top_actions": (review.get("result") or {}).get("top_actions", [])[:3]}

    interview = next((i for i in db.list("interviews", user_id, columns="track,status,score,report,created_at",
                                         limit=10) if i["status"] == "completed" and i.get("report")), None)
    if interview:
        report = interview["report"]
        context["latest_interview"] = {"track": interview["track"], "score": interview["score"],
                                       "topics": report.get("topics", {}), "dimensions": report.get("dimensions", {}),
                                       "gaps": report.get("gaps", [])[:4]}
    context["interview_trend"] = dashboard.interview_trend
    return context


PAGE_NAMES = {
    "/dashboard": "Today (dashboard)", "/dashboard/planner": "the study planner",
    "/dashboard/planner/setup": "the plan setup questions", "/dashboard/interview": "the mock interview list",
    "/dashboard/resume": "the resume page", "/dashboard/settings": "settings", "/dashboard/coach": "the coach page",
}
_INTERVIEW = re.compile(r"^/dashboard/interview/([A-Za-z0-9-]{1,64})$")
_ANALYSIS = re.compile(r"^/dashboard/resume/analysis/([A-Za-z0-9-]{1,64})$")


def page_focus(db: Database, user_id: str, page: str | None) -> dict | None:
    """What the student has open when they ask, so "why did I score low here?" has an answer. Only the student's
    own rows can be loaded (every read is scoped to `user_id`); an unknown path is just named, not trusted."""
    if not page:
        return None
    path = page.split("?")[0].rstrip("/") or "/dashboard"
    if match := _INTERVIEW.match(path):
        row = db.find_one("interviews", user_id, id=match.group(1))
        report = (row or {}).get("report")
        if not row or not report:
            return {"page": "a mock interview that is not finished yet"}
        return {"page": "a mock interview report", "interview": {
            "track": row["track"], "score": row.get("score"), "topics": report.get("topics", {}),
            "gaps": report.get("gaps", [])[:5],
            "questions": [{"question": q.get("question", "")[:200], "topic": q.get("topic"), "score": q.get("score"),
                           "missed": q.get("missed", [])[:3], "skipped": q.get("skipped", False)}
                          for q in report.get("questions", [])[:8]]}}
    if match := _ANALYSIS.match(path):
        row = db.find_one("resume_analyses", user_id, id=match.group(1))
        result = (row or {}).get("result")
        if not row or not result:
            return {"page": "a resume analysis that is not finished yet"}
        if row["mode"] == "jd":
            return {"page": "a resume vs job description match", "jd_match": {
                "score": row.get("overall_score"), "job": result.get("jd_title"), "company": result.get("jd_company"),
                "tier": result.get("tier"), "missing_keywords": result.get("missing_keywords", [])[:8],
                "keywords_to_surface": result.get("keywords_to_surface", [])[:8], "gaps": result.get("gaps", [])[:5],
                "unmet_requirements": [r.get("text") or r.get("requirement") for r in result.get("requirements", [])
                                       if r.get("status") in ("missing", "partial", "listed_only")][:6]}}
        return {"page": "a resume review", "resume_review": {
            "score": row.get("overall_score"), "top_actions": result.get("top_actions", [])[:3]}}
    return {"page": PAGE_NAMES.get(path, "another page of the app")}
