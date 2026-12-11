"""`POST /demo/session`: one click from the landing page into the read-only demo account. No sign-in needed."""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import settings
from app.core.db import Database, get_db
from app.core.errors import AppError
from app.demo.guard import DEMO_AUDIENCE, DEMO_ISSUER, demo_enabled, signing_key
from app.demo.seed import ensure_seeded

router = APIRouter(tags=["demo"])

DEMO_NAME = "Aarav Mehta"


class DemoSession(BaseModel):
    access_token: str
    expires_at: int          # unix seconds
    user_id: str
    name: str


@router.post("/demo/session", response_model=DemoSession)
def start_demo(db: Database = Depends(get_db)) -> DemoSession:
    if not demo_enabled():
        raise AppError("demo_off", "The demo isn't available right now.", 404)
    ensure_seeded(db)
    expires = datetime.now(UTC) + timedelta(hours=settings.DEMO_SESSION_HOURS)
    claims = {"sub": settings.DEMO_USER_ID, "aud": DEMO_AUDIENCE, "iss": DEMO_ISSUER, "role": "demo",
              "user_metadata": {"full_name": DEMO_NAME}, "iat": datetime.now(UTC), "exp": expires}
    token = jwt.encode(claims, signing_key(), algorithm="HS256")
    return DemoSession(access_token=token, expires_at=int(expires.timestamp()), user_id=settings.DEMO_USER_ID,
                       name=DEMO_NAME)
