"""The demo account: one click in, looks like a student halfway through, and nothing can change it or call the AI."""

from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import InMemoryDatabase, get_db
from app.core.errors import AppError
from app.demo import seed
from app.demo.guard import DEMO_AUDIENCE, DEMO_ISSUER, signing_key
from app.llm.client import get_llm
from app.main import app
from app.planner import service as planner
from tests.resume.conftest import _test_settings, make_token  # noqa: F401  (autouse: test secret + fake LLM)

DEMO = settings.DEMO_USER_ID


@pytest.fixture
def db() -> InMemoryDatabase:
    return InMemoryDatabase()


@pytest.fixture
def client(db) -> TestClient:
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def demo_headers(client: TestClient) -> dict:
    session = client.post("/api/v2/demo/session")
    assert session.status_code == 200, session.text
    return {"Authorization": f"Bearer {session.json()['access_token']}"}


def test_demo_session_shows_a_student_halfway_through(client, db):
    headers = demo_headers(client)
    plan = client.get("/api/v2/plans/current", headers=headers)
    assert plan.status_code == 200, plan.text
    body = plan.json()
    today = planner.today()
    assert body["start_date"] == (today - timedelta(days=seed.PLAN_DAYS)).isoformat()
    assert body["tailoring"]["status"] == "done"
    tasks = list(db.tables["plan_tasks"].values())
    done = [t for t in tasks if t["status"] == "done"]
    assert len(done) > 100
    assert any(t["date"] == today.isoformat() and t["status"] == "todo" for t in tasks)   # today: still work left

    for path in ("/api/v2/resumes", "/api/v2/analyses", "/api/v2/interviews", "/api/v2/planner/summary",
                 "/api/v2/dashboard", "/api/v2/coach/threads"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text)
    interviews = client.get("/api/v2/interviews", headers=headers).json()
    assert [i["status"] for i in interviews] == ["completed"] * 3
    analyses = client.get("/api/v2/analyses", headers=headers).json()
    assert len(analyses) == 3 and all(a["status"] == "done" for a in analyses)
    assert set(db.files) == {p.replace(seed.USER, DEMO) for p in seed.fixture()["files"]}


def test_nothing_can_be_changed_in_the_demo(client, db):
    headers = demo_headers(client)
    task = next(t for t in db.tables["plan_tasks"].values() if t["status"] == "todo")
    attempts = [
        client.post("/api/v2/coach/messages", json={"text": "hi"}, headers=headers),
        client.post("/api/v2/plans/current/replan", headers=headers),
        client.patch(f"/api/v2/tasks/{task['id']}", json={"status": "done"}, headers=headers),
        client.post("/api/v2/interviews", json={"track": "fundamentals"}, headers=headers),
        client.delete("/api/v2/me/account", headers=headers),
        client.delete("/api/v2/me/data", headers=headers),
    ]
    for response in attempts:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "demo_read_only"
    assert db.tables["plan_tasks"][task["id"]]["status"] == "todo"


def test_a_real_supabase_session_for_the_demo_user_is_read_only_too(client):
    demo_headers(client)   # seed
    headers = {"Authorization": f"Bearer {make_token(DEMO)}"}
    assert client.get("/api/v2/plans/current", headers=headers).status_code == 200
    assert client.post("/api/v2/plans/current/replan", headers=headers).status_code == 403


def test_the_ai_never_runs_for_the_demo_user():
    with pytest.raises(AppError) as err:
        get_llm(None, DEMO)
    assert err.value.code == "demo_ai_off"


def test_demo_tokens_only_work_for_the_demo_user(client):
    forged = jwt.encode({"sub": "someone-else", "aud": DEMO_AUDIENCE, "iss": DEMO_ISSUER, "exp": 9_999_999_999},
                        signing_key(), algorithm="HS256")
    response = client.get("/api/v2/plans/current", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    wrong_key = jwt.encode({"sub": DEMO, "aud": DEMO_AUDIENCE, "iss": DEMO_ISSUER, "exp": 9_999_999_999},
                           "not-the-key-" * 4, algorithm="HS256")
    assert client.get("/api/v2/plans/current", headers={"Authorization": f"Bearer {wrong_key}"}).status_code == 401


def test_the_snapshot_is_rebuilt_once_a_day(db):
    today = planner.today()
    seed.ensure_seeded(db, today)
    first = db.find_one("plans", DEMO, status="active")["id"]
    seed.ensure_seeded(db, today)
    assert db.find_one("plans", DEMO, status="active")["id"] == first          # same day: untouched
    seed.ensure_seeded(db, today + timedelta(days=1))
    plans = [p for p in db.tables["plans"].values() if p["user_id"] == DEMO]
    assert len(plans) == 1
    assert plans[0]["start_date"] == (today + timedelta(days=1 - seed.PLAN_DAYS)).isoformat()
    assert len(db.tables["resumes"]) == 2                                       # old rows replaced, not added


def test_the_demo_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_USER_ID", "")
    assert client.post("/api/v2/demo/session").status_code == 404
