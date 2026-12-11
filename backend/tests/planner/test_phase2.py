"""Planner phase 2, the "live" planner: the one-tap rating after a task teaches the plan your pace, mock scores
feed the plan, every re-plan says what it changed, a forecast from your real pace, the catch-up week, a forgiving
streak, and coach buttons that edit the plan (with a preview first)."""

from datetime import date, timedelta

import pytest

from app.coach.schemas import CoachAction
from app.coach.service import valid_actions
from app.planner import live, service
from tests.planner.conftest import MONDAY, profile
from tests.resume.conftest import auth

PROFILE = profile().model_dump(mode="json")


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    clock = {"today": MONDAY}
    monkeypatch.setattr(service, "today", lambda: clock["today"])
    return clock


def tasks(client, **params):
    return client.get("/api/v2/plans/current/tasks", params=params, headers=auth()).json()


def current(client):
    return client.get("/api/v2/plans/current", headers=auth()).json()


def tick(client, task_id, status="done"):
    return client.patch(f"/api/v2/tasks/{task_id}", json={"status": status}, headers=auth())


def rate(client, task_id, **body):
    return client.post(f"/api/v2/tasks/{task_id}/feedback", json=body, headers=auth())


def topic_rows(db):
    return {r["topic_id"]: r for r in db.tables["plan_topics"].values()}


def interview(db, report, when="2026-12-07T10:00:00+00:00"):
    db.insert("interviews", "user-a", {"track": "mixed", "status": "completed", "score": 50, "report": report,
                                       "created_at": when, "completed_at": when})


# ---------- Pace ----------

def test_pace_is_pulled_towards_the_estimate_until_there_are_a_few_ratings():
    def done(minutes, actual, work=None):
        details = {"actual_minutes": actual} | ({"work": work} if work else {})
        return {"status": "done", "kind": "learn", "subject": "os", "minutes": minutes, "details": details,
                "date": "2026-12-07"}
    assert live.pace([done(30, 60)]) == {"os": 1.15}            # one rating: 2x, pulled most of the way back
    assert live.pace([done(30, 60)] * 12)["os"] == 1.68            # many ratings: close to your real 2x
    assert live.pace([done(30, 31)] * 12) == {}                    # about as estimated: nothing to learn
    # a task already stretched by your pace (45 min for 30 min of work) that took 45 min means "1.5x", not "1x"
    assert live.pace([done(45, 45, work=30)] * 12)["os"] == pytest.approx(1.36, abs=0.01)


def test_rating_tasks_teaches_the_plan_your_pace(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    learn = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] == "learn"][0]
    assert rate(client, learn["id"], actual_minutes=60).status_code == 409        # tick it first
    assert tick(client, learn["id"]).status_code == 200
    subject = learn["subject"]
    later = [t for t in tasks(client) if t["kind"] == "learn" and t["subject"] == subject][1:]
    for task in later[:5]:      # five more done and rated "took twice as long"
        tick(client, task["id"])
    for task in [learn, *later[:5]]:
        assert rate(client, task["id"], actual_minutes=task["minutes"] * 2, felt="ok").status_code == 200

    view = current(client)
    pace = {p["subject"]: p["factor"] for p in view["pace"]}
    assert pace[subject] > 1.3
    stretched = [t for t in tasks(client) if t["subject"] == subject and t["status"] == "todo"
                 and t["details"].get("work")]
    assert stretched and all(t["minutes"] > t["details"]["work"] for t in stretched)
    assert any("takes you about" in n for n in view["changes"]["notes"])
    # the "what changed" card goes away once seen
    assert client.post("/api/v2/plans/current/changes/seen", headers=auth()).json()["changes"] is None


def test_hard_and_easy_change_reviews(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    learn = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] == "learn"][0]
    tick(client, learn["id"])
    rate(client, learn["id"], felt="hard")
    assert topic_rows(db)[learn["topic_id"]]["details"]["hard"] is True
    rate(client, learn["id"], felt="easy")
    assert topic_rows(db)[learn["topic_id"]]["details"]["hard"] is False

    plan = db.find_one("plans", "user-a", status="active")
    topic = db.insert("plan_topics", "user-a", {
        "plan_id": plan["id"], "topic_id": "os.extra", "subject": "os", "title": "Extra", "priority": "should",
        "source": "curriculum", "position": 99, "planned_minutes": 30, "done_minutes": 30, "status": "done",
        "learned_on": "2026-12-01", "review_stage": 1, "details": {}})
    review = db.insert("plan_tasks", "user-a", {
        "plan_id": plan["id"], "date": MONDAY.isoformat(), "position": 0, "kind": "review", "subject": "os",
        "topic_id": "os.extra", "title": "Review", "minutes": 15, "status": "todo", "details": {"stage": 2}})
    tick(client, review["id"])
    good = db.get("plan_topics", "user-a", topic["id"])["details"]["fsrs"]
    assert good["reps"] == 2 and good["s"] > 5            # ticked = recalled ("good"): weeks until the next one
    rate(client, review["id"], felt="hard")             # older "felt hard" on a review = forgot it
    again = db.get("plan_topics", "user-a", topic["id"])["details"]["fsrs"]
    assert again["s"] < good["s"] and again["lapses"] == 1
    soon = [t for t in tasks(client) if t["topic_id"] == "os.extra" and t["kind"] == "review" and t["status"] == "todo"]
    assert soon and soon[0]["date"] <= (MONDAY + timedelta(days=4)).isoformat()   # comes back within days


# ---------- Mock scores feed the plan ----------

def test_weak_hr_answers_add_practice_and_a_strong_os_score_closes_the_checkpoint(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    interview(db, {"topics": {"os": 85}, "questions": [
        {"type": "behavioral", "topic": "behavioral", "score": 40},
        {"type": "fundamentals", "topic": "os", "score": 85}]}, when="2999-01-01T00:00:00+00:00")
    view = client.post("/api/v2/plans/current/replan", headers=auth()).json()
    rows = topic_rows(db)
    assert rows["practice.hr_stories"]["priority"] == "must"
    assert "os.relearn" not in rows
    checkpoints = [r for r in rows.values() if r["source"] == "checkpoint" and r["subject"] == "os"]
    assert checkpoints and all(r["status"] == "done" for r in checkpoints)
    notes = " ".join(view["changes"]["notes"])
    assert "HR answers 40/100" in notes and "Your 85 in OS closed" in notes


def test_the_latest_score_counts_and_a_better_one_closes_the_relearn_topic(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    interview(db, {"topics": {"dbms": 45}, "questions": []}, when="2999-01-01T00:00:00+00:00")
    client.post("/api/v2/plans/current/replan", headers=auth())
    assert topic_rows(db)["dbms.relearn"]["status"] == "planned"
    interview(db, {"topics": {"dbms": 80}, "questions": []}, when="2999-01-02T00:00:00+00:00")
    client.post("/api/v2/plans/current/replan", headers=auth())
    assert topic_rows(db)["dbms.relearn"]["status"] == "done"
    assert topic_rows(db)["dbms.relearn"]["details"]["closed_by_score"] == 80


# ---------- Forecast, catch-up week ----------

def test_forecast_uses_planned_hours_first_then_your_real_pace(client, _today):
    view = client.post("/api/v2/plans", json=PROFILE, headers=auth()).json()
    assert view["forecast"]["basis"] == "planned"
    _today["today"] = MONDAY + timedelta(days=8)       # a week of nothing done
    view = current(client)
    assert view["forecast"]["basis"] == "recent"
    assert view["forecast"]["status"] == "behind" and view["forecast"]["finish_date"] is None
    assert view["catch_up_offer"] == "behind"


def test_monday_after_a_missed_week_offers_a_fresh_start(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    _today["today"] = MONDAY + timedelta(days=7)
    assert current(client)["catch_up_offer"] == "new_week"
    view = client.post("/api/v2/plans/current/catch-up-mode", json={"on": False}, headers=auth()).json()
    assert view["catch_up_offer"] is None                   # "not now" hides it for the week
    assert view["catch_up_mode"] is None


def test_catch_up_week_starts_fewer_new_topics(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    first = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] == "learn"][0]
    tick(client, first["id"])
    week = {"start": (MONDAY + timedelta(days=1)).isoformat(), "end": (MONDAY + timedelta(days=6)).isoformat()}

    def new_topics():
        return {t["topic_id"] for t in tasks(client, **week) if t["topic_id"] and t["kind"] != "review"}
    normal = new_topics()
    view = client.post("/api/v2/plans/current/catch-up-mode", json={"on": True}, headers=auth()).json()
    assert view["catch_up_mode"]["until"] == (MONDAY + timedelta(days=6)).isoformat()
    assert view["catch_up_offer"] is None
    assert len(new_topics()) < len(normal)
    assert any("Catch-up week on" in n for n in view["changes"]["notes"])


# ---------- Streak ----------

def test_streak_forgives_rest_days_and_two_missed_days_a_week():
    p = profile(weekday_hours=2, weekend_hours=0)            # weekends are rest days
    friday = MONDAY + timedelta(days=4)

    def task(day, status):
        return {"date": day.isoformat(), "status": status}
    done = [task(MONDAY - timedelta(days=3), "done"),        # last Friday
            task(MONDAY, "done"), task(MONDAY + timedelta(days=1), "skipped"),   # one missed day (Tuesday)
            task(MONDAY + timedelta(days=2), "done"), task(MONDAY + timedelta(days=3), "done")]
    days, skips = live.streak(done, p, friday)
    assert (days, skips) == (7, 1)          # last Friday .. Thursday; the weekend never counted against it
    more = done + [task(MONDAY + timedelta(days=d), "skipped") for d in (4,)] + [task(friday + timedelta(days=0),
                                                                                       "skipped")]
    assert live.streak(more, p, friday + timedelta(days=1))[1] == 0
    assert live.streak([], p, friday) == (0, 2)


# ---------- Coach tools ----------

def test_coach_plan_edits_are_checked_and_previewed():
    context = {"today": "2026-12-07", "plan": {
        "target_date": "2027-03-01", "hours": {"weekday": 2, "weekend": 4}, "tasks": [],
        "topics": [{"id": "os.deadlocks", "title": "Deadlocks", "priority": "should", "minutes_left": 60}]}}
    actions = [
        CoachAction(type="set_hours", label="Add 30 min", minutes=30),
        CoachAction(type="set_hours", label="Too much", minutes=600),
        CoachAction(type="drop_topic", label="Drop it", topic_id="made.up"),
        CoachAction(type="set_topic_priority", label="Make it a must", topic_id="os.deadlocks", priority="must"),
        CoachAction(type="set_target_date", label="Move date", date=date(2027, 4, 1)),
    ]
    kept = valid_actions(actions, context)
    assert [a.type for a in kept] == ["set_hours", "set_topic_priority", "set_target_date"]
    assert kept[0].preview.startswith("Adds 30 min to every study day: weekdays 2 h -> 2.5 h")
    assert "Deadlocks" in kept[1].preview and "must-do" in kept[1].preview


def test_coach_proposes_more_hours_and_the_button_works(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    reply = client.post("/api/v2/coach/messages", json={"content": "I have more time now"}, headers=auth()).json()
    action = next(a for a in reply["actions"] if a["type"] == "set_hours")
    assert action["minutes"] == 30 and "every study day" in action["preview"]
    before = current(client)["hours_per_week"]
    after = client.patch("/api/v2/plans/current", json={"add_minutes_per_day": action["minutes"]},
                         headers=auth()).json()
    assert after["hours_per_week"] > before


def test_dropping_a_topic_and_bringing_it_back(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    topic = next(t for t in tasks(client) if t["kind"] == "learn" and t["date"] > MONDAY.isoformat())["topic_id"]
    view = client.post(f"/api/v2/plans/current/topics/{topic}/drop", headers=auth()).json()
    assert next(t for t in view["topics"] if t["topic_id"] == topic)["status"] == "cut"
    assert not [t for t in tasks(client) if t["topic_id"] == topic and t["status"] == "todo"]
    view = client.post("/api/v2/plans/current/replan", headers=auth()).json()       # stays out
    assert next(t for t in view["topics"] if t["topic_id"] == topic)["status"] == "cut"

    view = client.patch(f"/api/v2/plans/current/topics/{topic}", json={"priority": "must"}, headers=auth()).json()
    back = next(t for t in view["topics"] if t["topic_id"] == topic)
    assert back["status"] != "cut" and back["priority"] == "must"
    assert client.post("/api/v2/plans/current/topics/nope/drop", headers=auth()).status_code == 404


def test_skipping_todays_task_moves_its_work_later(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    learn = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] == "learn"][0]
    assert tick(client, learn["id"], "skipped").status_code == 200
    later = [t for t in tasks(client) if t["topic_id"] == learn["topic_id"] and t["status"] == "todo"]
    assert later and min(t["date"] for t in later) > MONDAY.isoformat()


def test_dashboard_shows_the_forecast_and_skip_days(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    body = client.get("/api/v2/dashboard", headers=auth()).json()
    assert body["journey"]["forecast"]["basis"] == "planned"
    assert body["today"]["streak_skips_left"] == 2
