"""Syllabus v2 (subtopics, depth), the personal questions, the AI tailoring guard rails, the links to the other
pillars, and how many database round trips a page costs."""

from collections import Counter
from datetime import timedelta

import pytest

from app.core.db import InMemoryDatabase
from app.planner import service, tailor
from app.planner.builder import build_plan
from app.planner.schemas import PlanTopic, ReviewPick, TailorDraft, Tailoring, TailorPick
from app.planner.selection import allowed_depths, select_topics, subject_weights
from tests.planner.conftest import MONDAY, profile
from tests.resume.conftest import auth

PROFILE = profile().model_dump(mode="json")


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    clock = {"today": MONDAY}
    monkeypatch.setattr(service, "today", lambda: clock["today"])
    tailor.reset_cache()
    return clock


def subtopic_ids(topics: list[PlanTopic], topic_id: str) -> list[str]:
    topic = next(t for t in topics if t.topic_id == topic_id)
    return [s["id"] for s in topic.details["subtopics"]]


# ---------- Syllabus and questions ----------

def test_depth_follows_the_target_and_shrinks_the_plan():
    service_only = profile(company_types=["service"], year=4)
    top = profile(company_types=["top_product"], year=4)
    assert allowed_depths(service_only) == {"core"} and allowed_depths(top) == {"core", "deep", "extra"}
    assert allowed_depths(profile(year=1)) == {"core"}
    assert "deep" in allowed_depths(profile(status="professional", experience_years=2, target_level="mid",
                                            company_types=["service"], year=None, goal=None))
    a, b = select_topics(service_only, [], {}), select_topics(top, [], {})
    assert len(subtopic_ids(a, "os.processes")) < len(subtopic_ids(b, "os.processes"))
    assert "dsa.advanced" in {t.topic_id for t in b} and "dsa.advanced" not in {t.topic_id for t in a}
    assert not any(t.topic_id.startswith("role.cloud") for t in b)          # pool topics need the tailoring step


def test_worries_and_interview_history_shift_the_mix():
    base = subject_weights(profile())
    worried = subject_weights(profile(worries=["cs"]))
    failed_oa = subject_weights(profile(interview_history="oa_failed"))
    assert sum(worried[s] for s in ("os", "dbms", "cn", "oop")) > sum(base[s] for s in ("os", "dbms", "cn", "oop"))
    assert failed_oa["dsa"] > base["dsa"]
    assert sum(worried.values()) == pytest.approx(1)


def test_session_length_reviews_and_resources_follow_the_answers():
    p = profile(session_minutes=30, blockers=["forgetting", "stuck_on_problems"], learn_by="reading")
    built = build_plan(p, MONDAY, [], {})
    learn = [t for t in built.schedule.tasks if t.kind in ("learn", "practice") and t.subject in ("dsa", "os", "dbms")]
    assert learn and max(t.minutes for t in learn) <= 30
    stages = {t.details["stage"] for t in built.schedule.tasks if t.kind == "review"}
    assert 4 in stages                                                     # one extra early review
    first = next(t for t in built.schedule.tasks if t.subject == "os")
    assert first.details["resources"][0]["kind"] == "written"               # reading first
    assert first.details["covers"]                                         # which subtopics this session covers
    dsa_practice = next(t for t in built.schedule.tasks if t.kind == "practice" and t.subject == "dsa")
    assert "Time-box" in dsa_practice.details["how"]
    irregular = build_plan(profile(blockers=["irregular_schedule"]), MONDAY, [], {})
    assert irregular.usable_minutes < build_plan(profile(), MONDAY, [], {}).usable_minutes


def test_every_subtopic_is_covered_by_some_session():
    built = build_plan(profile(weekday_hours=4, weekend_hours=8), MONDAY, [], {})
    for topic in built.topics:
        if topic.topic_id != "os.processes":
            continue
        covered = {c["title"] for t in built.schedule.tasks if t.topic_id == topic.topic_id
                   for c in t.details.get("covers", [])}
        assert covered == {s["title"] for s in topic.details["subtopics"]}


# ---------- Tailoring guard rails ----------

def test_tailoring_keeps_only_valid_choices():
    p = profile()
    topics = select_topics(p, [], {})
    catalog = tailor.catalog(p, topics)
    subs = [s for t in catalog["topics"] for s in t["subtopics"]]
    core = next(s["id"] for s in subs if s["depth"] == "core")
    deep = next(s["id"] for s in subs if s["depth"] == "deep")
    draft = TailorDraft(
        focus=[TailorPick(id=core, reason="ok"), TailorPick(id="dsa.fake/x", reason="invented")],
        skip=[TailorPick(id=core, reason="core can't be skipped"), TailorPick(id=deep, reason="fine")],
        review_only=[ReviewPick(id=subs[3]["id"], reason="r", evidence="Python"),
                     ReviewPick(id=subs[4]["id"], reason="r", evidence="Rust")],
        add_topics=[TailorPick(id="role.cloud", reason="in demand"), TailorPick(id="dsa.trees", reason="not pool")],
        demand_notes=["Expect an online coding test first.", "There are 3 rounds."], overview="x")
    checked = tailor.check_tailoring(draft, catalog, {"skills": ["Python"], "projects": []})
    assert list(checked.focus) == [core]
    assert list(checked.skip) == [deep]
    assert list(checked.review) == [subs[3]["id"]]                      # evidence must be on the resume
    assert list(checked.add) == ["role.cloud"]
    assert checked.demand == ["Expect an online coding test first."]   # no numbers


def test_tailoring_changes_the_plan():
    p = profile()
    base = select_topics(p, [], {})
    deep = next(f"os.processes/{s}" for s in ("fork", "ipc") if f"os.processes/{s}" in
                {f"os.processes/{x}" for x in subtopic_ids(base, "os.processes")})
    tailoring = Tailoring(focus={"os.scheduling/terms": "asked a lot"}, skip={deep: "rare"},
                          add={"role.llm_apps": "in demand"})
    tailored = select_topics(p, [], {}, tailoring)
    by_id = {t.topic_id: t for t in tailored}
    assert deep.split("/")[1] not in subtopic_ids(tailored, "os.processes")
    flags = {s["id"]: s.get("flag") for s in by_id["os.scheduling"].details["subtopics"]}
    assert flags["terms"] == "focus"
    assert "role.llm_apps" in by_id and by_id["role.llm_apps"].details["added_because"] == "in demand"


def test_plan_is_tailored_in_the_background(client, db):
    resp = client.post("/api/v2/plans", json=PROFILE, headers=auth())
    assert resp.status_code == 201
    detail = client.get("/api/v2/plans/current", headers=auth()).json()
    t = detail["tailoring"]
    assert t["status"] == "done" and t["focus"] and t["added"]
    assert all("made_up" not in i["title"] for i in t["focus"])
    assert t["demand"] == ["Online coding tests come first, then a technical round."]
    assert detail["summary"]["source"] == "ai" and detail["projects"]
    added = t["added"][0]["title"]
    assert any(x["title"] == added for x in detail["topics"])
    assert t["focus"][0]["topic"]                                     # subtopics say which topic they belong to
    assert detail["upcoming_tasks"] and any(x["details"].get("covers") for x in detail["upcoming_tasks"])


def test_tailoring_failure_leaves_a_working_plan(client, db, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("LLM down")
    monkeypatch.setattr(tailor, "tailor", boom)
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    detail = client.get("/api/v2/plans/current", headers=auth()).json()
    assert detail["tailoring"]["status"] == "unavailable" and detail["upcoming_tasks"]


# ---------- Links to the other pillars ----------

def test_finished_mock_interview_ticks_the_planner_task(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    plan = db.find_one("plans", "user-a", status="active")
    task = db.insert("plan_tasks", "user-a", {
        "plan_id": plan["id"], "date": MONDAY.isoformat(), "position": 9, "kind": "checkpoint", "subject": "os",
        "topic_id": "os.checkpoint", "title": "Checkpoint", "minutes": 30, "status": "todo",
        "details": {"interview": {"track": "fundamentals", "topics": ["os"]}, "pinned": True}})
    service.complete_mock_task(db, "user-a", "behavioral", [])
    assert db.get("plan_tasks", "user-a", task["id"])["status"] == "todo"     # different kind of interview
    service.complete_mock_task(db, "user-a", "fundamentals", ["os", "dbms"])
    assert db.get("plan_tasks", "user-a", task["id"])["status"] == "done"


def test_new_gaps_after_the_plan_are_offered(client, db):
    client.post("/api/v2/plans", json=PROFILE, headers=auth())
    later = "2999-01-01T00:00:00+00:00"
    gaps = (("Kafka", "jd_match"), ("OS: Deadlocks", "interview"), ("Clear, structured answers", "interview"))
    for skill, source in gaps:
        db.insert("skill_gaps", "user-a", {"skill": skill, "severity": "must_have", "source": source,
                                           "source_id": "x", "created_at": later})
    assert set(client.get("/api/v2/plans/current", headers=auth()).json()["new_gaps"]) == {"OS: Deadlocks", "Kafka"}


def test_resume_facts_are_only_what_the_resume_says():
    facts = tailor.resume_facts({"skills": ["Python", "SQL"], "summary": "I am great at everything",
                                 "projects": [{"title": "Chat app", "tech": ["React"], "bullets": ["..."]}],
                                 "experience": [{"title": "Intern", "org": "Acme"}]})
    assert facts == {"skills": ["Python", "SQL"], "projects": [{"name": "Chat app", "tech": ["React"]}],
                     "jobs": ["Intern at Acme"]}


# ---------- Speed: database round trips ----------

class CountingDb(InMemoryDatabase):
    def __init__(self):
        super().__init__()
        self.calls = Counter()


for _name in ("insert", "get", "find_one", "list", "update", "delete", "insert_many", "delete_many",
              "update_many", "save_rows", "upsert_many"):
    def _wrap(name):
        original = getattr(InMemoryDatabase, name)

        def counted(self, *args, **kwargs):
            if not getattr(self, "_inside", False):     # count the outer call only (one network request)
                self.calls[name] += 1
            self._inside, outer = True, getattr(self, "_inside", False)
            try:
                return original(self, *args, **kwargs)
            finally:
                self._inside = outer
        return counted
    setattr(CountingDb, _name, _wrap(_name))


def test_opening_the_planner_costs_few_round_trips(_today):
    db = CountingDb()
    service.create_plan(db, "u", profile())
    db.calls.clear()
    service.current_view(db, "u")
    assert sum(db.calls.values()) <= 5                    # 1 + 4 parallel reads
    _today["today"] = MONDAY + timedelta(days=3)          # missed tasks: re-plan on open
    db.calls.clear()
    service.current_view(db, "u")
    assert sum(db.calls.values()) <= 16, db.calls         # was ~75 calls in memory / ~17 sequential on Supabase
    assert db.calls["update"] <= 1                        # missed tasks and topic changes are batched
