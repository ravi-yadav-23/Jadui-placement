"""Metrics: request timings are recorded per route template, vitals are accepted anonymously, the report's numbers
are computed correctly, and only admins can read it."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import InMemoryDatabase, get_db
from app.metrics import recorder, report
from tests.resume.conftest import _test_settings, auth  # noqa: F401  (autouse: test JWT secret + fake LLM)

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
def app_client(monkeypatch):
    from app.main import app
    db = InMemoryDatabase()
    app.dependency_overrides[get_db] = lambda: db
    recorder.drain()
    yield TestClient(app), db
    app.dependency_overrides.clear()
    recorder.drain()


def test_requests_are_recorded_by_route_template(app_client):
    client, _ = app_client
    client.patch("/api/v2/tasks/abc-123", json={"status": "done"}, headers=auth())
    client.get("/health")
    client.get("/no/such/path")
    rows = recorder.drain()
    assert [r["name"] for r in rows] == ["PATCH /api/v2/tasks/{task_id}"]   # no ids, no health, no 404 probes
    assert rows[0]["kind"] == "api" and rows[0]["status"] == 404 and rows[0]["value_ms"] >= 0


def test_vitals_are_accepted_anonymously_and_bad_input_ignored(app_client):
    client, _ = app_client
    body = '{"vitals":[{"name":"LCP","value":1834.5,"page":"/dashboard"},{"name":"CLS","value":0.05,"page":"/"},' \
           '{"name":"BOGUS","value":1,"page":"/"}]}'
    plain = {"content-type": "text/plain"}
    assert client.post("/api/v2/metrics/vitals", content=body, headers=plain).status_code == 204
    assert client.post("/api/v2/metrics/vitals", content="not json").status_code == 204
    rows = recorder.drain()
    assert {(r["name"], r["value_ms"]) for r in rows} == {("LCP", 1834.5), ("CLS", 50.0)}
    assert all(r["kind"] == "web_vital" for r in rows)


def test_admin_only(app_client, monkeypatch):
    client, _ = app_client
    assert client.get("/api/v2/me", headers=auth()).json() == {"admin": False}
    assert client.get("/api/v2/admin/metrics", headers=auth()).status_code == 403
    monkeypatch.setattr(settings, "ADMIN_EMAILS", ["User-A@test.dev"])
    assert client.get("/api/v2/me", headers=auth()).json() == {"admin": True}
    body = client.get("/api/v2/admin/metrics", headers=auth()).json()
    assert body["users"]["total"] == 0 and body["period_days"] == 30


def _at(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat()


def test_report_numbers():
    data = {
        "users": [{"id": "a", "created_at": _at(20)}, {"id": "b", "created_at": _at(3)},
                  {"id": "c", "created_at": _at(40)}],
        "resumes": [{"user_id": "a", "created_at": _at(20)}],
        "resume_analyses": [
            {"user_id": "a", "mode": "general", "status": "done", "overall_score": 50, "created_at": _at(20)},
            {"user_id": "a", "mode": "general", "status": "done", "overall_score": 71, "created_at": _at(5)},
            {"user_id": "b", "mode": "general", "status": "done", "overall_score": 60, "created_at": _at(3)},
            {"user_id": "b", "mode": "jd", "status": "done", "overall_score": 90, "created_at": _at(2)},
        ],
        "interviews": [
            {"user_id": "a", "status": "completed", "score": 40, "created_at": _at(19)},
            {"user_id": "a", "status": "completed", "score": 60, "created_at": _at(4)},
            {"user_id": "b", "status": "abandoned", "score": None, "created_at": _at(2)},
        ],
        "plans": [{"user_id": "a", "created_at": _at(20)}],
        "plan_tasks": [
            {"user_id": "a", "date": _at(2)[:10], "status": "done", "minutes": 60, "done_at": _at(2)},
            {"user_id": "a", "date": _at(1)[:10], "status": "skipped", "minutes": 30, "done_at": None},
            {"user_id": "a", "date": _at(-1)[:10], "status": "todo", "minutes": 45, "done_at": None},
        ],
        "coach_messages": [{"user_id": "b", "role": "user", "created_at": _at(1)},
                           {"user_id": "b", "role": "assistant", "created_at": _at(1)}],
        "llm_calls": [
            {"user_id": "a", "purpose": "interview_judge", "model": "m1", "ok": False, "latency_ms": 30000,
             "input_tokens": None, "output_tokens": None, "created_at": _at(1)},
            {"user_id": "a", "purpose": "interview_judge", "model": "m2", "ok": True, "latency_ms": 2000,
             "input_tokens": 1000, "output_tokens": 200,
             "created_at": (NOW - timedelta(days=1) + timedelta(seconds=31)).isoformat()},
            {"user_id": "b", "purpose": "resume_review", "model": "m1", "ok": True, "latency_ms": 4000,
             "input_tokens": 3000, "output_tokens": 900, "created_at": _at(2)},
        ],
        "api_timings": [{"kind": "api", "name": "GET /x", "value_ms": float(v), "status": 500 if v == 100 else 200,
                         "created_at": _at(1)} for v in range(1, 101)]
                       + [{"kind": "web_vital", "name": "LCP", "value_ms": 2000.0, "created_at": _at(1)},
                          {"kind": "web_vital", "name": "LCP", "value_ms": 3000.0, "created_at": _at(1)}],
    }
    r = report.build(data, NOW, 30)
    assert r.users.total == 3 and r.users.new == 2
    assert r.users.active_7d == 2 and r.users.activation["uploaded_resume"] == pytest.approx(33.3)
    assert r.users.d7_eligible == 1 and r.users.d7_retention_pct == 100.0     # a: first day 20 days ago, active since
    assert r.study.tasks_due == 2 and r.study.completion_pct == 50.0 and r.study.hours_done == 1.0
    assert r.resume_reviews.count == 3 and r.resume_reviews.users_with_two == 1 and r.resume_reviews.average_gain == 21
    assert r.interviews.count == 2 and r.interviews.average_gain == 20 and r.interviews.improved_pct == 100.0
    assert r.coach_messages == 1
    assert r.llm.calls == 3 and r.llm.recovered == 1 and r.llm.requests_ok_pct == 100.0
    assert r.llm.tokens_per_interview == 600 and r.llm.tokens_per_review == 1300   # 3900 tokens over 3 reviews
    assert r.api.requests == 100 and r.api.p50_ms == 50 and r.api.p95_ms == 95 and r.api.error_pct == 1.0
    lcp = next(v for v in r.vitals if v.name == "LCP")
    assert lcp.samples == 2 and lcp.p75 == 3000 and lcp.good_pct == 50.0
    assert r.resume_lines and not any(line.ready for line in r.resume_lines)   # samples far too small to claim


def test_percentile_nearest_rank():
    assert report.percentile([], 50) is None
    assert report.percentile([5], 95) == 5
    assert report.percentile([1, 2, 3, 4], 50) == 2
