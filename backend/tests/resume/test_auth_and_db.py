import time

from app.core.db import InMemoryDatabase
from tests.resume.conftest import auth, make_token


def test_missing_token_is_rejected(client):
    resp = client.get("/api/v2/resumes")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "not_authenticated"


def test_expired_token_is_rejected(client):
    headers = {"Authorization": f"Bearer {make_token('user-a', expires_in=-120)}"}   # past the 60 s clock leeway
    resp = client.get("/api/v2/resumes", headers=headers)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "token_expired"


def test_token_from_a_clock_slightly_ahead_is_accepted(client):
    """This PC's clock can run a few seconds behind Supabase's: a token issued "in the future" must still work."""
    import time

    import jwt

    from tests.resume.conftest import TEST_SECRET
    claims = {"sub": "user-a", "aud": "authenticated", "iat": int(time.time()) + 20, "exp": int(time.time()) + 3600}
    token = jwt.encode(claims, TEST_SECRET, algorithm="HS256")
    assert client.get("/api/v2/resumes", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_wrong_signature_is_rejected(client):
    forged = make_token("user-a", secret="some-other-secret-that-is-32-bytes-long!!")
    resp = client.get("/api/v2/resumes", headers={"Authorization": f"Bearer {forged}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


def test_valid_token_returns_empty_list(client):
    resp = client.get("/api/v2/resumes", headers=auth())
    assert resp.status_code == 200
    assert resp.json() == []


def test_users_never_see_each_others_rows():
    db = InMemoryDatabase()
    row = db.insert("resumes", "user-a", {"title": "A's resume"})
    assert db.get("resumes", "user-b", row["id"]) is None
    assert db.list("resumes", "user-b") == []
    assert db.update("resumes", "user-b", row["id"], {"title": "hacked"}) is None
    db.delete("resumes", "user-b", row["id"])
    assert db.get("resumes", "user-a", row["id"])["title"] == "A's resume"


def test_token_without_subject_is_rejected(client):
    import jwt

    from tests.resume.conftest import TEST_SECRET
    token = jwt.encode({"aud": "authenticated", "exp": int(time.time()) + 3600}, TEST_SECRET, algorithm="HS256")
    resp = client.get("/api/v2/resumes", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


def test_unexpected_algorithm_is_rejected(client):
    import jwt

    claims = {"sub": "user-a", "aud": "authenticated", "exp": int(time.time()) + 3600}
    token = jwt.encode(claims, None, algorithm="none")
    resp = client.get("/api/v2/resumes", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_unreachable_signing_keys_is_a_retryable_503_not_a_sign_out(client, monkeypatch):
    """If Supabase's JWKS can't be fetched, the user's token may be fine: answer 503, never 401."""
    import jwt

    from app.core import auth as auth_module

    class Unreachable:
        def get_signing_key_from_jwt(self, _token):
            raise jwt.PyJWKClientConnectionError("network down")

    monkeypatch.setattr(auth_module, "_jwks_client", lambda: Unreachable())
    import base64
    import json as _json

    def b64(data: dict) -> str:
        return base64.urlsafe_b64encode(_json.dumps(data).encode()).rstrip(b"=").decode()

    # An RS256 token takes the JWKS path; the signature is never checked because the keys are "unreachable".
    rs_header = b64({"alg": "RS256", "typ": "JWT", "kid": "x"})
    payload = b64({"sub": "user-a", "aud": "authenticated", "exp": int(time.time()) + 3600})
    sig = "c2ln"
    resp = client.get("/api/v2/resumes", headers={"Authorization": f"Bearer {rs_header}.{payload}.{sig}"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "auth_unavailable"


def test_errors_share_one_shape_and_crashes_keep_cors_headers():
    """A crash must come back as JSON *with* CORS headers, or the browser only says "Failed to fetch"."""
    from fastapi.testclient import TestClient

    from app.core.config import settings
    from app.main import app

    @app.get("/__test_crash")
    def _crash():
        raise RuntimeError("boom")

    origin = settings.ALLOWED_ORIGINS[0]
    client = TestClient(app)
    crashed = client.get("/__test_crash", headers={"Origin": origin})
    assert crashed.status_code == 500
    assert crashed.json()["error"]["code"] == "server_error"
    assert crashed.headers.get("access-control-allow-origin") == origin

    unknown = client.get("/api/v2/no-such-route", headers={"Origin": origin})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"
    assert unknown.headers.get("access-control-allow-origin") == origin


def test_malformed_ids_are_not_found_not_a_crash():
    from app.core.db import is_uuid

    assert is_uuid("0b8e4a52-6c1e-4f53-9a7e-2f5d3c1b9e10")
    assert not is_uuid("abc") and not is_uuid("") and not is_uuid("1; drop table resumes")


def test_parallel_inside_parallel_does_not_deadlock():
    """The dashboard runs overviews in parallel and each overview reads in parallel too: more calls than workers."""
    from app.core.db import parallel

    def inner(i):
        return sum(parallel(*[(lambda j=j: i * 100 + j) for j in range(10)]))

    results = parallel(*[(lambda i=i: inner(i)) for i in range(40)])
    assert results == [sum(i * 100 + j for j in range(10)) for i in range(40)]
