"""Dashboard readiness, coach grounding + action validation, and "delete my data"."""

from datetime import timedelta

import pytest

from app.coach.schemas import CoachAction
from app.coach.service import valid_actions
from app.planner import service
from tests.planner.conftest import MONDAY, profile
from tests.resume.conftest import auth

PROFILE = profile().model_dump(mode="json")


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    clock = {"today": MONDAY}
    monkeypatch.setattr(service, "today", lambda: clock["today"])
    return clock


def test_new_user_gets_setup_steps_and_no_readiness_score(client):
    body = client.get("/api/v2/dashboard", headers=auth()).json()
    assert body["readiness"]["score"] is None                       # fewer than two parts have data
    assert [s["done"] for s in body["setup"]] == [False, False, False, False]
    assert body["next_actions"][0]["label"] == "Create your study plan"
    assert body["activity"] == []


def test_readiness_is_a_weighted_mean_of_parts_with_data(client, db):
    db.insert("interviews", "user-a", {"track": "fundamentals", "status": "completed", "score": 60,
                                       "completed_at": "2026-12-06T10:00:00",
                                       "report": {"topics": {"os": 60}, "questions": [{}], "dimensions": {}}})
    db.insert("skill_gaps", "user-a", {"skill": "OS: Deadlocks", "severity": "general", "source": "interview",
                                       "source_id": "x", "resolved_at": "2026-12-06T10:00:00"})
    db.insert("skill_gaps", "user-a", {"skill": "Docker", "severity": "must_have", "source": "jd_match",
                                       "source_id": "y"})
    body = client.get("/api/v2/dashboard", headers=auth()).json()
    parts = {p["key"]: p["value"] for p in body["readiness"]["parts"]}
    assert parts == {"resume": None, "interviews": 60, "plan": None, "gaps": 50}
    assert body["readiness"]["score"] == round((60 * 35 + 50 * 15) / 50)
    assert body["open_gaps"] == [{"skill": "Docker", "source": "jd_match"}]
    assert body["activity"][0]["title"].startswith("Mock interview (CS fundamentals): 60")


def test_plan_part_counts_done_minutes_of_the_last_two_weeks(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    tasks = client.get("/api/v2/plans/current/tasks", headers=auth()).json()
    monday = [t for t in tasks if t["date"] == MONDAY.isoformat()]
    for t in monday:
        client.patch(f"/api/v2/tasks/{t['id']}", json={"status": "done"}, headers=auth())
    _today["today"] = MONDAY + timedelta(days=2)       # Monday done, Tuesday missed
    body = client.get("/api/v2/dashboard", headers=auth()).json()
    plan_part = next(p for p in body["readiness"]["parts"] if p["key"] == "plan")
    assert 0 < plan_part["value"] < 100
    assert body["setup"][0]["done"] is True
    assert any(a["kind"] == "tasks" for a in body["activity"])


def test_coach_reply_is_grounded_and_invented_actions_are_dropped(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    resp = client.post("/api/v2/coach/messages", json={"content": "I finished my first task, what next?"},
                       headers=auth())
    assert resp.status_code == 200
    reply = resp.json()
    first_task = client.get("/api/v2/plans/current/tasks", headers=auth()).json()[0]
    assert first_task["title"] in reply["content"]                   # grounded in the real plan
    types = [a["type"] for a in reply["actions"]]
    assert types == ["mark_task_done", "open_page"]                  # the invented task id was dropped
    assert reply["actions"][0]["task_id"] == first_task["id"]
    history = client.get("/api/v2/coach/messages", headers=auth()).json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert client.get("/api/v2/coach/messages", headers=auth("user-b")).json() == []
    assert client.delete("/api/v2/coach/messages", headers=auth()).status_code == 204
    assert client.get("/api/v2/coach/messages", headers=auth()).json() == []


def test_action_validation_rules():
    tasks = [{"id": "t1", "status": "todo"}, {"id": "t2", "status": "done"}]
    context = {"today": "2026-12-07", "plan": {"target_date": "2027-03-01", "tasks": tasks}}
    actions = [
        CoachAction(type="mark_task_done", label="Done", task_id="t1"),
        CoachAction(type="mark_task_done", label="Already done", task_id="t2"),
        CoachAction(type="move_task", label="Move", task_id="t1", date="2026-12-01"),      # in the past
        CoachAction(type="move_task", label="Move", task_id="t1", date="2026-12-09"),
        CoachAction(type="open_page", label="Open"),                                        # no page
        CoachAction(type="start_interview", label="Practise OS", track="fundamentals", topics=["os"]),
    ]
    kept = valid_actions(actions, context)
    assert [(a.type, a.label) for a in kept] == [("mark_task_done", "Done"), ("move_task", "Move"),
                                                 ("start_interview", "Practise OS")]
    assert valid_actions([CoachAction(type="replan", label="Re-plan")], {"today": "2026-12-07"}) == []


def test_delete_my_data_removes_everything(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    client.post("/api/v2/coach/messages", json={"content": "hi"}, headers=auth())
    client.post("/api/v2/plans", json=PROFILE, headers=auth("user-b"))
    assert client.delete("/api/v2/me/data", headers=auth()).status_code == 204
    for table in ("plans", "plan_tasks", "plan_topics", "planner_profiles", "coach_messages"):
        assert db.list(table, "user-a") == []
    assert db.list("plans", "user-b")                                 # other users untouched


# ---------- connected dashboard: heatmap, journey, subjects, insights ----------

def test_dashboard_shows_heatmap_journey_and_subjects_once_there_is_a_plan(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    tasks = client.get("/api/v2/plans/current/tasks", headers=auth()).json()
    first = next(t for t in tasks if t["date"] == MONDAY.isoformat())
    client.patch(f"/api/v2/tasks/{first['id']}", json={"status": "done"}, headers=auth())
    body = client.get("/api/v2/dashboard", headers=auth()).json()

    heat = {d["date"]: d["minutes"] for d in body["heatmap"]}
    assert len(body["heatmap"]) == 12 * 7 + MONDAY.weekday() + 1       # 12 full weeks + this week so far
    assert heat[MONDAY.isoformat()] == first["minutes"]
    assert body["journey"]["days_left"] > 0 and sum(p["current"] for p in body["journey"]["phases"]) == 1
    assert body["subjects"] and all(s["planned_minutes"] > 0 for s in body["subjects"])
    assert 1 <= len(body["insights"]) <= 3


def test_weak_interview_topic_insight_says_when_the_plan_covers_it():
    from app.dashboard.insights import insights

    tasks = [{"date": MONDAY + timedelta(days=3), "subject": "os", "status": "todo", "minutes": 60}]
    found = insights(today=MONDAY, tasks=tasks, journey_=None, plan_rate=None, streak=0, scores={"os": 45, "dbms": 80},
                     interview_trend=[45], resume_score=None, new_gaps=[], last_interview_at=MONDAY.isoformat())
    assert found[0].title == "OS is your weakest interview topic (45/100)"
    assert found[0].text == "Your plan has OS on Thursday."
    assert "OS" in found[0].ask

    none_planned = insights(today=MONDAY, tasks=[], journey_=None, plan_rate=None, streak=0, scores={"os": 45},
                            interview_trend=[], resume_score=None, new_gaps=[], last_interview_at=MONDAY.isoformat())
    assert none_planned[0].text == "Your plan has no OS in the next 7 days."


def test_insights_are_capped_and_good_news_comes_last():
    from app.dashboard.insights import insights

    found = insights(today=MONDAY, tasks=[], journey_=None, plan_rate=30, streak=5, scores={"cn": 40},
                     interview_trend=[40, 70], resume_score=50, new_gaps=["Docker", "Redis", "Kafka"],
                     last_interview_at=None)
    assert len(found) == 3
    assert [i.tone for i in found] == ["warning", "warning", "info"]
    assert found[2].title == "New gaps not in your plan yet: Docker, Redis and 1 more"


def test_coach_sees_the_open_interview_report_but_never_another_users(db):
    from app.coach.context import page_focus

    report = {"topics": {"os": 40}, "gaps": ["OS: Deadlocks"], "dimensions": {},
              "questions": [{"question": "What is a deadlock?", "topic": "os", "score": 40,
                             "missed": ["Coffman conditions"]}]}
    mine = db.insert("interviews", "user-a", {"track": "fundamentals", "status": "completed", "score": 40,
                                              "report": report})
    theirs = db.insert("interviews", "user-b", {"track": "fundamentals", "status": "completed", "score": 90,
                                                "report": report})
    focus = page_focus(db, "user-a", f"/dashboard/interview/{mine['id']}")
    assert focus["interview"]["questions"][0]["missed"] == ["Coffman conditions"]
    assert "interview" not in page_focus(db, "user-a", f"/dashboard/interview/{theirs['id']}")
    assert page_focus(db, "user-a", "/dashboard/planner?tab=roadmap") == {"page": "the study planner"}
    assert page_focus(db, "user-a", "/dashboard/interview/../../etc") == {"page": "another page of the app"}


def test_coach_accepts_the_open_page(client):
    reply = client.post("/api/v2/coach/messages", json={"content": "What next?", "page": "/dashboard/planner"},
                        headers=auth())
    assert reply.status_code == 200 and reply.json()["role"] == "assistant"


def test_journey_covers_the_time_before_a_replan():
    from app.dashboard.insights import journey
    from app.planner.schemas import SubjectAllocation

    plan = {"start_date": MONDAY - timedelta(days=30), "target_date": MONDAY + timedelta(days=60),
            "roadmap": {"phases": [{"name": "Core", "start": MONDAY, "end": MONDAY + timedelta(days=60)}]}}
    alloc = [SubjectAllocation(subject="dsa", label="DSA", weight=100, planned_minutes=1000, done_minutes=250)]
    result = journey(plan, alloc, MONDAY)
    assert [p.name for p in result.phases] == ["Done so far", "Core"]
    assert result.phases[0].end == MONDAY - timedelta(days=1)
    assert (result.time_percent, result.done_percent, result.days_left) == (33, 25, 60)
