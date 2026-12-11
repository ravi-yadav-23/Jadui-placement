from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # --- Supabase ---
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    # Only needed if your Supabase project still signs JWTs with the legacy shared secret (HS256).
    # Projects using asymmetric signing keys are verified through the public JWKS endpoint instead.
    SUPABASE_JWT_SECRET: str = ""

    # "memory" keeps everything in RAM: for local development and the E2E test run only.
    DATABASE_BACKEND: Literal["supabase", "memory"] = "supabase"

    # --- LLM (resume v2) ---
    # "fake" returns canned JSON; used by tests and the Playwright E2E run.
    LLM_PROVIDER: Literal["gemini", "fake"] = "gemini"
    # Model names change often: check https://ai.google.dev/gemini-api/docs/deprecations and set in .env.
    # (gemini-2.0-flash was shut down on 2026-06-01.)
    # Tried in order: primary Gemini -> secondary Gemini (a different capacity pool, so a "503 high demand" on
    # one rarely hits the other) -> Groq. Set LLM_SECONDARY_MODEL="" to skip it.
    LLM_PRIMARY_MODEL: str = "gemini-3.8-flash"
    LLM_SECONDARY_MODEL: str = "gemini-3.5-flash-lite"
    LLM_FALLBACK_MODEL: str = "openai/gpt-oss-120b"  # Groq, strict structured outputs
    LLM_TIMEOUT_SECONDS: float = 30.0
    # Gemini 3 thinks at "high" by default: slow and billed as output tokens. Our tasks are extraction and
    # rubric scoring, where "low" gives the same answers much faster and cheaper.
    LLM_THINKING_LEVEL: Literal["minimal", "low", "medium", "high"] = "low"
    # After a timeout / 429 / 503 a model is skipped for this long, so every request doesn't wait on it again.
    LLM_COOLDOWN_SECONDS: int = 120

    # --- Resume v2 limits ---
    RESUME_MAX_BYTES: int = 5 * 1024 * 1024
    RESUME_MAX_PAGES: int = 3
    DAILY_UPLOAD_LIMIT: int = 10
    DAILY_ANALYSIS_LIMIT: int = 15

    # --- Interview v2 limits ---
    DAILY_INTERVIEW_LIMIT: int = 5
    INTERVIEW_MAX_ANSWER_CHARS: int = 6000

    # --- Planner v2 ---
    PLANNER_BUFFER: float = 0.15        # plan with 85% of the hours you state (planning fallacy)
    PLANNER_HORIZON_DAYS: int = 14      # dated tasks are kept this far ahead; the rest is weekly milestones
    APP_URL: str = "https://jadui-placement.vercel.app"   # the web app, linked from calendar events
    # Let Gemini check current hiring demand with Google Search while tailoring a plan (one call per plan).
    PLANNER_WEB_SEARCH: bool = True

    # "Today" for plans, streaks and the dashboard is the users' local date, not the server's (UTC). Our users are in
    # India (UTC+5:30, no daylight saving), so without this, 00:00-05:30 IST still counted as yesterday.
    APP_UTC_OFFSET_MINUTES: int = 330

    # --- Coach ---
    COACH_DAILY_MESSAGES: int = 60
    RESUME_STORAGE_BUCKET: str = "resumes"

    # --- LLM keys (Gemini primary, Groq fallback) ---
    GEMINI_API_KEY: str | None = None
    GROQ_API_KEY: str | None = None

    # --- Metrics ---
    # Emails that may open /dashboard/admin (the measured metrics report). Set on Render, e.g. ["you@example.com"].
    ADMIN_EMAILS: list[str] = []

    # --- Demo account (read-only; see app/demo) ---
    # "Try the demo" signs visitors into this account. It must exist in Supabase Auth (the tables reference
    # auth.users). Empty turns the demo off. Every write and every AI call for this user is refused.
    DEMO_USER_ID: str = "ea84c488-d30f-4f8c-8eb9-51258e989ece"
    DEMO_SESSION_HOURS: int = 8

    # --- App ---
    PORT: int = 8000
    DEBUG: bool = False
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000", "https://jadui-placement.vercel.app"]

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
