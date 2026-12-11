"""Planner phase 3: FSRS spaced reviews, per-topic mastery (and practice problems matched to it), drives and OAs
the plan works back from, the fuller syllabus (aptitude everywhere, OA and SQL practice, English, the ECE/EEE core
track), the private calendar feed, and planned vs actual time."""

from datetime import date, timedelta

import pytest

from app.planner import fsrs, mastery, service
from app.planner.builder import build_plan
from app.planner.scheduler import easy_problems_to_skip
from app.planner.schemas import PlanTopic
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


def learned_topic(db, topic_id="os.extra", learned="2026-11-27", **details):
    plan = db.find_one("plans", "user-a", status="active")
    return db.insert("plan_topics", "user-a", {
        "plan_id": plan["id"], "topic_id": topic_id, "subject": "os", "title": "Extra", "priority": "should",
        "source": "curriculum", "position": 99, "planned_minutes": 30, "done_minutes": 30, "status": "done",
        "learned_on": learned, "review_stage": 0,
        "details": {"subtopics": [{"id": "a", "title": "Paging", "minutes": 15}], **details}})


# ---------- FSRS ----------

def test_fsrs_intervals_grow_with_good_reviews_and_collapse_after_a_lapse():
    start = fsrs.init(fsrs.GOOD, MONDAY)
    assert fsrs.due(start) == MONDAY + timedelta(days=3)                    # S = 3.17 days at 90% recall
    assert round(fsrs.retrievability(start, fsrs.due(start)), 2) == 0.9
    good = fsrs.review(start, fsrs.GOOD, fsrs.due(start))
    easy = fsrs.review(start, fsrs.EASY, fsrs.due(start))
    again = fsrs.review(start, fsrs.AGAIN, fsrs.due(start))
    assert again["s"] < start["s"] < good["s"] < easy["s"]
    assert again["lapses"] == 1 and good["reps"] == 1
    assert fsrs.due(good, 0.93) < fsrs.due(good, 0.9)                      # "I forget": reviews come sooner
    assert fsrs.init(fsrs.HARD, MONDAY)["s"] < start["s"]                  # a topic you found hard
    # plans made before FSRS: reviews done so far count as "good" on their due days
    assert fsrs.state_of({}, MONDAY, review_stage=2)["reps"] == 2


def test_overdue_reviews_come_first_most_forgotten_first(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    learned_topic(db, "os.old", learned="2026-11-01")       # learned 5 weeks ago, never reviewed
    learned_topic(db, "os.recent", learned="2026-12-02")    # learned 5 days ago
    client.post("/api/v2/plans/current/replan", headers=auth())
    reviews = [t for t in tasks(client) if t["kind"] == "review" and t["topic_id"] in ("os.old", "os.recent")]
    first, second = reviews[0], next(t for t in reviews if t["topic_id"] == "os.recent")
    assert first["topic_id"] == "os.old" and first["date"] == MONDAY.isoformat()   # overdue: today
    assert second["date"] <= (MONDAY + timedelta(days=2)).isoformat()
    assert first["details"]["memory"] < 90 and second["details"]["memory"] < 90
    assert first["details"]["covers"] == [{"title": "Paging"}]             # recall prompts from its subtopics


def test_review_ratings_plan_the_next_review_and_undo_restores_it(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    row = learned_topic(db)
    plan = db.find_one("plans", "user-a", status="active")
    review = db.insert("plan_tasks", "user-a", {
        "plan_id": plan["id"], "date": MONDAY.isoformat(), "position": 0, "kind": "review", "subject": "os",
        "topic_id": "os.extra", "title": "Review", "minutes": 15, "status": "todo", "details": {"stage": 1}})
    tick(client, review["id"])
    good = db.get("plan_topics", "user-a", row["id"])["details"]["fsrs"]
    resp = client.post(f"/api/v2/tasks/{review['id']}/feedback", json={"recall": "easy"}, headers=auth())
    assert resp.status_code == 200 and resp.json()["details"]["grade"] == "easy"
    easy = db.get("plan_topics", "user-a", row["id"])["details"]["fsrs"]
    assert fsrs.due(easy) > fsrs.due(good)
    tick(client, review["id"], "todo")                                     # un-tick: back to before the review
    assert db.get("plan_topics", "user-a", row["id"])["details"]["fsrs"]["reps"] == 0

    view = current(client)
    topic = next(t for t in view["topics"] if t["topic_id"] == "os.extra")
    assert 0 < topic["recall"] < 100 and topic["next_review"] == MONDAY.isoformat()   # overdue: due now


# ---------- Mastery ----------

def test_mastery_levels_follow_the_evidence():
    topic = PlanTopic(topic_id="os.x", subject="os", title="X", priority="must", position=0, planned_minutes=30,
                      done_minutes=30, status="done")

    def task(kind, **details):
        return {"status": "done", "topic_id": "os.x", "kind": kind, "date": "2026-12-01", "details": details}
    hard = mastery.ratings([topic], [task("learn", felt="hard")], {})
    assert mastery.level(topic, hard["os.x"]) == "familiar"
    reviewed = [task("learn", felt="ok"), *[task("review", grade="good")] * 3]
    assert mastery.level(topic, mastery.ratings([topic], reviewed, {})["os.x"]) == "proficient"
    strong = [task("learn", felt="easy"), *[task("review", grade="easy")] * 4]
    assert mastery.level(topic, mastery.ratings([topic], strong, {"os": 90})["os.x"]) == "mastered"
    started = topic.model_copy(update={"status": "in_progress", "done_minutes": 10})
    assert mastery.level(started, None) == "learning"


def test_strong_students_skip_the_warm_up_problems():
    assert easy_problems_to_skip(8, 0.0) == 0
    assert easy_problems_to_skip(8, 1.5) >= 1
    assert easy_problems_to_skip(8, 3.0) >= 3
    assert easy_problems_to_skip(8, 9.0) == 4                              # never more than half


# ---------- Drives ----------

def test_a_drive_adds_timed_practice_in_its_format_and_a_light_day_before(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    drive_day = MONDAY + timedelta(days=12)
    view = client.put("/api/v2/plans/current/drives", json={"drives": [
        {"company": "TCS", "date": drive_day.isoformat()}]}, headers=auth()).json()
    assert view["drives"][0]["format"] == "service_test" and view["drives"][0]["days_left"] == 12
    assert any("Added TCS" in n for n in view["changes"]["notes"])
    all_tasks = tasks(client)
    prep = [t for t in all_tasks if t["details"].get("drive")]
    assert {t["date"] for t in prep if "Timed practice for TCS" in t["title"]} == {
        (drive_day - timedelta(days=d)).isoformat() for d in (10, 7, 4, 2)}
    assert not [t for t in all_tasks if t["date"] == drive_day.isoformat()]          # the day itself: free
    eve = [t for t in all_tasks if t["date"] == (drive_day - timedelta(days=1)).isoformat()]
    assert sum(t["minutes"] for t in eve) <= 60 and "Light revision" in eve[0]["title"]

    late = client.put("/api/v2/plans/current/drives", json={"drives": [
        {"company": "Amazon", "date": "2099-01-01"}]}, headers=auth())
    assert late.status_code == 422 and "target date" in late.json()["error"]["message"]
    oa = client.put("/api/v2/plans/current/drives", json={"drives": [
        {"company": "Amazon", "date": drive_day.isoformat()}]}, headers=auth()).json()
    assert oa["drives"][0]["format"] == "product_oa"


# ---------- Syllabus ----------

def test_every_entry_plan_has_aptitude_and_timed_oa_practice():
    built = build_plan(profile(company_types=["product"], goal="placement"), MONDAY, [], {})
    ids = {t.topic_id for t in built.topics}
    assert "apt.quant" in ids and "dsa.oa_timed" in ids and "dbms.sql_practice" in ids
    oa = next(t for t in built.schedule.tasks if t.topic_id == "dsa.oa_timed") if any(
        t.topic_id == "dsa.oa_timed" for t in built.schedule.tasks) else None
    assert oa is None or oa.kind == "practice"


def test_core_track_follows_the_branch(client):
    ece = build_plan(profile(company_types=["core"], branch="ece", goal="placement"), MONDAY, [], {})
    ids = {t.topic_id for t in ece.topics}
    assert {"core.analog", "core.signals", "core.circuits", "practice.english"} <= ids
    assert "core.machines" not in ids and "apt.quant" in ids
    eee = build_plan(profile(company_types=["core"], branch="eee", goal="placement"), MONDAY, [], {})
    assert "core.machines" in {t.topic_id for t in eee.topics}
    bad = client.post("/api/v2/plans", json={**PROFILE, "company_types": ["core"]}, headers=auth())
    assert bad.status_code == 422


# ---------- Calendar feed ----------

def test_calendar_feed_shows_study_blocks_and_drives_and_can_be_revoked(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    client.put("/api/v2/plans/current/drives", json={"drives": [
        {"company": "Infosys", "date": (MONDAY + timedelta(days=9)).isoformat()}]}, headers=auth())
    link = client.put("/api/v2/planner/calendar", json={"reminder_time": "19:30"}, headers=auth()).json()
    assert link["webcal_url"].startswith("webcal://") and link["reminder_time"] == "19:30"
    path = "/api/v2/calendar/" + link["url"].split("/api/v2/calendar/")[1]
    feed = client.get(path)
    assert feed.status_code == 200 and feed.headers["content-type"].startswith("text/calendar")
    text = feed.text
    assert text.startswith("BEGIN:VCALENDAR") and "TZID:Asia/Kolkata" in text
    assert f"DTSTART;TZID=Asia/Kolkata:{MONDAY:%Y%m%d}T193000" in text and "BEGIN:VALARM" in text
    assert "SUMMARY:Study: " in text and "SUMMARY:Infosys online test" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))

    assert client.get(path.replace(".ics", "x.ics")).status_code == 404     # tampered
    new = client.post("/api/v2/planner/calendar/reset", headers=auth()).json()
    assert client.get(path).status_code == 404                              # the old link is off
    assert client.get("/api/v2/calendar/" + new["url"].split("/api/v2/calendar/")[1]).status_code == 200


# ---------- Planned vs actual ----------

def test_time_log_compares_planned_and_actual_minutes(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    learn = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] == "learn"][0]
    assert current(client)["time_log"] is None
    tick(client, learn["id"])
    client.post(f"/api/v2/tasks/{learn['id']}/feedback", json={"actual_minutes": learn["minutes"] + 20},
                headers=auth())
    log = current(client)["time_log"]
    assert log["tasks"] == 1 and log["actual_minutes"] - log["planned_minutes"] == 20
    assert log["by_subject"][0]["subject"] == learn["subject"]


def test_old_profiles_without_new_answers_still_load():
    old = {k: v for k, v in PROFILE.items() if k not in ("drives", "branch")}
    assert profile().model_validate(old).drives == []
    assert date.fromisoformat(PROFILE["target_date"]) if PROFILE.get("target_date") else True


def test_a_topic_left_out_and_back_in_the_same_day_is_not_reported():
    plan = {"settings": {"changes": {"on": "2026-12-07", "notes": [f"{service.CUT_NOTE}Docker", "Added TCS"]}}}
    assert service._add_changes(plan, [f"{service.BACK_NOTE}Docker"], MONDAY)["notes"] == ["Added TCS"]
    alone = {"settings": {"changes": {"on": "2026-12-07", "notes": [f"{service.BACK_NOTE}Docker"]}}}
    assert service._add_changes(alone, [f"{service.CUT_NOTE}Docker"], MONDAY) is None
