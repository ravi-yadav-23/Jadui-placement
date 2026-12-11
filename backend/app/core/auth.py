"""Strict authentication for the v2 API.

Every request must carry `Authorization: Bearer <supabase access token>`.
There is deliberately NO anonymous fallback: no valid token -> 401. The one extra token kind is a demo session
minted by this backend for the read-only demo account (app/demo/guard.py).

Supabase can sign tokens two ways, and the token header tells us which:
  * HS256  -> legacy shared secret (SUPABASE_JWT_SECRET)
  * ES256 / RS256 -> asymmetric keys, verified with the project's public JWKS
"""

from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.errors import AppError
from app.demo.guard import DEMO_AUDIENCE, DEMO_ISSUER, is_demo_user, signing_key

_bearer = HTTPBearer(auto_error=False)
CLOCK_SKEW_SECONDS = 60


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str | None = None


@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    # The key set is cached for a day (PyJWT's default is 5 minutes, i.e. an extra ~0.5 s call to Supabase on many
    # requests). A token signed with a new key still works: an unknown key id makes PyJWKClient fetch again.
    return jwt.PyJWKClient(f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json", lifespan=86_400, timeout=10)


def warm_up() -> None:
    """Fetch the signing keys before the first request needs them."""
    if settings.SUPABASE_URL:
        _jwks_client().fetch_data()


ASYMMETRIC_ALGORITHMS = {"ES256", "RS256"}


def decode_token(token: str) -> dict:
    """Verify signature, expiry and audience; return the claims.

    Raises AppError(401) for a bad token, or 503 if Supabase's signing keys can't be fetched.
    """
    try:
        if _is_demo_token(token):
            return _decode_demo(token)
        alg = jwt.get_unverified_header(token).get("alg")
        if alg != "HS256" and alg not in ASYMMETRIC_ALGORITHMS:
            raise AppError("invalid_token", "Invalid authentication token", 401)
        if alg == "HS256":
            if not settings.SUPABASE_JWT_SECRET:
                raise AppError("auth_misconfigured", "HS256 token but SUPABASE_JWT_SECRET is not set", 500)
            key = settings.SUPABASE_JWT_SECRET
        else:
            key = _jwks_client().get_signing_key_from_jwt(token).key
        # leeway: a PC clock a few seconds behind Supabase's would otherwise reject a token just issued
        # ("not yet valid (iat)") or just expired. One minute is the usual allowance.
        return jwt.decode(token, key, algorithms=[alg], audience="authenticated", leeway=CLOCK_SKEW_SECONDS)
    except jwt.ExpiredSignatureError as exc:
        raise AppError("token_expired", "Session expired, please sign in again", 401) from exc
    except jwt.PyJWKClientConnectionError as exc:
        # Supabase's key endpoint is unreachable. The token may be fine: don't sign the user out over it.
        message = "Couldn't verify your sign-in right now. Please try again in a moment."
        raise AppError("auth_unavailable", message, 503) from exc
    except jwt.PyJWTError as exc:
        raise AppError("invalid_token", "Invalid authentication token", 401) from exc


def _is_demo_token(token: str) -> bool:
    try:
        return jwt.decode(token, options={"verify_signature": False}).get("iss") == DEMO_ISSUER
    except jwt.PyJWTError:
        return False


def _decode_demo(token: str) -> dict:
    """A demo session minted by this backend (app/demo): our own key and audience, and only for the demo user."""
    claims = jwt.decode(token, signing_key(), algorithms=["HS256"], audience=DEMO_AUDIENCE, issuer=DEMO_ISSUER,
                        leeway=CLOCK_SKEW_SECONDS)
    if not is_demo_user(claims.get("sub")):
        raise AppError("invalid_token", "Invalid authentication token", 401)
    return claims


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> CurrentUser:
    if creds is None:
        raise AppError("not_authenticated", "Sign in required", 401)
    claims = decode_token(creds.credentials)
    if not claims.get("sub"):
        raise AppError("invalid_token", "Invalid authentication token", 401)
    return CurrentUser(id=claims["sub"], email=claims.get("email"))
