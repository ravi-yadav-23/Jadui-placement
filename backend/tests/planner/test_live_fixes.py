"""Planner fixes from the 2026-12 audit (phase 1): editing answers keeps progress, a re-plan never refills a day
you've started, late ticks, dropping work, setting aside work missed three times, skipped reviews stay due, the end
of a plan, one-click "doesn't fit" choices, and questionnaire answers that now change the plan."""

from datetime import timedelta

import pytest

from app.planner import service
from app.planner.builder import build_plan
from app.planner.selection import subject_weights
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


def topic_rows(db):
    return {r["topic_id"]: r for r in db.tables["plan_topics"].values()}


def test_editing_answers_keeps_progress_and_the_same_plan(client, db):
    plan = client.post("/api/v2/plans", json=PROFILE, headers=auth()).json()
    learn = next(t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] != "review")
    assert tick(client, learn["id"]).status_code == 200
    done_before = topic_rows(db)[learn["topic_id"]]["done_minutes"]

    edited = {**PROFILE, "weekday_hours": 3, "worries": ["cs"]}
    resp = client.put("/api/v2/plans/current", json=edited, headers=auth())
    assert resp.status_code == 200, resp.json()
    after = resp.json()
    assert after["id"] == plan["id"] and after["status"] == "active"
    assert [p["status"] for p in db.tables["plans"].values()] == ["active"]          # nothing archived
    assert topic_rows(db)[learn["topic_id"]]["done_minutes"] == done_before         # progress kept
    assert any(t["id"] == learn["id"] and t["status"] == "done" for t in tasks(client))   # history kept
    assert db.find_one("planner_profiles", next(iter(db.tables["plans"].values()))["user_id"])["answers"][
        "weekday_hours"] == 3

    # POST /plans is still the way to start over
    fresh = client.post("/api/v2/plans", json=PROFILE, headers=auth()).json()
    assert fresh["id"] != plan["id"]
    assert sorted(p["status"] for p in db.tables["plans"].values()) == ["active", "archived"]


def test_replan_after_starting_today_leaves_today_alone(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    today = [t for t in tasks(client) if t["date"] == MONDAY.isoformat()]
    tick(client, today[0]["id"])
    before = sorted((t["id"], t["status"]) for t in tasks(client) if t["date"] == MONDAY.isoformat())

    client.post("/api/v2/plans/current/replan", headers=auth())
    after = sorted((t["id"], t["status"]) for t in tasks(client) if t["date"] == MONDAY.isoformat())
    assert after == before                    # no fresh day of work on top of what you did
    assert any(t["date"] > MONDAY.isoformat() for t in tasks(client))


def test_yesterdays_work_can_be_ticked_late_but_not_last_week(client, db, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    monday = [t for t in tasks(client) if t["date"] == MONDAY.isoformat() and t["kind"] != "review"]
    _today["today"] = MONDAY + timedelta(days=1)
    missed = current(client)["catch_up"]["missed_tasks"]
    task = monday[0]
    done_before = topic_rows(db)[task["topic_id"]]["done_minutes"]

    resp = tick(client, task["id"])
    assert resp.status_code == 200, resp.json()
    assert resp.json()["status"] == "done" and resp.json()["details"]["late"] is True
    assert topic_rows(db)[task["topic_id"]]["done_minutes"] == done_before + task["minutes"]
    assert current(client)["catch_up"]["missed_tasks"] == missed - 1

    undo = tick(client, task["id"], "todo")                       # un-ticking makes it missed again
    assert undo.json()["status"] == "skipped" and undo.json()["details"]["missed"] is True

    _today["today"] = MONDAY + timedelta(days=5)
    assert tick(client, monday[1]["id"]).status_code == 409


def test_drop_missed_work_so_it_stops_coming_back(client, db, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    monday = [t for t in tasks(client) if t["date"] == MONDAY.isoformat()]
    planned_before = {t: r["planned_minutes"] for t, r in topic_rows(db).items()}
    _today["today"] = MONDAY + timedelta(days=1)
    assert current(client)["catch_up"]

    resp = client.post("/api/v2/plans/current/catch-up/drop", headers=auth())
    assert resp.status_code == 200, resp.json()
    assert resp.json()["catch_up"] is None
    rows = topic_rows(db)
    for task in monday:
        if task["topic_id"] and task["kind"] != "review":
            assert rows[task["topic_id"]]["planned_minutes"] < planned_before[task["topic_id"]]
    assert not [t for t in tasks(client) if t["details"].get("carried_from")]   # nothing moved any more
    assert all(t["details"].get("dropped") for t in tasks(client) if t["date"] == MONDAY.isoformat())


def test_one_task_can_be_dropped_and_done_work_cannot(client):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    first, second = [t for t in tasks(client) if t["date"] == MONDAY.isoformat()][:2]
    tick(client, first["id"])
    assert client.post(f"/api/v2/tasks/{first['id']}/drop", headers=auth()).status_code == 409
    assert client.post(f"/api/v2/tasks/{second['id']}/drop", headers=auth()).status_code == 200
    row = next(t for t in tasks(client) if t["id"] == second["id"])
    assert row["status"] == "skipped" and row["details"]["dropped"]


def test_work_missed_three_times_is_set_aside(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    for day in range(1, 15):                      # never tick anything
        _today["today"] = MONDAY + timedelta(days=day)
        plan = current(client)
        if plan["catch_up"] and plan["catch_up"]["set_aside"]:
            break
    else:
        pytest.fail("nothing was set aside after two weeks of misses")
    aside = [t for t in tasks(client) if t["details"].get("set_aside")]
    assert aside and all(t["details"]["carried_count"] >= 2 for t in aside)
    assert all(t["details"].get("carried_count", 0) <= 2 for t in tasks(client) if t["status"] == "todo")


def test_a_skipped_review_stays_due(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    some = db.tables["plan_tasks"][next(t["id"] for t in tasks(client) if t["topic_id"] and t["subject"] == "dsa")]
    review = db.insert("plan_tasks", some["user_id"],
                       {**{k: v for k, v in some.items() if k not in ("id", "user_id", "created_at")},
                        "kind": "review", "title": "Review", "minutes": 15, "details": {"stage": 1}, "status": "todo"})
    tick(client, review["id"], "skipped")
    assert topic_rows(db)[some["topic_id"]]["review_stage"] == 0      # skipping isn't doing it
    tick(client, review["id"], "done")
    assert topic_rows(db)[some["topic_id"]]["review_stage"] == 1


def test_plan_end_shows_a_summary_and_can_be_extended(client, _today):
    target = MONDAY + timedelta(days=14)
    client.post("/api/v2/plans", json={**PROFILE, "target_date": target.isoformat()}, headers=auth())
    first = next(t for t in tasks(client) if t["date"] == MONDAY.isoformat())
    tick(client, first["id"])

    _today["today"] = target + timedelta(days=2)
    plan = current(client)
    assert plan["ended"] and plan["ended"]["studied_minutes"] == first["minutes"]
    assert plan["catch_up"] is None and not plan["fit_choice_due"]
    assert not [t for t in tasks(client) if t["status"] == "todo" and t["date"] < _today["today"].isoformat()]

    new_target = _today["today"] + timedelta(days=21)
    resp = client.patch("/api/v2/plans/current", json={"target_date": new_target.isoformat()}, headers=auth())
    assert resp.status_code == 200, resp.json()
    assert resp.json()["ended"] is None and resp.json()["target_date"] == new_target.isoformat()
    assert any(t["date"] == _today["today"].isoformat() and t["status"] == "todo" for t in tasks(client))
    assert client.patch("/api/v2/plans/current", json={"target_date": _today["today"].isoformat()},
                        headers=auth()).status_code == 422


def test_doesnt_fit_offers_choices(client, db):
    tight = {**PROFILE, "weekday_hours": 0.5, "weekend_hours": 1,
             "target_date": (MONDAY + timedelta(days=28)).isoformat()}
    plan = client.post("/api/v2/plans", json=tight, headers=auth()).json()
    feasibility = plan["feasibility"]
    assert not feasibility["fits"]
    assert feasibility["later_target"] > tight["target_date"]
    assert feasibility["extra_minutes_per_day"] is None or feasibility["extra_minutes_per_day"] % 15 == 0
    assert not plan["fit_choice_due"]             # you saw it in the preview before creating

    row = next(iter(db.tables["plans"].values()))
    db.update("plans", row["user_id"], row["id"], {"settings": {**row["settings"], "fit_seen": ""}})
    assert current(client)["fit_choice_due"]
    assert not client.post("/api/v2/plans/current/fit/seen", headers=auth()).json()["fit_choice_due"]

    later = client.patch("/api/v2/plans/current", json={"target_date": feasibility["later_target"]},
                         headers=auth()).json()
    assert later["feasibility"]["demand_minutes"] - later["feasibility"]["capacity_minutes"] < \
        feasibility["demand_minutes"] - feasibility["capacity_minutes"]


def test_named_companies_goal_and_blockers_change_the_plan():
    product = subject_weights(profile(goal="placement"))
    with_tcs = subject_weights(profile(goal="placement", target_companies=["TCS"]))
    assert "aptitude" in with_tcs and with_tcs.get("aptitude", 0) > product.get("aptitude", 0)
    internship = subject_weights(profile(goal="internship"))
    assert internship["dsa"] > product["dsa"]

    distracted = build_plan(profile(blockers=["distractions"], session_minutes=90), MONDAY, [], {})
    assert max(t.minutes for t in distracted.schedule.tasks if t.subject == "dsa") <= 45
    guided = build_plan(profile(blockers=["dont_know_what"]), MONDAY, [], {})
    assert all(t.details.get("how") for t in guided.schedule.tasks if t.kind == "learn" and t.topic_id)


def test_more_time_a_day_is_one_click(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    resp = client.patch("/api/v2/plans/current", json={"add_minutes_per_day": 30}, headers=auth())
    assert resp.status_code == 200, resp.json()
    snapshot = next(iter(db.tables["plans"].values()))["profile_snapshot"]
    assert snapshot["weekday_hours"] == PROFILE["weekday_hours"] + 0.5
    assert snapshot["weekend_hours"] == PROFILE["weekend_hours"] + 0.5



def test_part_numbers_continue_after_a_replan(client, _today):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    part1 = next(t for t in tasks(client) if "(part 1)" in t["title"] and t["date"] == MONDAY.isoformat())
    tick(client, part1["id"])
    _today["today"] = MONDAY + timedelta(days=1)
    client.post("/api/v2/plans/current/replan", headers=auth())
    stem = part1["title"].split(" (part")[0]
    later = [t["title"] for t in tasks(client) if t["title"].startswith(stem) and t["status"] == "todo"]
    assert later and all("(part 1)" not in title for title in later)
