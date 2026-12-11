"""Backend application entrypoint."""

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.coach.api import router as coach_v2_router
from app.core.config import settings
from app.core.errors import CatchAllErrors, register_error_handlers
from app.core.timing import ServerTiming
from app.dashboard.api import router as dashboard_v2_router
from app.demo.api import router as demo_router
from app.demo.guard import DemoGuard
from app.interview.api import router as interview_v2_router
from app.llm.client import configured_models
from app.metrics.api import router as metrics_router
from app.planner.api import router as planner_v2_router
from app.resume.api import router as resume_v2_router

log = logging.getLogger(__name__)


def _warm_up() -> None:
    """Open the connections the first request would otherwise wait for (Supabase keys, database). Best effort."""
    from app.core.auth import warm_up as warm_auth
    from app.core.db import get_db

    for step in (warm_auth, lambda: get_db().list("plans", "00000000-0000-0000-0000-000000000000", limit=1)):
        try:
            step()
        except Exception as exc:  # noqa: BLE001  (a warm-up must never stop the server)
            log.warning("warm-up step failed: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.DATABASE_BACKEND != "memory":
        threading.Thread(target=_warm_up, daemon=True).start()
        from app.core.db import get_db
        from app.metrics import recorder
        recorder.start(get_db)
    yield


app = FastAPI(title="Jadui Placement API", lifespan=lifespan)

# Order matters: the middleware added last runs first. CORS must wrap the crash handler so a 500 still carries
# Access-Control-Allow-Origin (without it the browser hides the error behind "Failed to fetch").
app.add_middleware(DemoGuard)        # innermost: the demo account is read-only and never calls the AI
app.add_middleware(CatchAllErrors)
app.add_middleware(ServerTiming)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Server-Timing"],
)
register_error_handlers(app)

# v2 (rebuilt) features
app.include_router(resume_v2_router, prefix="/api/v2")
app.include_router(interview_v2_router, prefix="/api/v2")
app.include_router(planner_v2_router, prefix="/api/v2")
app.include_router(dashboard_v2_router, prefix="/api/v2")
app.include_router(coach_v2_router, prefix="/api/v2")
app.include_router(metrics_router, prefix="/api/v2")
app.include_router(demo_router, prefix="/api/v2")


@app.get("/health")
def health() -> dict:
    """`llm` lists the models tried, in order. If Groq is missing here, its key was not loaded from backend/.env."""
    return {"status": "ok", "llm": configured_models()}
