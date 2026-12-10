"""Missed days: work comes back labelled "moved from", a catch-up summary says what happened, "day off" moves
today's tasks, and "today" is the users' local (IST) date."""

from datetime import UTC, datetime, timedelta

import pytest

from app.planner import service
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


def test_missed_work_comes_back_labelled_and_is_summarised(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    monday = [t for t in tasks(client) if t["date"] == MONDAY.isoformat()]
    missed_minutes = sum(t["minutes"] for t in monday)
    missed_topics = {t["topic_id"] for t in monday if t["topic_id"]}

    _today["today"] = MONDAY + timedelta(days=1)                   # Monday's tasks were never ticked
    plan = current(client)
    upcoming = [t for t in tasks(client) if t["status"] == "todo"]
    moved = [t for t in upcoming if t["details"].get("carried_from")]
    assert moved and all(t["details"]["carried_from"] == MONDAY.isoformat() for t in moved)
    assert {t["topic_id"] for t in moved} <= missed_topics
    assert len({(t["topic_id"], t["kind"] == "review") for t in moved}) == len(moved)   # one label per topic
    assert all(t["date"] >= _today["today"].isoformat() for t in moved)

    cu = plan["catch_up"]
    assert cu["missed_tasks"] == len(monday) and cu["missed_minutes"] == missed_minutes
    assert cu["first_day"] == cu["last_day"] == MONDAY.isoformat() and cu["days"] == 1
    assert cu["moved_tasks"] == len(moved) and not cu["day_off"]

    # a second re-plan the same day keeps the labels until the work is done
    client.post("/api/v2/plans/current/replan", headers=auth())
    assert {t["topic_id"] for t in tasks(client) if t["details"].get("carried_from")} == {t["topic_id"] for t in moved}

    # "Got it" hides the card until something else is missed
    assert client.post("/api/v2/plans/current/catch-up/seen", headers=auth()).json()["catch_up"] is None
    _today["today"] = MONDAY + timedelta(days=3)
    again = current(client)["catch_up"]
    assert again and again["first_day"] > (MONDAY + timedelta(days=1)).isoformat()


def test_no_catch_up_when_nothing_was_missed(client):
    plan = client.post("/api/v2/plans", json=PROFILE, headers=auth()).json()
    assert plan["catch_up"] is None


def test_day_off_moves_todays_tasks_to_later_days(client, db, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    today_iso = MONDAY.isoformat()
    todays = [t for t in tasks(client) if t["date"] == today_iso]
    done = todays[0]
    client.patch(f"/api/v2/tasks/{done['id']}", json={"status": "done"}, headers=auth())

    resp = client.post("/api/v2/plans/current/day-off", headers=auth())
    assert resp.status_code == 200, resp.json()
    rows = tasks(client)
    today_rows = [t for t in rows if t["date"] == today_iso]
    assert not [t for t in today_rows if t["status"] == "todo"]                 # nothing left to do today
    assert any(t["id"] == done["id"] and t["status"] == "done" for t in today_rows)   # finished work is kept
    assert all(t["details"].get("day_off") for t in today_rows if t["status"] == "skipped")
    assert any(t["details"].get("carried_from") == today_iso for t in rows if t["date"] > today_iso)
    cu = resp.json()["catch_up"]
    assert cu["day_off"] and cu["missed_tasks"] == len(todays) - 1
    busy = db.find_one("plans", "user-a", status="active")["profile_snapshot"]["busy"]
    assert busy[-1]["start"] == busy[-1]["end"] == today_iso
    assert db.find_one("planner_profiles", "user-a")["answers"]["busy"] == []   # your saved answers are untouched

    again = client.post("/api/v2/plans/current/day-off", headers=auth())
    assert again.status_code == 409


def test_today_is_the_indian_date(monkeypatch):
    monkeypatch.undo()   # the real today(), not the pinned one
    from app.core.config import settings
    ist = datetime.now(UTC) + timedelta(minutes=settings.APP_UTC_OFFSET_MINUTES)
    assert service.today() == ist.date()


def test_dashboard_shows_catch_up_and_weekly_study(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    first = tasks(client)[0]
    client.patch(f"/api/v2/tasks/{first['id']}", json={"status": "done"}, headers=auth())
    _today["today"] = MONDAY + timedelta(days=2)
    body = client.get("/api/v2/dashboard", headers=auth()).json()
    assert body["catch_up"]["days"] == 2
    assert len(body["weekly"]) == 8 and body["weekly"][-1]["week_start"] == MONDAY.isoformat()
    assert body["weekly"][-1]["done_minutes"] == first["minutes"]
    assert body["weekly"][-1]["planned_minutes"] > first["minutes"]
    assert body["interviews"] == []


def test_breaks_move_work_around_them_and_are_saved(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    start, end = (MONDAY + timedelta(days=2)).isoformat(), (MONDAY + timedelta(days=4)).isoformat()
    resp = client.put("/api/v2/plans/current/busy", json={"busy": [{"start": start, "end": end, "label": "Exams"}]},
                      headers=auth())
    assert resp.status_code == 200, resp.json()
    assert resp.json()["busy"] == [{"start": start, "end": end, "label": "Exams"}]
    assert not [t for t in tasks(client) if start <= t["date"] <= end and t["status"] == "todo"]
    assert db.find_one("planner_profiles", "user-a")["answers"]["busy"][0]["label"] == "Exams"
    # clearing the breaks gives the days back
    assert client.put("/api/v2/plans/current/busy", json={"busy": []}, headers=auth()).json()["busy"] == []
    assert [t for t in tasks(client) if start <= t["date"] <= end]
    past = {"start": (MONDAY - timedelta(days=3)).isoformat(), "end": (MONDAY - timedelta(days=1)).isoformat()}
    assert client.put("/api/v2/plans/current/busy", json={"busy": [past]}, headers=auth()).status_code == 422


def test_export_and_delete_account(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    client.post("/api/v2/plans", json=PROFILE, headers=auth("user-b"))
    body = client.get("/api/v2/me/export", headers=auth()).json()
    assert len(body["tables"]["plans"]) == 1 and body["tables"]["plan_tasks"]
    assert all(r["user_id"] == "user-a" for rows in body["tables"].values() for r in rows)
    assert client.delete("/api/v2/me/account", headers=auth()).status_code == 204
    assert db.list("plans", "user-a") == [] and db.list("plans", "user-b")
