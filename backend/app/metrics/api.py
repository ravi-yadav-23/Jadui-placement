"""Routes: browsers report page speed; the app asks whether you are an admin; admins read the metrics report."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, ValidationError

from app.core.auth import CurrentUser, get_current_user
from app.core.config import settings
from app.core.db import Database, get_db
from app.core.errors import AppError
from app.metrics import recorder, report, source

router = APIRouter(tags=["metrics"])
VITALS = {"LCP", "INP", "CLS", "FCP", "TTFB"}


class VitalIn(BaseModel):
    name: str
    value: float = Field(ge=0, le=120_000)
    page: str = Field(max_length=120)


class VitalsIn(BaseModel):
    vitals: list[VitalIn] = Field(max_length=20)


class Me(BaseModel):
    admin: bool


def is_admin(user: CurrentUser) -> bool:
    return bool(user.email) and user.email.lower() in {e.lower() for e in settings.ADMIN_EMAILS}


@router.post("/metrics/vitals", status_code=204)
async def vitals(request: Request):
    """Core Web Vitals from a browser, sent with `navigator.sendBeacon` as text/plain (no CORS preflight, works
    while the page unloads). Anonymous: page template + value only. Bad input is ignored, never an error."""
    try:
        body = VitalsIn.model_validate(json.loads((await request.body())[:20_000] or b"{}"))
    except (ValueError, ValidationError):
        return
    for v in body.vitals:
        if v.name in VITALS:
            recorder.record("web_vital", v.name, v.value * (1000 if v.name == "CLS" else 1), page=v.page)


@router.get("/me", response_model=Me)
def me(user: CurrentUser = Depends(get_current_user)):
    return Me(admin=is_admin(user))


@router.get("/admin/metrics", response_model=report.Report)
def admin_metrics(days: int = Query(30, ge=1, le=365), user: CurrentUser = Depends(get_current_user),
                  db: Database = Depends(get_db)):
    """The measured metrics report (all users, aggregate numbers only). Admins only: emails in ADMIN_EMAILS."""
    if not is_admin(user):
        raise AppError("forbidden", "Only admins can see metrics.", 403)
    return report.build(source.load(db, days), datetime.now(UTC), days)
