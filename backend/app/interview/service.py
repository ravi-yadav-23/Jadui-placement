"""Orchestration for mock interviews: the API calls these; they call the engine, judge and database.

Flow (questions first, scoring at the end):
  POST /interviews             -> row (planning). Bank-only tracks are planned right away;
                                  resume/JD tracks plan in the background (1 LLM call) -> active
  POST .../turns/{id}/answer   -> store the answer (status "evaluating" = waiting to be scored), then at once
                                  engine.next_step(): written follow-up | next question | finish. No AI call.
  last answer / skip / finish  -> settings.scoring = running; background: score_interview()
  score_interview()            -> every answer judged in a few batched AI calls -> report -> completed
  frontend                     -> polls GET /interviews/{id} while planning or scoring

Every background function catches its own errors and writes them to the row, like resume v2.
"""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.core.db import Database, utc_now
from app.core.errors import AppError
from app.interview.delivery import delivery_metrics
from app.interview.engine import next_step, pick_follow_up, question_number
from app.interview.evaluate import TurnToJudge, judge_batch
from app.interview.planner import build_plan, split_counts
from app.interview.report import build_report
from app.interview.schemas import AnswerRequest, CreateInterview, PlannedQuestion, TurnOut
from app.llm.client import PROMPT_VERSIONS, get_llm
from app.planner.text import planner_role
from app.resume.jd import get_jd
from app.resume.service import enforce_daily_limit, get_resume, is_stale

log = logging.getLogger(__name__)

SCORING_STALE_AFTER = timedelta(minutes=5)  # scoring still "running" after this was lost (server restart)


# ---------- Create + plan ----------

def create_interview(db: Database, user_id: str, request: CreateInterview) -> tuple[dict, bool]:
    """Returns (row, needs_background_planning)."""
    if request.track == "resume" and not request.resume_id:
        raise AppError("resume_required", "Choose a resume for a resume deep-dive.", 422)
    if request.track == "jd" and not request.jd_id:
        raise AppError("jd_required", "Choose a job description for a JD interview.", 422)
    if request.resume_id and get_resume(db, user_id, request.resume_id)["status"] != "ready":
        raise AppError("not_ready", "The resume is still being processed.", 409)
    if request.jd_id and get_jd(db, user_id, request.jd_id)["status"] != "ready":
        raise AppError("not_ready", "The job description is still being parsed.", 409)
    enforce_daily_limit(db, user_id, "interviews", settings.DAILY_INTERVIEW_LIMIT)

    row = db.insert("interviews", user_id, {
        "track": request.track,
        "mode": request.mode,
        "resume_id": request.resume_id,
        "jd_id": request.jd_id if request.track == "jd" else None,
        "target_role": (request.target_role or "").strip() or planner_role(db, user_id),
        "settings": {"question_count": request.question_count, "topics": request.topics,
                     "difficulty": request.difficulty, "seed": random.randint(1, 10**9)},
        "status": "planning",
        "plan": [],
        "prompt_versions": {n: PROMPT_VERSIONS[n] for n in ("interview_plan", "interview_judge_batch")},
    })
    uses_llm = split_counts(request.track, request.question_count, bool(request.resume_id))["llm"] > 0
    if not uses_llm:
        plan_interview(db, user_id, row["id"])  # bank only: fast, no LLM
        return db.get("interviews", user_id, row["id"]), False
    return row, True


def plan_interview(db: Database, user_id: str, interview_id: str) -> None:
    """Build the plan and ask the first question. Never raises."""
    row = db.get("interviews", user_id, interview_id)
    try:
        plan = build_plan(db, get_llm(db, user_id), user_id, row)
        db.update("interviews", user_id, interview_id, {"plan": [q.model_dump() for q in plan], "status": "active"})
        _ask(db, user_id, interview_id, idx=0, question_id=plan[0].id, kind="main", text=plan[0].question)
    except AppError as exc:
        db.update("interviews", user_id, interview_id, {"status": "failed", "error": exc.message})
    except Exception:
        log.exception("planning interview %s failed", interview_id)
        db.update("interviews", user_id, interview_id, {"status": "failed", "error": "Could not plan the interview."})


def _ask(db: Database, user_id: str, interview_id: str, idx: int, question_id: str, kind: str, text: str) -> None:
    db.insert("interview_turns", user_id, {
        "interview_id": interview_id, "idx": idx, "question_id": question_id,
        "kind": kind, "question": text, "status": "asked",
    })


# ---------- Read ----------

def load(db: Database, user_id: str, interview_id: str) -> tuple[dict, list[dict]]:
    row = db.get("interviews", user_id, interview_id)
    if row is None:
        raise AppError("not_found", "Interview not found", 404)
    if row["status"] == "planning" and is_stale(row["created_at"]):
        row = db.update("interviews", user_id, interview_id, {
            "status": "failed", "error": "Planning was interrupted. Please start a new interview."})
    scoring = (row.get("settings") or {}).get("scoring") or {}
    if row["status"] == "active" and scoring.get("state") == "running" \
            and _older_than(scoring.get("started_at"), SCORING_STALE_AFTER):
        row = _set_scoring(db, user_id, row, "failed", error="Scoring was interrupted. Try again.")
    turns = sorted(db.list("interview_turns", user_id, limit=100, interview_id=interview_id), key=lambda t: t["idx"])
    return row, turns


def _older_than(iso: str | None, age: timedelta) -> bool:
    return bool(iso) and datetime.now(UTC) - datetime.fromisoformat(iso) > age


def plan_of(row: dict) -> list[PlannedQuestion]:
    return [PlannedQuestion.model_validate(q) for q in row.get("plan") or []]


def view(row: dict, turns: list[dict]) -> dict:
    """What the browser may see. Never the plan (upcoming questions + answer key).
    Scores and feedback appear once the interview is completed. In practice mode, a question's key points
    ("a strong answer covers") are shown as soon as that question and its follow-up are done."""
    plan = plan_of(row)
    by_id = {q.id: q for q in plan}
    completed = row["status"] == "completed"
    current = turns[-1]["question_id"] if turns and not completed else None
    out_turns = []
    for t in turns:
        turn = TurnOut.model_validate(t).model_dump()
        if not completed:
            turn.update(score=None, evaluation=None)
        done = completed or (t["question_id"] != current)
        if row["mode"] == "practice" and done and t["question_id"] in by_id and t["kind"] == "main":
            turn["key_points"] = by_id[t["question_id"]].key_points
        out_turns.append(turn)
    number = question_number(plan, turns[-1]["question_id"]) if plan and turns else 0
    settings_ = row.get("settings") or {}
    scoring = settings_.get("scoring") if row["status"] == "active" else None
    public = {k: v for k, v in row.items() if k not in ("plan", "settings")}  # the plan holds the answer key
    return {**public, "question_count": len(plan) or settings_.get("question_count", 0),
            "question_number": number, "turns": out_turns,
            "scoring": {k: scoring.get(k) for k in ("state", "answers", "error")} if scoring else None}


# ---------- Answer + judge ----------

def _current(row: dict, turns: list[dict]) -> dict:
    if row["status"] != "active" or not turns:
        raise AppError("not_active", "This interview is not in progress.", 409)
    return turns[-1]


def submit_answer(db: Database, user_id: str, interview_id: str, turn_id: str, request: AnswerRequest) -> bool:
    """Store the answer and move on at once (written follow-up, next question, or finish).
    Returns True when the interview is over and its answers must now be scored (in the background)."""
    row, turns = load(db, user_id, interview_id)
    turn = _current(row, turns)
    if turn["id"] != turn_id:
        raise AppError("turn_not_current", "That question is no longer the current one.", 409)
    if turn["status"] != "asked":
        raise AppError("already_answered", "This question was already answered.", 409)
    answer = request.answer.strip()
    if not answer:
        raise AppError("empty_answer", "Write or say an answer first (or skip the question).", 422)
    if len(answer) > settings.INTERVIEW_MAX_ANSWER_CHARS:
        raise AppError("answer_too_long", f"Answers are limited to {settings.INTERVIEW_MAX_ANSWER_CHARS} characters.",
                       422)
    duration = request.duration_seconds if request.answer_mode == "voice" else None
    db.update("interview_turns", user_id, turn_id, {
        "answer": answer, "answer_mode": request.answer_mode, "duration_seconds": request.duration_seconds,
        "delivery": delivery_metrics(answer, duration).model_dump(),
        "status": "evaluating", "error": None, "answered_at": utc_now(),
    })
    plan = plan_of(row)
    planned = next((q for q in plan if q.id == turn["question_id"]), None)
    follow_up = pick_follow_up(planned, answer) if planned and turn["kind"] == "main" else None
    return _advance(db, user_id, row, plan, turn, follow_up)


def _advance(db: Database, user_id: str, row: dict, plan: list[PlannedQuestion], turn: dict,
             follow_up: str | None, skipped: bool = False) -> bool:
    """Ask the next turn. Returns True when there is nothing left to ask (the interview must be scored)."""
    step = next_step(plan, turn["kind"], turn["question_id"], follow_up, skipped)
    if step.action == "finish":
        return _begin_scoring(db, user_id, row["id"])
    kind = "follow_up" if step.action == "follow_up" else "main"
    _ask(db, user_id, row["id"], idx=turn["idx"] + 1, question_id=step.question_id, kind=kind, text=step.text)
    return False


# ---------- Scoring (after the last question) ----------

def _unscored(turns: list[dict]) -> list[dict]:
    return [t for t in turns if t["status"] in ("evaluating", "failed") and (t.get("answer") or "").strip()]


def _set_scoring(db: Database, user_id: str, row: dict, state: str, answers: int | None = None,
                 error: str | None = None) -> dict:
    settings_ = dict(row.get("settings") or {})
    previous = settings_.get("scoring") or {}
    settings_["scoring"] = {
        "state": state,
        "answers": answers if answers is not None else previous.get("answers", 0),
        "error": error,
        "started_at": utc_now() if state == "running" else previous.get("started_at"),
    }
    return db.update("interviews", user_id, row["id"], {"settings": settings_})


def _begin_scoring(db: Database, user_id: str, interview_id: str) -> bool:
    """Nothing left to ask. With no answers to score (all skipped), complete now; otherwise mark the interview as
    scoring and return True so the caller starts score_interview() in the background."""
    row, turns = load(db, user_id, interview_id)
    pending = _unscored(turns)
    if not pending:
        complete(db, user_id, interview_id)
        return False
    _set_scoring(db, user_id, row, "running", answers=len(pending))
    return True


def retry_scoring(db: Database, user_id: str, interview_id: str) -> None:
    row, turns = load(db, user_id, interview_id)
    scoring = (row.get("settings") or {}).get("scoring") or {}
    if row["status"] != "active" or scoring.get("state") != "failed":
        raise AppError("not_failed", "Only failed scoring can be retried.", 409)
    _set_scoring(db, user_id, row, "running", answers=len(_unscored(turns)))


def score_interview(db: Database, user_id: str, interview_id: str) -> None:
    """Background job: judge every answer in a few batched AI calls, then build the report. Never raises."""
    try:
        row, turns = load(db, user_id, interview_id)
        plan = {q.id: q for q in plan_of(row)}
        pending = [t for t in _unscored(turns) if t["question_id"] in plan]
        items = []
        for turn in pending:
            previous = None
            if turn["kind"] == "follow_up":
                main = next((t for t in turns if t["question_id"] == turn["question_id"] and t["kind"] == "main"), None)
                previous = (main["question"], main.get("answer") or "") if main else None
            planned = plan[turn["question_id"]]
            items.append(TurnToJudge(planned, turn["kind"], turn["question"], turn["answer"], previous))
        evaluations = judge_batch(get_llm(db, user_id), items, row.get("target_role")) if items else []
        for turn, evaluation in zip(pending, evaluations, strict=True):
            db.update("interview_turns", user_id, turn["id"], {
                "evaluation": evaluation.model_dump(), "score": evaluation.score, "status": "evaluated", "error": None})
        complete(db, user_id, interview_id)
    except Exception as exc:  # noqa: BLE001 - written to the row so the page can offer "Try again"
        if not isinstance(exc, AppError):
            log.exception("scoring interview %s failed", interview_id)
        message = exc.message if isinstance(exc, AppError) else "Could not score your answers right now."
        row = db.get("interviews", user_id, interview_id)
        if row and row["status"] == "active":
            _set_scoring(db, user_id, row, "failed", error=message)


# ---------- Skip / finish / delete ----------

def skip(db: Database, user_id: str, interview_id: str) -> bool:
    """Returns True when that was the last question and the answers must now be scored."""
    row, turns = load(db, user_id, interview_id)
    turn = _current(row, turns)
    if turn["status"] != "asked":
        raise AppError("cannot_skip", "Only an unanswered question can be skipped.", 409)
    db.update("interview_turns", user_id, turn["id"], {"status": "skipped", "answered_at": utc_now()})
    return _advance(db, user_id, row, plan_of(row), turn, follow_up=None, skipped=True)


def finish(db: Database, user_id: str, interview_id: str) -> bool:
    """End early: the open (unanswered) question is dropped; the report covers what was answered.
    Returns True when there are answers to score (in the background)."""
    row, turns = load(db, user_id, interview_id)
    turn = _current(row, turns)
    if (row.get("settings") or {}).get("scoring"):
        raise AppError("already_finished", "This interview is already being scored.", 409)
    if turn["status"] == "asked":
        db.delete("interview_turns", user_id, turn["id"])
    return _begin_scoring(db, user_id, interview_id)


def complete(db: Database, user_id: str, interview_id: str) -> None:
    row, turns = load(db, user_id, interview_id)
    report, gaps = build_report(plan_of(row), turns)
    db.update("interviews", user_id, interview_id, {
        "status": "completed", "score": report.score, "report": report.model_dump(), "completed_at": utc_now()})
    db.upsert_many("skill_gaps", [
        {"user_id": user_id, "skill": skill, "severity": severity, "source": "interview", "source_id": interview_id}
        for skill, severity in gaps
    ], on_conflict="user_id,skill,source,source_id")
    try:   # the planner's matching mock/checkpoint task is ticked for you
        from app.planner.service import complete_mock_task  # local import: the planner reads interviews too

        complete_mock_task(db, user_id, row["track"], (row.get("settings") or {}).get("topics") or [])
    except Exception:  # noqa: BLE001 - the interview result must never depend on the planner
        log.exception("could not tick the planner task for interview %s", interview_id)


def delete_interview(db: Database, user_id: str, interview_id: str) -> None:
    _, turns = load(db, user_id, interview_id)
    for turn in turns:
        db.delete("interview_turns", user_id, turn["id"])
    for gap in db.list("skill_gaps", user_id, limit=100, source="interview", source_id=interview_id):
        db.delete("skill_gaps", user_id, gap["id"])
    db.delete("interviews", user_id, interview_id)
