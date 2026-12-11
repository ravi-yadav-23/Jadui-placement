"""Build `app/demo/data/fixture.json`: the AI-made part of the demo account, made ONCE with the real models.

What it runs, through the real API, in an in-memory database (nothing touches Supabase):
  1. resume v1 upload + general analysis          (the "before" score)
  2. the plan's AI tailoring for the demo profile
  3. mock interview 1: CS fundamentals             (answers below; scored by the AI at the end)
  4. resume v2 upload + a job description + JD-matched analysis + a fresh general review
  5. mock interview 2: behavioural
  6. mock interview 3: CS fundamentals again       (shows improvement)
Each step's rows are saved with the day it happened (relative to the plan's start); app/demo/seed.py replays them.

    .venv/Scripts/python scripts/build_demo_fixture.py           # real models, from backend/.env (about 16 calls)
    .venv/Scripts/python scripts/build_demo_fixture.py --fake    # dry run with the fake model: checks the answers

Run it only to change the demo. The live site never calls a model for the demo account.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
DATA = BACKEND / "app" / "demo" / "data"
BUILD_USER = "00000000-0000-4000-8000-00000000de00"
SKIP_TABLES = {"plans", "plan_topics", "plan_tasks", "plan_checkins", "planner_profiles", "coach_messages"}

PROFILE = {
    "status": "student", "degree": "btech", "year": 3, "graduation": "2028-05", "goal": "placement",
    "stack": ["java", "javascript", "react", "node", "sql"], "target_role": "sde", "company_types": ["product"],
    "weekday_hours": 2, "weekend_hours": 4, "rest_day": "none", "study_time": "evening", "session_minutes": 60,
    "learn_by": "doing", "blockers": ["forgetting", "stuck_on_problems"], "language": "java", "language_comfort": 3,
    "ratings": {"dsa": 2, "os": 1, "dbms": 2, "cn": 1, "oop": 3, "system_design": 0, "aptitude": 2},
    "problems_solved": "150_300", "projects": 2, "projects_deployed": True, "interview_history": "oa_failed",
    "worries": ["dsa", "cs"], "target_companies": ["Amazon", "Flipkart", "Microsoft"],
}

JD = """Software Development Engineer Intern (Summer 2027) - Northwind Commerce, Bengaluru

About the team: Northwind Commerce runs an online marketplace for 30 million shoppers in India. Interns join the
Orders and Payments teams and ship production code in a 10-week internship, with a pre-placement offer for strong
performers.

What you will do:
- Design, build and test backend services in Java or Go that handle order placement and payment status.
- Write clean, well-tested code and take part in code reviews.
- Improve the performance and reliability of existing APIs; add monitoring and alerts.
- Work with product managers and senior engineers to break features into small, shippable pieces.

What we look for:
- Strong problem solving with data structures and algorithms.
- Good knowledge of one of Java, C++, Go or Python, and object-oriented design.
- Fundamentals of operating systems, DBMS (SQL, indexing, transactions) and computer networks.
- Experience building REST APIs and using Git.

Good to have:
- Exposure to AWS, Docker and Kubernetes.
- Basics of system design: caching, load balancing, message queues such as Kafka.
- Projects or internships with measurable impact.
"""

# Answers by question text. Mock interview 1 is shaky, interview 3 is clearly better: the scores should rise.
ANSWERS: dict[str, str] = {}
ANSWERS_FILE = Path(__file__).with_name("demo") / "answers.json"

EVENTS = [
    {"name": "resume-v1", "day": -6, "time": [21, 15]},
    {"name": "interview-1", "day": 9, "time": [19, 40], "track": "fundamentals", "count": 5, "seed": 4211,
     "topics": ["os", "dbms", "cn", "oop"]},
    {"name": "resume-v2", "day": 24, "time": [22, 5]},
    {"name": "interview-2", "day": 31, "time": [18, 50], "track": "behavioral", "count": 4, "seed": 5150,
     "topics": ["os", "dbms", "cn", "oop"]},
    {"name": "interview-3", "day": 50, "time": [20, 10], "track": "fundamentals", "count": 6, "seed": 6033,
     "topics": ["os", "dbms", "cn", "oop"]},
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true", help="dry run with the fake model (no API calls)")
    args = parser.parse_args()
    os.environ["DATABASE_BACKEND"] = "memory"
    if args.fake:
        os.environ["LLM_PROVIDER"] = "fake"
    os.chdir(BACKEND)   # settings read backend/.env

    from fastapi.testclient import TestClient

    from app.core.auth import CurrentUser, get_current_user
    from app.core.db import InMemoryDatabase, get_db
    from app.interview import service as interview_service
    from app.main import app

    ANSWERS.update(json.loads(ANSWERS_FILE.read_text(encoding="utf-8")))
    db = InMemoryDatabase()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=BUILD_USER, email=None)
    client = TestClient(app)
    missing: list[str] = []

    def ok(response, *codes):
        if response.status_code not in (codes or (200, 201, 202)):
            request = response.request
            raise SystemExit(f"{request.method} {request.url} -> {response.status_code} {response.text}")
        return response.json()

    def wait(path: str, done=("ready", "done", "completed", "failed")):
        for _ in range(120):
            row = ok(client.get(path))
            if row["status"] in done:
                if row["status"] == "failed":
                    raise SystemExit(f"{path} failed: {row.get('error')}")
                return row
            time.sleep(1)
        raise SystemExit(f"{path} took too long")

    def upload(version: str) -> dict:
        pdf = (DATA / f"resume-{version}.pdf").read_bytes()
        row = ok(client.post("/api/v2/resumes", files={"file": (f"Aarav_Mehta_Resume_{version}.pdf", pdf,
                                                                  "application/pdf")},
                             data={"title": "Aarav Mehta resume" + (" (updated)" if version == "v2" else "")}))
        return wait(f"/api/v2/resumes/{row['id']}")

    def interview(event: dict) -> dict:
        original = interview_service.random.randint
        interview_service.random.randint = lambda a, b: event["seed"]
        try:
            row = ok(client.post("/api/v2/interviews", json={"track": event["track"], "mode": "interview",
                                                             "question_count": event["count"],
                                                             "topics": event["topics"]}))
        finally:
            interview_service.random.randint = original
        path = f"/api/v2/interviews/{row['id']}"
        for _ in range(60):
            detail = ok(client.get(path))
            asked = [t for t in detail["turns"] if t["status"] == "asked"]
            if detail["status"] != "active" or not asked:
                break
            turn = asked[0]
            answer = ANSWERS.get(turn["question"])
            if answer is None:
                missing.append(turn["question"])
                answer = "I'm not sure about this one."
            ok(client.post(f"{path}/turns/{turn['id']}/answer", json={"answer": answer, "answer_mode": "voice"}))
        return wait(path, done=("completed", "failed"))

    def snapshot() -> dict[str, set[str]]:
        return {t: set(rows) for t, rows in db.tables.items()}

    def new_rows(before: dict[str, set[str]]) -> dict[str, list[str]]:
        return {t: [i for i in rows if i not in before.get(t, set())] for t, rows in db.tables.items()
                if t not in SKIP_TABLES and any(i not in before.get(t, set()) for i in rows)}

    captured = []
    tailoring = None
    for event in EVENTS:
        before, base = snapshot(), datetime.now(UTC).isoformat()
        print("event:", event["name"], flush=True)
        mock = None
        if event["name"] == "resume-v1":
            resume = upload("v1")
            wait(f"/api/v2/analyses/{ok(client.post('/api/v2/analyses', json={'resume_id': resume['id'], 'mode': 'general', 'target_role': 'Software Development Engineer'}))['id']}")  # noqa: E501
        elif event["name"] == "resume-v2":
            resume = upload("v2")
            jd = ok(client.post("/api/v2/jds", json={"raw_text": JD, "title": "SDE Intern (Summer 2027)",
                                                     "company": "Northwind Commerce"}))
            jd = wait(f"/api/v2/jds/{jd['id']}")
            wait(f"/api/v2/analyses/{ok(client.post('/api/v2/analyses', json={'resume_id': resume['id'], 'mode': 'jd', 'jd_id': jd['id']}))['id']}")  # noqa: E501
            # a fresh general review too, so the dashboard's resume score reflects the updated version
            wait(f"/api/v2/analyses/{ok(client.post('/api/v2/analyses', json={'resume_id': resume['id'], 'mode': 'general', 'target_role': 'Software Development Engineer'}))['id']}")  # noqa: E501
        else:
            interview(event)
            mock = {"track": event["track"], "topics": event["topics"] if event["track"] == "fundamentals" else []}
        captured.append({"name": event["name"], "day": event["day"], "time": event["time"], "base": base,
                         "mock": mock, "ids": new_rows(before)})

        if event["name"] == "resume-v1":   # the plan is made a few days after the first resume
            gaps = [g["skill"] for g in db.list("skill_gaps", BUILD_USER, limit=50) if not g.get("resolved_at")]
            PROFILE["include_gaps"] = list(dict.fromkeys(gaps))[:8]
            print("event: plan tailoring", flush=True)
            ok(client.post("/api/v2/plans", json=PROFILE), 201)
            plan = db.find_one("plans", BUILD_USER, status="active")
            settings_ = plan["settings"]
            if settings_.get("tailoring_status") != "done":
                raise SystemExit(f"tailoring did not run: {settings_.get('tailoring_status')}")
            tailoring = {"tailoring": settings_["tailoring"], "summary": plan.get("summary"),
                         "projects": plan.get("projects") or []}

    if missing:
        print("\nQuestions without a written answer (add them to scripts/demo/answers.json):")
        for q in dict.fromkeys(missing):
            print(" -", q)
        if not args.fake:
            raise SystemExit(1)

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str) and BUILD_USER in value:
            return value.replace(BUILD_USER, "{user}")
        return value

    files: dict[str, str] = {}
    events = []
    for event in captured:
        tables = {t: [clean(db.tables[t][i]) for i in ids] for t, ids in event.pop("ids").items()}
        for row in tables.get("resumes", []):
            version = "v2" if "updated" in row["title"] else "v1"
            files[row["storage_path"]] = f"resume-{version}.pdf"
        events.append({**event, "tables": tables})
    for row in db.list("interviews", BUILD_USER, limit=10):
        print(f"interview {row['track']}: score {row.get('score')}")
    for row in db.list("resume_analyses", BUILD_USER, limit=10):
        print(f"analysis {row['mode']}: score {row.get('overall_score')}")

    out = {"version": 1, "built_at": datetime.now(UTC).isoformat(timespec="seconds"), "fake": args.fake,
           "profile": PROFILE, "tailoring": clean(tailoring), "events": events, "files": files}
    target = DATA / ("fixture.fake.json" if args.fake else "fixture.json")
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", target.relative_to(BACKEND))


if __name__ == "__main__":
    random.seed(11)
    main()
